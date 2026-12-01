"""Ejecución secuencial, reanudable y cancelable de una campaña del laboratorio."""
from __future__ import annotations

import json
import math
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from app.core import hardware

from ..paths import (
    dataset_path,
    ensure_dirs,
    experiments_dir,
    manifests_dir,
    plans_dir,
    project_root,
)
from .experiment_checkpoint import (
    CampaignLock,
    CancelledByUser,
    atomic_write_json,
    check_cancel,
    clear_cancel,
    sha256_file,
)
from .experiment_config import ExperimentConfig
from .experiment_data import dataset_summary, load_dataset, select_target
from .experiment_metrics import evaluate
from .experiment_memory_monitor import available_mb, check as memory_check
from .experiment_registry import ExperimentRegistry
from .experiment_scheduler import BLOCK_TITLES, build_plan, plan_summary
from .experiment_scheduler_large import build_plan_large, plan_summary_large
from .experiment_validator import validate_against_dataset

CAMPAIGN_ID_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        value = float(value)
        return value if math.isfinite(value) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def _plan_hash(plan: list[ExperimentConfig]) -> str:
    import hashlib
    payload = "\n".join(c.config_hash for c in plan).encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def plan_campaign(campaign_id: str, name: str | None = None, seed: int = 42,
                  replace: bool = False, size: int = 1000) -> dict:
    if not campaign_id or set(campaign_id) - CAMPAIGN_ID_OK:
        raise ValueError("ID de campaña inválido: use letras, números, guion o guion bajo.")
    ensure_dirs()
    if size == 1000:
        plan = build_plan(seed)
        summary = plan_summary(plan)
        name = name or "NEURO ROCK AUTOEXPERIMENT 1000"
    elif size == 10000:
        plan = build_plan_large(10000, seed)
        summary = plan_summary_large(plan)
        name = name or "NEURO ROCK AUTOEXPERIMENT 10000"
    else:
        raise ValueError("Tamaño de campaña no soportado: use 1000 o 10000.")
    config_hash = _plan_hash(plan)
    plan_path = plans_dir() / f"{campaign_id}.json"
    payload = {
        "schema": "rocklab.plan/1",
        "campaign_id": campaign_id,
        "name": name,
        "seed": seed,
        "created_at": _now(),
        "config_hash": config_hash,
        "summary": summary,
        "experiments": [c.as_dict() for c in plan],
    }
    with CampaignLock():
        atomic_write_json(plan_path, _jsonable(payload))
        versioned = manifests_dir() / f"plan_{campaign_id}.json"
        atomic_write_json(versioned, _jsonable(payload))
        registry = ExperimentRegistry(_db_path())
        try:
            registry.create_campaign(campaign_id, name, config_hash, str(plan_path), replace=replace)
            inserted = registry.add_experiments(campaign_id, plan)
            registry.update_campaign(campaign_id, "planificada", str(plan_path))
            counts = registry.counts(campaign_id)
        finally:
            registry.close()
    return {"campaign_id": campaign_id, "plan_path": str(plan_path), "versioned_plan": str(versioned),
            "inserted": inserted, "config_hash": config_hash, "summary": summary, "counts": counts}


def _db_path() -> Path:
    from ..paths import database_path
    return database_path()


def _dataset_summaries(data_paths: dict[str, Path] | None = None) -> dict[str, dict]:
    out = {}
    for version in ("v1", "v2"):
        path = (data_paths or {}).get(version) or dataset_path(version)
        if Path(path).is_file():
            df = load_dataset(version, path)
            out[version] = dataset_summary(df, version)
    return out


def _apply_scenario(df: pd.DataFrame, y: np.ndarray, cfg: ExperimentConfig) -> tuple[pd.DataFrame, np.ndarray]:
    if cfg.scenario == "real":
        return df, y
    rng = np.random.default_rng(cfg.seed + 7)
    df = df.copy()
    if cfg.scenario == "etiquetas_mezcladas":
        y = rng.permutation(y)
    elif cfg.scenario == "ruido_gaussiano_5":
        for col in ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m"):
            sd = float(df[col].std())
            if sd > 0:
                df[col] = df[col] + rng.normal(0.0, 0.05 * sd, size=len(df))
    elif cfg.scenario == "faltantes_mcar_20":
        n = int(round(0.20 * len(df)))
        idx = rng.choice(len(df), size=n, replace=False)
        df.loc[df.index[idx], "pendiente_deg"] = np.nan
    elif cfg.scenario == "elevacion_mas_200":
        lo, hi = float(df["elevacion_m"].min()), float(df["elevacion_m"].max())
        df["elevacion_m"] = (df["elevacion_m"] + 200.0).clip(lo, hi)
    elif cfg.scenario == "eventos_50":
        pos = np.flatnonzero(y == 1)
        keep_pos = rng.choice(pos, size=max(1, len(pos) // 2), replace=False)
        keep = np.sort(np.r_[np.flatnonzero(y == 0), keep_pos])
        df = df.iloc[keep].reset_index(drop=True)
        y = y[keep]
    else:
        raise ValueError(f"Escenario sintético desconocido: {cfg.scenario}")
    return df, y


def _artifact_path(experiment_id: str) -> Path:
    return experiments_dir() / f"{experiment_id}.json"


def run_experiment(cfg: ExperimentConfig, df: pd.DataFrame, summaries: dict[str, dict]) -> dict:
    issues = validate_against_dataset(cfg, summaries)
    if issues:
        return {"status": "omitido", "error": "; ".join(issues), "metrics": None, "folds": [],
                "resources": {}, "artifact_path": None, "artifact_sha256": None}

    subset, y = select_target(df, cfg.target)
    subset, y = _apply_scenario(subset, y, cfg)
    X = subset[list(cfg.features)]
    coords = subset[["latitud", "longitud"]].to_numpy(dtype="float64")

    avail0 = available_mb()
    proc0 = round(hardware.process_current_bytes() / 2**20, 1)
    t0 = time.time()
    check_cancel()
    metrics = evaluate(cfg, X, y, coords)
    duration = round(time.time() - t0, 2)
    resources = {
        "duracion_s": duration,
        "ram_disponible_inicio_mb": avail0,
        "ram_disponible_fin_mb": available_mb(),
        "proceso_inicio_mb": proc0,
        "proceso_fin_mb": round(hardware.process_current_bytes() / 2**20, 1),
        "pico_proceso_mb": round(hardware.process_peak_bytes() / 2**20, 1),
        "perfil": hardware.detect_profile().name,
        "n_filas": int(len(subset)),
        "n_eventos": int(y.sum()),
        "n_ausencias": int(len(y) - y.sum()),
    }
    payload = {
        "schema": "rocklab.result/1",
        "experiment": cfg.as_dict(),
        "dataset": summaries.get(cfg.dataset_version),
        "metrics": metrics,
        "resources": resources,
        "created_at": _now(),
    }
    artifact = _artifact_path(cfg.id)
    sha = atomic_write_json(artifact, _jsonable(payload))
    return {"status": "completado", "error": None, "metrics": metrics, "folds": metrics.get("pliegues_espaciales", []),
            "resources": resources, "artifact_path": str(artifact), "artifact_sha256": sha}


def _select_pending(registry: ExperimentRegistry, campaign_id: str, blocks: tuple[str, ...] | None,
                    per_block: int | None, limit: int | None, ids: tuple[str, ...] | None = None) -> list[dict]:
    rows = registry.list_experiments(campaign_id, status="planificado", blocks=blocks)
    rows += registry.list_experiments(campaign_id, status="interrumpido", blocks=blocks)
    rows.sort(key=lambda r: r["id"])
    if ids:
        wanted = set(ids)
        rows = [r for r in rows if r["id"] in wanted]
    if per_block:
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in rows:
            grouped[row["block"]].append(row)
        picked = []
        for block in sorted(grouped):
            picked.extend(grouped[block][:per_block])
        rows = sorted(picked, key=lambda r: r["id"])
    if limit:
        rows = rows[:limit]
    return rows


def _campaign_status(registry: ExperimentRegistry, campaign_id: str, stopped_reason: str | None) -> str:
    counts = registry.counts(campaign_id)
    pending = counts.get("planificado", 0) + counts.get("interrumpido", 0) + counts.get("en_proceso", 0)
    if stopped_reason == "cancelada":
        return "cancelada"
    if stopped_reason == "memoria":
        return "pausada_memoria"
    if pending:
        return "pausada_limite"
    if counts.get("fallido", 0) or counts.get("omitido", 0):
        return "completada_con_incidencias"
    return "completada"


def run_campaign(campaign_id: str, limit: int | None = None, per_block: int | None = None,
                 blocks: tuple[str, ...] | None = None, min_free_mb: float = 150.0,
                 data_paths: dict[str, Path] | None = None, retry_failed: bool = False,
                 ids: tuple[str, ...] | None = None) -> dict:
    ensure_dirs()
    clear_cancel()
    with CampaignLock():
        registry = ExperimentRegistry(_db_path())
        try:
            campaign = registry.get_campaign(campaign_id)
            if not campaign:
                raise ValueError(f"No existe la campaña {campaign_id}. Ejecute `plan` primero.")
            registry.recover_stale(campaign_id)
            if retry_failed:
                registry.retry_failed(campaign_id)
            registry.update_campaign(campaign_id, "en_proceso")
            registry.log(campaign_id, "ejecucion_iniciada",
                         {"limit": limit, "per_block": per_block, "blocks": blocks, "min_free_mb": min_free_mb})
            summaries = _dataset_summaries(data_paths)
            datasets = {}
            for version in ("v1", "v2"):
                path = (data_paths or {}).get(version) or dataset_path(version)
                if Path(path).is_file():
                    datasets[version] = load_dataset(version, path)
            pending = _select_pending(registry, campaign_id, blocks, per_block, limit, ids)
            if not pending:
                status = _campaign_status(registry, campaign_id, None)
                registry.update_campaign(campaign_id, status)
                return {"campaign_id": campaign_id, "executed": 0, "status": status,
                        "counts": registry.counts(campaign_id)}
            stopped = None
            executed = 0
            for row in pending:
                try:
                    check_cancel()
                except CancelledByUser as exc:
                    registry.log(campaign_id, "cancelacion_detectada", {"experiment": row["id"]})
                    stopped = "cancelada"
                    registry.finish(row["id"], "interrumpido", error=str(exc))
                    break
                ok, mem = memory_check(row["algorithm"], summaries.get(row["dataset_version"], {}).get("rows", 800),
                                       min_free_mb)
                if not ok:
                    registry.log(campaign_id, "pausa_memoria", {"experiment": row["id"], **mem})
                    stopped = "memoria"
                    break
                if not registry.claim(row["id"]):
                    continue
                try:
                    cfg = _config_from_row(row)
                    if cfg.dataset_version not in datasets:
                        raise ValueError(f"No está disponible el dataset {cfg.dataset_version}.")
                    result = run_experiment(cfg, datasets[cfg.dataset_version], summaries)
                    registry.finish(row["id"], result["status"], metrics=_jsonable(result["metrics"]),
                                    resources=_jsonable(result["resources"]), error=result["error"],
                                    artifact_path=result["artifact_path"],
                                    artifact_sha256=result["artifact_sha256"], folds=result["folds"])
                    registry.log(campaign_id, "experimento_terminado",
                                 {"experiment": row["id"], "status": result["status"]})
                    executed += 1
                except CancelledByUser as exc:
                    registry.finish(row["id"], "interrumpido", error=str(exc))
                    registry.log(campaign_id, "cancelacion_durante_experimento", {"experiment": row["id"]})
                    stopped = "cancelada"
                    break
                except Exception as exc:  # noqa: BLE001 - un fallo no detiene la campaña
                    short = "".join(traceback.format_exception_only(type(exc), exc)).strip()[:1200]
                    registry.finish(row["id"], "fallido", error=short)
                    registry.log(campaign_id, "experimento_fallido", {"experiment": row["id"], "error": short})
                    executed += 1
            status = _campaign_status(registry, campaign_id, stopped)
            registry.update_campaign(campaign_id, status)
            registry.log(campaign_id, "ejecucion_terminada", {"status": status, "ejecutados": executed})
            return {"campaign_id": campaign_id, "executed": executed, "status": status,
                    "counts": registry.counts(campaign_id)}
        finally:
            registry.close()


def _config_from_row(row: dict) -> ExperimentConfig:
    from .experiment_config import ValidationSpec
    return ExperimentConfig(
        id=row["id"], block=row["block"], target=row["target"], dataset_version=row["dataset_version"],
        features=tuple(row["features"]), algorithm=row["algorithm"], hyperparameters=row["hyperparameters"],
        seed=row["seed"], validation=ValidationSpec(**row["validation"]), balance=row["balance"],
        scenario=row["scenario"], is_synthetic=bool(row["is_synthetic"]), notes=row.get("notes") or "")


def status_campaign(campaign_id: str) -> dict:
    registry = ExperimentRegistry(_db_path())
    try:
        campaign = registry.get_campaign(campaign_id)
        if not campaign:
            raise ValueError(f"No existe la campaña {campaign_id}.")
        counts = registry.counts(campaign_id)
        pending = registry.list_experiments(campaign_id, status="planificado", limit=5)
        return {"campaign": campaign, "counts": counts, "pending_examples": [r["id"] for r in pending],
                "events": registry.events(campaign_id, limit=10)}
    finally:
        registry.close()
