"""Comparaciones pareadas y agregados del multiverso.

Regla: solo se comparan experimentos con el mismo target, versión de datos,
partición, balance y naturaleza (real/sintético). El ranking es descriptivo; no
declara un modelo validado.
"""
from __future__ import annotations

import statistics
from collections import defaultdict

from .experiment_registry import ExperimentRegistry
from .experiment_validator import comparable_key


def _auc(exp: dict) -> float | None:
    metrics = exp.get("metrics") or {}
    return ((metrics.get("espacial") or {}).get("auc"))


def _metric(exp: dict, name: str):
    return ((exp.get("metrics") or {}).get("espacial") or {}).get(name)


def _summary(values: list[float]) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {"n": 0, "media": None, "sd": None, "mediana": None, "min": None, "max": None}
    return {
        "n": len(values),
        "media": round(statistics.fmean(values), 4),
        "sd": round(statistics.pstdev(values), 4) if len(values) > 1 else None,
        "mediana": round(statistics.median(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
    }


def paired_differences(exp_a: dict, exp_b: dict) -> dict | None:
    """Diferencia de AUC por pliegue usando el hash de los índices de prueba."""
    folds_a = {f["test_hash"]: f.get("auc") for f in (exp_a.get("metrics") or {}).get("pliegues_espaciales", [])
               if f.get("status") == "ok" and f.get("auc") is not None}
    folds_b = {f["test_hash"]: f.get("auc") for f in (exp_b.get("metrics") or {}).get("pliegues_espaciales", [])
               if f.get("status") == "ok" and f.get("auc") is not None}
    common = sorted(set(folds_a) & set(folds_b))
    diffs = [round(folds_a[k] - folds_b[k], 4) for k in common]
    if len(diffs) < 2:
        return None
    return {"pliegues_comunes": len(diffs), "diferencia_media": round(statistics.fmean(diffs), 4),
            "diferencia_sd": round(statistics.pstdev(diffs), 4), "diferencias": diffs,
            "mejora": sum(d > 0 for d in diffs), "empeora": sum(d < 0 for d in diffs)}


def compare_campaign(campaign_id: str, registry: ExperimentRegistry | None = None) -> dict:
    own = registry is None
    registry = registry or ExperimentRegistry(_default_db())
    try:
        rows = registry.list_experiments(campaign_id)
    finally:
        if own:
            registry.close()
    completed = [r for r in rows if r["status"] == "completado" and r.get("metrics")]
    real = [r for r in completed if not r["is_synthetic"]]
    synthetic = [r for r in completed if r["is_synthetic"]]
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for exp in real:
        groups[comparable_key(exp)].append(exp)
    out_groups = []
    for key, items in sorted(groups.items(), key=lambda kv: str(kv[0])):
        aucs = [_auc(e) for e in items]
        summary = _summary(aucs)
        ranked = sorted([e for e in items if _auc(e) is not None], key=lambda e: -_auc(e))
        out_groups.append({
            "key": {
                "target": key[0], "dataset_version": key[1], "scheme": key[2], "blocks": key[3],
                "folds": key[4], "buffer_m": key[5], "balance": key[6], "scenario": key[7],
                "is_synthetic": key[8],
            },
            "n": len(items),
            "auc": summary,
            "pr_auc_media": _summary([_metric(e, "pr_auc") for e in items])["media"],
            "f1_media": _summary([(_metric(e, "confusion_0_5") or {}).get("f1") for e in items])["media"],
            "recall_media": _summary([(_metric(e, "confusion_0_5") or {}).get("recall_sensibilidad")
                                      for e in items])["media"],
            "especificidad_media": _summary([(_metric(e, "confusion_0_5") or {}).get("especificidad")
                                             for e in items])["media"],
            "brier_media": _summary([_metric(e, "brier") for e in items])["media"],
            "mejor": ranked[0]["id"] if ranked else None,
            "peor": ranked[-1]["id"] if ranked else None,
            "ranking": [{"id": e["id"], "algorithm": e["algorithm"], "features": e["features"],
                         "auc": _auc(e), "pr_auc": _metric(e, "pr_auc")} for e in ranked[:10]],
            "advertencia": "Ranking descriptivo dentro de un grupo comparable; NO es un modelo validado.",
        })
    return {
        "campaign_id": campaign_id,
        "total": len(rows),
        "completed": len(completed),
        "real": len(real),
        "synthetic": len(synthetic),
        "groups": out_groups,
        "synthetic_groups": _synthetic_summary(synthetic),
        "note": "Los grupos con menos de 2 experimentos no permiten comparación. Los sintéticos se informan aparte.",
    }


def _synthetic_summary(rows: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for exp in rows:
        groups[exp["scenario"]].append(exp)
    out = []
    for scenario, items in sorted(groups.items()):
        out.append({"scenario": scenario, "n": len(items), "auc": _summary([_auc(e) for e in items]),
                    "nota": "Sintético/degradado: NO es evidencia real."})
    return out


def _default_db():
    from ..paths import database_path
    return database_path()
