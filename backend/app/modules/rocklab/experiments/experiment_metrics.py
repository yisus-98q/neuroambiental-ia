"""Validación espacial y métricas del NEURO ROCK LAB.

- Validación cruzada por bloques con zona de exclusión (500 m por defecto).
- Predicciones fuera de pliegue: todas las métricas se calculan sobre puntos no vistos.
- Umbral principal 0,5; umbral de Youden elegido SOLO en entrenamiento (secundario).
- IC 95 % del AUC por bootstrap de bloques (reutiliza el protocolo de disasters).
- Métricas no aplicables se registran como None (N/A), nunca como 0.
"""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from sklearn.metrics import average_precision_score, brier_score_loss, confusion_matrix, roc_auc_score, roc_curve
from sklearn.model_selection import GroupKFold, StratifiedKFold

from app.modules.disasters import protocol

from .experiment_checkpoint import check_cancel
from .experiment_config import ExperimentConfig, ValidationSpec
from .experiment_data import spatial_groups, xy_meters
from .experiment_models import fit_model


def _threshold_youden(y: np.ndarray, p: np.ndarray) -> float:
    fpr, tpr, thresholds = roc_curve(y, p)
    value = float(thresholds[int(np.argmax(tpr - fpr))])
    # Un predictor constante produce un umbral infinito; 0,5 es la convención segura.
    return value if np.isfinite(value) else 0.5


def _test_hash(test_idx: np.ndarray) -> str:
    return hashlib.sha256(np.sort(test_idx).astype("int64").tobytes()).hexdigest()[:16]


def _fit_and_predict(cfg: ExperimentConfig, X: pd.DataFrame, y: np.ndarray, train: np.ndarray,
                     test: np.ndarray) -> tuple[np.ndarray, float, object]:
    model = fit_model(X.iloc[train], y[train], cfg.algorithm, cfg.hyperparameters, cfg.seed, cfg.balance)
    p_train = model.predict_proba(X.iloc[train])
    threshold = _threshold_youden(y[train], p_train) if len(set(y[train])) == 2 else 0.5
    p_test = model.predict_proba(X.iloc[test])
    return p_test, threshold, model


def spatial_oof(cfg: ExperimentConfig, X: pd.DataFrame, y: np.ndarray, coords: np.ndarray,
                spec: ValidationSpec | None = None) -> dict:
    spec = spec or cfg.validation
    groups = spatial_groups(coords, spec.blocks)
    unique_groups = len(np.unique(groups))
    n_splits = min(spec.folds, unique_groups)
    if n_splits < 3:
        raise ValueError(f"Solo {unique_groups} bloques espaciales: no se puede validar con {spec.folds} pliegues.")
    xy = xy_meters(coords[:, 0], coords[:, 1])
    oof = np.full(len(y), np.nan)
    pred = np.zeros(len(y), dtype=int)
    folds: list[dict] = []
    removed_total = 0
    for fold_idx, (train, test) in enumerate(GroupKFold(n_splits=n_splits).split(X, y, groups), start=1):
        check_cancel()
        removed = 0
        if spec.buffer_m > 0:
            dist, _ = cKDTree(xy[test]).query(xy[train], k=1)
            keep = dist >= spec.buffer_m
            removed = int((~keep).sum())
            train = train[keep]
        removed_total += removed
        base = {"fold": fold_idx, "n_train": int(len(train)), "n_test": int(len(test)),
                "n_events_train": int(y[train].sum()), "n_events_test": int(y[test].sum()),
                "removed_by_buffer": removed, "test_hash": _test_hash(test)}
        if len(set(y[train])) < 2:
            folds.append({**base, "status": "omitido", "reason": "entrenamiento con una sola clase"})
            continue
        p, threshold, model = _fit_and_predict(cfg, X, y, train, test)
        oof[test] = p
        pred[test] = (p >= threshold).astype(int)
        auc = round(float(roc_auc_score(y[test], p)), 4) if len(set(y[test])) == 2 else None
        folds.append({**base, "status": "ok", "auc": auc, "threshold_youden": round(threshold, 6),
                      "importances": model.importances()})
    return {"oof": oof, "pred": pred, "folds": folds, "removed_by_buffer": removed_total,
            "groups": groups, "n_splits": n_splits}


def random_oof(cfg: ExperimentConfig, X: pd.DataFrame, y: np.ndarray,
               spec: ValidationSpec | None = None) -> dict:
    """Referencia aleatoria: NO sirve para afirmar generalización, solo para medir el inflado."""
    spec = spec or cfg.validation
    n_splits = min(spec.folds, int(min(y.sum(), len(y) - y.sum())))
    if n_splits < 3:
        raise ValueError("No hay suficientes eventos/ausencias para la referencia aleatoria.")
    oof = np.full(len(y), np.nan)
    pred = np.zeros(len(y), dtype=int)
    folds: list[dict] = []
    for fold_idx, (train, test) in enumerate(
            StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=cfg.seed).split(X, y), start=1):
        base = {"fold": fold_idx, "n_train": int(len(train)), "n_test": int(len(test)),
                "n_events_train": int(y[train].sum()), "n_events_test": int(y[test].sum()),
                "removed_by_buffer": 0, "test_hash": _test_hash(test)}
        if len(set(y[train])) < 2:
            folds.append({**base, "status": "omitido", "reason": "entrenamiento con una sola clase"})
            continue
        p, threshold, _ = _fit_and_predict(cfg, X, y, train, test)
        oof[test] = p
        pred[test] = (p >= threshold).astype(int)
        auc = round(float(roc_auc_score(y[test], p)), 4) if len(set(y[test])) == 2 else None
        folds.append({**base, "status": "ok", "auc": auc, "threshold_youden": round(threshold, 6)})
    return {"oof": oof, "pred": pred, "folds": folds, "removed_by_buffer": 0, "n_splits": n_splits}


def _classification(y: np.ndarray, p: np.ndarray, pred: np.ndarray) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    sensitivity = tp / (tp + fn) if tp + fn else None
    specificity = tn / (tn + fp) if tn + fp else None
    precision = tp / (tp + fp) if tp + fp else None
    f1 = (2 * precision * sensitivity / (precision + sensitivity)
          if precision is not None and sensitivity is not None and (precision + sensitivity) > 0 else
          (0.0 if precision is not None and sensitivity is not None else None))
    balanced = (sensitivity + specificity) / 2 if sensitivity is not None and specificity is not None else None
    return {
        "vp": int(tp), "fp": int(fp), "fn": int(fn), "vn": int(tn),
        "precision": _r(precision), "recall_sensibilidad": _r(sensitivity), "especificidad": _r(specificity),
        "f1": _r(f1), "balanced_accuracy": _r(balanced),
    }


def _r(value, digits: int = 4):
    if value is None:
        return None
    value = float(value)
    return round(value, digits) if np.isfinite(value) else None


def _fold_aucs(result: dict) -> list[float]:
    return [f["auc"] for f in result["folds"] if f.get("status") == "ok" and f.get("auc") is not None]


def _calibration(y: np.ndarray, p: np.ndarray, bins: int = 5) -> list[dict]:
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    if len(edges) < 2:
        return []
    which = np.clip(np.digitize(p, edges[1:-1]), 0, len(edges) - 2)
    out = []
    for b in range(len(edges) - 1):
        mask = which == b
        if mask.sum() == 0:
            continue
        out.append({"bin": b + 1, "n": int(mask.sum()), "prob_media": round(float(p[mask].mean()), 4),
                    "frecuencia_observada": round(float(y[mask].mean()), 4)})
    return out


def summarize(y: np.ndarray, result: dict, seed: int, label: str = "espacial") -> dict:
    p, pred_youden = result["oof"], result["pred"]
    ok = np.isfinite(p)
    yy, pp, py = y[ok], p[ok], pred_youden[ok]
    base = {
        "esquema": label,
        "n_evaluado": int(ok.sum()),
        "n_eventos": int(yy.sum()),
        "n_ausencias": int(len(yy) - yy.sum()),
        "folds": len(result["folds"]),
        "folds_ok": sum(1 for f in result["folds"] if f.get("status") == "ok"),
        "folds_omitidos": sum(1 for f in result["folds"] if f.get("status") != "ok"),
        "excluidos_por_zona_de_exclusion": result.get("removed_by_buffer", 0),
        "umbral_principal": 0.5,
        "umbral_secundario": "Youden, elegido en el entrenamiento de cada pliegue",
    }
    if len(yy) == 0 or len(set(yy)) < 2:
        return {**base, "auc": None, "auc_ic95_bloques": None, "pr_auc": None, "pr_auc_azar": None,
                "brier": None, "motivo_na": "No hay predicciones fuera de pliegue con las dos clases."}
    base.update({
        "auc": round(float(roc_auc_score(yy, pp)), 4),
        "auc_ic95_bloques": protocol.block_bootstrap_auc(y, p, result["groups"], seed)
        if result.get("groups") is not None else None,
        "pr_auc": round(float(average_precision_score(yy, pp)), 4),
        "pr_auc_azar": round(float(yy.mean()), 4),
        "brier": round(float(brier_score_loss(yy, pp)), 4),
        "auc_por_pliegue": [f.get("auc") for f in result["folds"] if f.get("status") == "ok"],
        "auc_media_pliegues": _r(np.mean(_fold_aucs(result))),
        "auc_sd_pliegues": _r(np.std(_fold_aucs(result))),
        "confusion_0_5": _classification(yy, pp, (pp >= 0.5).astype(int)),
        "confusion_youden": _classification(yy, pp, py),
        "calibracion": _calibration(yy, pp),
        "distribucion_probabilidad": {
            "min": round(float(pp.min()), 4), "p25": round(float(np.percentile(pp, 25)), 4),
            "mediana": round(float(np.median(pp)), 4), "p75": round(float(np.percentile(pp, 75)), 4),
            "max": round(float(pp.max()), 4),
        },
    })
    return base


def evaluate(cfg: ExperimentConfig, X: pd.DataFrame, y: np.ndarray, coords: np.ndarray) -> dict:
    spatial = spatial_oof(cfg, X, y, coords)
    metrics = {
        "espacial": summarize(y, spatial, cfg.seed, "espacial"),
        "pliegues_espaciales": spatial["folds"],
        "n_splits_espacial": spatial["n_splits"],
    }
    if cfg.validation.random_reference:
        try:
            rand = random_oof(cfg, X, y)
            metrics["aleatoria_referencia"] = summarize(y, rand, cfg.seed, "aleatoria_referencia")
            metrics["pliegues_aleatorios"] = rand["folds"]
        except ValueError as exc:
            metrics["aleatoria_referencia"] = {"esquema": "aleatoria_referencia", "auc": None,
                                               "motivo_na": str(exc)}
    return metrics
