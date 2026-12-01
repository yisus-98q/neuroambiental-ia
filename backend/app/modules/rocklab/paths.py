"""Rutas del NEURO ROCK LAB.

Los datos derivados y los resultados viven en `data/rocklab/` (ignorado por Git).
Los manifiestos y el plan versionado viven en `datasets/rocklab/`.
"""
from __future__ import annotations

import os
from pathlib import Path


def project_root() -> Path:
    # backend/app/modules/rocklab/paths.py -> raíz del repositorio
    return Path(__file__).resolve().parents[4]


def rocklab_dir() -> Path:
    """Directorio de trabajo del laboratorio; se puede mover con NEURO_ROCKLAB_DIR."""
    override = os.environ.get("NEURO_ROCKLAB_DIR", "").strip()
    return Path(override) if override else project_root() / "data" / "rocklab"


def processed_dir() -> Path:
    return rocklab_dir() / "processed"


def plans_dir() -> Path:
    return rocklab_dir() / "plans"


def experiments_dir() -> Path:
    return rocklab_dir() / "experiments"


def checkpoints_dir() -> Path:
    return rocklab_dir() / "checkpoints"


def reports_dir() -> Path:
    return rocklab_dir() / "reports"


def manifests_dir() -> Path:
    # Los manifiestos SÍ se versionan: son pequeños y documentan la procedencia.
    return project_root() / "datasets" / "rocklab" / "manifests"


def database_path() -> Path:
    override = os.environ.get("NEURO_ROCKLAB_DB", "").strip()
    return Path(override) if override else rocklab_dir() / "rocklab.db"


def dataset_path(version: str) -> Path:
    return processed_dir() / f"rocklab_{version}.csv"


def cancel_flag() -> Path:
    return rocklab_dir() / "cancel.flag"


def lock_path() -> Path:
    return rocklab_dir() / "campaign.lock"


def ensure_dirs() -> None:
    for path in (processed_dir(), plans_dir(), experiments_dir(), checkpoints_dir(), reports_dir(), manifests_dir()):
        path.mkdir(parents=True, exist_ok=True)
