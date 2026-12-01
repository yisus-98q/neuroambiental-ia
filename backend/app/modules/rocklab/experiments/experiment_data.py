"""Carga, resumen y selección de targets de los datasets canónicos."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..paths import dataset_path
from .experiment_config import NUMERIC_FEATURES, TARGETS

REQUIRED = ("row_id", "latitud", "longitud", "pendiente_deg", "elevacion_m", "curvatura", "tpi_m",
            "dist_cauce_m", "evento", "proceso", "litologia", "geomorfologia")
MIN_FEATURE_COVERAGE = 0.95


class DatasetError(ValueError):
    pass


def load_dataset(version: str, path: Path | str | None = None) -> pd.DataFrame:
    path = Path(path) if path else dataset_path(version)
    if not path.is_file():
        raise DatasetError(f"No existe el dataset {version}: {path}. Ejecute `build-data` primero.")
    df = pd.read_csv(path, dtype={"proceso": "string", "litologia": "string", "geomorfologia": "string"})
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise DatasetError(f"{path.name}: faltan columnas {missing}.")
    if version == "v2" and "ndvi_anillo" not in df.columns:
        raise DatasetError(f"{path.name}: v2 debe incluir ndvi_anillo.")
    df["proceso"] = df["proceso"].fillna("").astype(str)
    for col in ("litologia", "geomorfologia"):
        df[col] = df[col].fillna("Sin dato").astype(str)
    if not df["evento"].isin([0, 1]).all():
        raise DatasetError("La columna evento debe ser 0/1.")
    return df


def feature_coverage(df: pd.DataFrame, feature: str) -> float:
    if feature not in df.columns:
        return 0.0
    col = df[feature]
    if feature in ("litologia", "geomorfologia"):
        return float((col.notna() & (col.astype(str) != "Sin dato")).mean())
    return float(col.notna().mean())


def dataset_summary(df: pd.DataFrame, version: str) -> dict:
    events = int(df["evento"].sum())
    coords = df[["latitud", "longitud"]].to_numpy(dtype="float64")
    exact = int(df.duplicated(subset=["latitud", "longitud"]).sum())
    near = 0
    if len(coords) <= 2000:
        for i in range(len(coords)):
            d = _meters(coords[i, 0], coords[i, 1], coords[i + 1:, 0], coords[i + 1:, 1])
            near += int((d < 50.0).sum())
    processes = {str(k): int(v) for k, v in df.loc[df["evento"] == 1, "proceso"].value_counts().sort_index().items()}
    return {
        "version": version,
        "rows": int(len(df)),
        "events": events,
        "absences": int(len(df) - events),
        "processes": processes,
        "bbox": [round(float(coords[:, 0].min()), 6), round(float(coords[:, 1].min()), 6),
                 round(float(coords[:, 0].max()), 6), round(float(coords[:, 1].max()), 6)],
        "exact_duplicates": exact,
        "near_duplicates_lt_50m": near,
        "feature_coverage": {f: round(feature_coverage(df, f), 4)
                             for f in (*NUMERIC_FEATURES, "litologia", "geomorfologia") if f in df.columns},
        "targets": {
            "TODOS": events,
            **{code: int((df["proceso"] == code).sum()) for code in ("1100", "1300", "1500", "1600", "1700")},
        },
    }


def select_target(df: pd.DataFrame, target: str) -> tuple[pd.DataFrame, np.ndarray]:
    """Devuelve (filas, y). Para un código se excluyen los eventos de otros procesos:
    no se usan como negativos porque no son ausencias de ese proceso."""
    if target not in TARGETS:
        raise DatasetError(f"Target no modelable: {target}.")
    if target == "TODOS":
        return df.copy(), df["evento"].to_numpy(dtype=int)
    subset = df[(df["evento"] == 0) | (df["proceso"] == target)].copy()
    y = (subset["proceso"] == target).to_numpy(dtype=int)
    if y.sum() == 0:
        raise DatasetError(f"El target {target} no tiene eventos en este dataset.")
    return subset.reset_index(drop=True), y


def spatial_groups(coords: np.ndarray, blocks: int) -> np.ndarray:
    """Rejilla blocks×blocks por cuantiles de latitud y longitud."""
    if blocks < 2:
        raise DatasetError("blocks debe ser >= 2.")
    qa = np.quantile(coords[:, 0], np.linspace(0, 1, blocks + 1)[1:-1])
    qo = np.quantile(coords[:, 1], np.linspace(0, 1, blocks + 1)[1:-1])
    return np.searchsorted(qa, coords[:, 0]) * blocks + np.searchsorted(qo, coords[:, 1])


def xy_meters(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    lat0 = float(np.mean(lat))
    return np.c_[lon * 111_320.0 * math.cos(math.radians(lat0)), lat * 110_540.0]


def _meters(lat: float, lon: float, lat2: np.ndarray, lon2: np.ndarray) -> np.ndarray:
    dy = (lat - lat2) * 110_540.0
    dx = (lon - lon2) * 111_320.0 * math.cos(math.radians(lat))
    return np.hypot(dx, dy)
