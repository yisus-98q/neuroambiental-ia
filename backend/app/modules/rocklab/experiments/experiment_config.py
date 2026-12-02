"""Contrato de un experimento del NEURO ROCK LAB.

Un experimento es una configuración declarativa e inmutable. Su hash canónico
excluye el ID y las notas: dos configuraciones semánticamente iguales colisionan
aunque provengan de bloques distintos, y el planificador las deduplica.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

SCHEMA = "rocklab.experiment/1"
TARGETS = ("TODOS", "1100", "1300", "1500")
TARGET_LABELS = {
    "TODOS": "Todos los movimientos en masa (181 eventos)",
    "1100": "Código 1100 (33 eventos; probables caídas, código NO confirmado)",
    "1300": "Código 1300 (68 eventos; interpretación NO confirmada)",
    "1500": "Código 1500 (55 eventos; interpretación NO confirmada)",
}
DATASET_VERSIONS = ("v1", "v2")
COORDINATE_COLUMNS = ("latitud", "longitud", "lat", "lon", "x", "y")
CATEGORICAL_FEATURES = ("litologia", "geomorfologia")
NUMERIC_FEATURES = ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "ndvi_anillo")

FEATURE_SETS: dict[str, tuple[str, ...]] = {
    "elevacion": ("elevacion_m",),
    "pendiente": ("pendiente_deg",),
    "pendiente_elevacion": ("pendiente_deg", "elevacion_m"),
    "topo5": ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m"),
    "topo5_lit": ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "litologia"),
    "topo5_geo": ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "geomorfologia"),
    "topo5_lit_geo": ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "litologia",
                      "geomorfologia"),
    "litologia": ("litologia",),
    "geomorfologia": ("geomorfologia",),
    "topo5_ndvi": ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "ndvi_anillo"),
    "topo5_ndvi_lit_geo": ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "ndvi_anillo",
                           "litologia", "geomorfologia"),
    "ndvi": ("ndvi_anillo",),
}
FEATURE_SETS_BY_VERSION = {
    "v1": tuple(k for k, v in FEATURE_SETS.items() if "ndvi_anillo" not in v),
    "v2": tuple(FEATURE_SETS),
}
ALL_FEATURES = set(NUMERIC_FEATURES) | set(CATEGORICAL_FEATURES)
ALGORITHMS = ("dummy_majority", "dummy_stratified", "logistic", "decision_tree", "random_forest",
              "extra_trees", "hist_gradient_boosting", "gradient_boosting", "mlp")
BALANCE_STRATEGIES = ("ninguno", "class_weight", "sub_1_1", "over_1_1", "ratio_2_1")
SYNTHETIC_SCENARIOS = ("etiquetas_mezcladas", "ruido_gaussiano_5", "faltantes_mcar_20",
                       "elevacion_mas_200", "eventos_50")
VALIDATION_SCHEMES = ("espacial", "aleatoria")
MIN_EVENTS = 20


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class ValidationSpec:
    scheme: str = "espacial"
    blocks: int = 4
    folds: int = 5
    buffer_m: float = 500.0
    random_reference: bool = False

    def as_dict(self) -> dict:
        return {"scheme": self.scheme, "blocks": self.blocks, "folds": self.folds,
                "buffer_m": self.buffer_m, "random_reference": self.random_reference}


@dataclass(frozen=True)
class ExperimentConfig:
    id: str
    block: str
    target: str
    dataset_version: str
    features: tuple[str, ...]
    algorithm: str
    hyperparameters: dict[str, Any] = field(default_factory=dict)
    seed: int = 42
    validation: ValidationSpec = field(default_factory=ValidationSpec)
    balance: str = "ninguno"
    scenario: str = "real"
    is_synthetic: bool = False
    notes: str = ""

    def semantic(self) -> dict:
        """Campos que definen el experimento (sin ID, bloque ni notas)."""
        return {
            "schema": SCHEMA,
            "target": self.target,
            "dataset_version": self.dataset_version,
            "features": list(self.features),
            "algorithm": self.algorithm,
            "hyperparameters": self.hyperparameters,
            "seed": self.seed,
            "validation": self.validation.as_dict(),
            "balance": self.balance,
            "scenario": self.scenario,
            "is_synthetic": self.is_synthetic,
        }

    @property
    def config_hash(self) -> str:
        payload = json.dumps(self.semantic(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def as_dict(self) -> dict:
        return {"id": self.id, "block": self.block, **self.semantic(), "notes": self.notes,
                "config_hash": self.config_hash}

    def to_json(self) -> str:
        return json.dumps(self.as_dict(), ensure_ascii=False, sort_keys=True)


def validate_config(cfg: ExperimentConfig) -> list[str]:
    errors: list[str] = []
    if not cfg.id or not cfg.id.startswith("EXP-"):
        errors.append("ID inválido: se espera EXP-0001…EXP-10000.")
    if cfg.block not in tuple("ABCDEF"):
        errors.append(f"Bloque desconocido: {cfg.block}.")
    if cfg.target not in TARGETS:
        errors.append(f"Target no modelable: {cfg.target}. Válidos: {TARGETS}.")
    if cfg.dataset_version not in DATASET_VERSIONS:
        errors.append(f"Versión de datos desconocida: {cfg.dataset_version}.")
    if not cfg.features:
        errors.append("El experimento no tiene variables.")
    bad = [f for f in cfg.features if f not in ALL_FEATURES]
    if bad:
        errors.append(f"Variables inexistentes: {bad}.")
    coords = [f for f in cfg.features if f.lower() in COORDINATE_COLUMNS]
    if coords:
        errors.append(f"Coordenadas como variable (fuga espacial): {coords}.")
    if cfg.dataset_version == "v1" and "ndvi_anillo" in cfg.features:
        errors.append("El NDVI no existe en v1.")
    if cfg.algorithm not in ALGORITHMS:
        errors.append(f"Algoritmo desconocido: {cfg.algorithm}.")
    if cfg.balance not in BALANCE_STRATEGIES:
        errors.append(f"Estrategia de balance desconocida: {cfg.balance}.")
    if cfg.validation.scheme not in VALIDATION_SCHEMES:
        errors.append(f"Esquema de validación desconocido: {cfg.validation.scheme}.")
    if not 2 <= cfg.validation.blocks <= 10:
        errors.append("blocks debe estar entre 2 y 10.")
    if not 3 <= cfg.validation.folds <= 10:
        errors.append("folds debe estar entre 3 y 10.")
    if cfg.validation.buffer_m < 0:
        errors.append("buffer_m no puede ser negativo.")
    if not 0 <= cfg.seed < 2**32:
        errors.append("Semilla fuera de rango.")
    if cfg.scenario == "real" and cfg.is_synthetic:
        errors.append("Un escenario real no puede marcarse como sintético.")
    if cfg.scenario != "real" and not cfg.is_synthetic:
        errors.append("Un escenario degradado debe marcarse como sintético.")
    if cfg.scenario != "real" and cfg.scenario not in SYNTHETIC_SCENARIOS:
        errors.append(f"Escenario sintético desconocido: {cfg.scenario}.")
    try:
        json.dumps(cfg.hyperparameters, ensure_ascii=False)
    except (TypeError, ValueError):
        errors.append("Hiperparámetros no serializables.")
    return errors


def require_valid(cfg: ExperimentConfig) -> None:
    errors = validate_config(cfg)
    if errors:
        raise ConfigError("; ".join(errors))
