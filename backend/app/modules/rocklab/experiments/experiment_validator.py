"""Validación previa de una configuración contra el dataset real.

Un experimento se omite (con motivo) si el target tiene pocos eventos, una variable
no tiene cobertura, o la configuración usa coordenadas como variable. No se
"arregla" el experimento en silencio.
"""
from __future__ import annotations

from .experiment_config import MIN_EVENTS, ExperimentConfig, validate_config
from .experiment_data import MIN_FEATURE_COVERAGE


def validate_against_dataset(cfg: ExperimentConfig, summaries: dict[str, dict]) -> list[str]:
    issues = validate_config(cfg)
    if issues:
        return issues
    summary = summaries.get(cfg.dataset_version)
    if summary is None:
        return [f"No hay resumen del dataset {cfg.dataset_version}."]
    events = summary.get("targets", {}).get(cfg.target)
    if events is None:
        return [f"El target {cfg.target} no existe en {cfg.dataset_version}."]
    if events < MIN_EVENTS:
        return [f"Target {cfg.target}: {events} eventos; mínimo {MIN_EVENTS} para un experimento estable."]
    coverage = summary.get("feature_coverage", {})
    for feature in cfg.features:
        value = coverage.get(feature)
        if value is None:
            issues.append(f"Variable sin datos en {cfg.dataset_version}: {feature}.")
        elif value < MIN_FEATURE_COVERAGE:
            issues.append(f"Cobertura insuficiente de {feature}: {value:.1%} < {MIN_FEATURE_COVERAGE:.0%}.")
    if cfg.is_synthetic and cfg.scenario == "real":
        issues.append("Escenario sintético mal marcado.")
    return issues


def comparable_key(exp: dict) -> tuple:
    """Dos experimentos solo son comparables si comparten target, datos, partición,
    balance y naturaleza (real/sintético)."""
    validation = exp.get("validation") or {}
    return (exp.get("target"), exp.get("dataset_version"), validation.get("scheme"), validation.get("blocks"),
            validation.get("folds"), validation.get("buffer_m"), exp.get("balance"), exp.get("scenario"),
            bool(exp.get("is_synthetic")))
