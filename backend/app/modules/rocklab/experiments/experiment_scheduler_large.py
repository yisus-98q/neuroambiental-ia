"""Planificador determinista de los 10.000 experimentos (bloques A–F).

Cada bloque tiene una cuota exacta y un generador propio de configuraciones
semánticamente distintas. La deduplicación global por hash canónico se verifica
al final: si falta o sobra una configuración, el plan no se entrega.

La diversidad es real, no cosmética:
- La logística es determinista; donde no hay semilla que valga se varía `C`.
- Los modelos estocásticos varían semilla, arquitectura o hiperparámetros.
- Los bloques D/E/F no repiten una configuración cambiando solo el ID.
"""
from __future__ import annotations

import itertools
from collections import Counter

import numpy as np

from .experiment_config import (
    FEATURE_SETS,
    ExperimentConfig,
    ValidationSpec,
    validate_config,
)
from .experiment_search import DEFAULTS, SPACES, unique_samples

BLOCKS_LARGE = {"A": 2000, "B": 2500, "C": 2000, "D": 1500, "E": 1000, "F": 1000}
BLOCK_TITLES_LARGE = {
    "A": "Bases y variables (2.000)",
    "B": "Hiperparámetros (2.500)",
    "C": "Combinaciones territoriales (2.000)",
    "D": "Estabilidad (1.500)",
    "E": "Balance de clases (1.000)",
    "F": "Sintéticos/degradados (1.000)",
}
TARGETS_WITH_CODE = ("TODOS", "1100", "1300", "1500")
VARS7 = ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "litologia", "geomorfologia")
C_GRID_5 = (0.1, 0.3, 1.0, 3.0, 10.0)
C_GRID_30 = tuple(round(float(x), 6) for x in np.logspace(-3, 2, 30))
C_GRID_50 = tuple(round(float(x), 6) for x in np.logspace(-3, 2, 50))
SEEDS_5 = (42, 142, 242, 342, 442)
V1_FEATURE_KEYS = [k for k, v in FEATURE_SETS.items() if "ndvi_anillo" not in v]
V2_FEATURE_KEYS = list(FEATURE_SETS)


def _cfg_large(block, target, version, feature_key, algorithm, params=None, seed=42,
               blocks=4, balance="ninguno", scenario="real", is_synthetic=False,
               random_reference=False, notes=""):
    features = FEATURE_SETS[feature_key] if isinstance(feature_key, str) else tuple(feature_key)
    merged = dict(DEFAULTS.get(algorithm, {}))
    if params:
        merged.update(params)
    return ExperimentConfig(
        id="", block=block, target=target, dataset_version=version, features=features,
        algorithm=algorithm, hyperparameters=merged, seed=seed,
        validation=ValidationSpec(blocks=blocks, random_reference=random_reference),
        balance=balance, scenario=scenario, is_synthetic=is_synthetic, notes=notes)


def _space_size(algorithm: str) -> int:
    space = SPACES.get(algorithm)
    if not space:
        return 1
    total = 1
    for values in space.values():
        total *= len(values)
    return total


def _block_a_large(seed: int) -> list[ExperimentConfig]:
    """2.000 bases: nulos, algoritmos, grupos de variables y semillas/C."""
    rng = np.random.default_rng(seed)
    out: list[ExperimentConfig] = []
    # 16 líneas base nulas: un AUC de 0,5 no es un logro.
    for target in TARGETS_WITH_CODE:
        for version in ("v1", "v2"):
            for algorithm in ("dummy_majority", "dummy_stratified"):
                out.append(_cfg_large("A", target, version, "elevacion", algorithm, seed=42,
                                      random_reference=True,
                                      notes="Línea base nula: no aprende de las variables."))
    groups: dict[tuple[str, str, str], list[ExperimentConfig]] = {}
    for version in ("v1", "v2"):
        feature_keys = V1_FEATURE_KEYS if version == "v1" else V2_FEATURE_KEYS
        for target in TARGETS_WITH_CODE:
            for algorithm in ("logistic", "decision_tree", "random_forest", "extra_trees", "mlp"):
                pool: list[ExperimentConfig] = []
                for key in feature_keys:
                    if algorithm == "logistic":
                        # Determinista: la semilla no cambia el ajuste; se varía C.
                        for c in C_GRID_5:
                            pool.append(_cfg_large("A", target, version, key, algorithm,
                                                   params={"C": c}, seed=42,
                                                   random_reference=True,
                                                   notes="Modelo base: comparación de algoritmos y variables."))
                    else:
                        for exp_seed in SEEDS_5:
                            pool.append(_cfg_large("A", target, version, key, algorithm,
                                                   params=None, seed=exp_seed,
                                                   notes="Modelo base: comparación de algoritmos y variables."))
                rng.shuffle(pool)
                groups[(version, target, algorithm)] = pool

    keys = sorted(groups)
    cursor = {k: 0 for k in keys}
    while len(out) < BLOCKS_LARGE["A"]:
        added = False
        for key in keys:
            if len(out) >= BLOCKS_LARGE["A"]:
                break
            pool = groups[key]
            if cursor[key] < len(pool):
                out.append(pool[cursor[key]])
                cursor[key] += 1
                added = True
        if not added:
            break
    if len(out) != BLOCKS_LARGE["A"]:
        raise RuntimeError(f"Bloque A: {len(out)} configuraciones, se esperaban {BLOCKS_LARGE['A']}.")
    return out


# (algoritmo, versión, cuota, grupos de variables)
B_ALLOC = (
    ("logistic", "v1", 250, ("topo5", "topo5_lit", "topo5_geo")),
    ("decision_tree", "v1", 250, ("topo5", "topo5_lit_geo")),
    ("random_forest", "v1", 400, ("topo5_lit_geo", "topo5_geo")),
    ("extra_trees", "v1", 350, ("topo5_geo", "topo5_lit_geo")),
    ("hist_gradient_boosting", "v1", 350, ("topo5_lit", "topo5")),
    ("gradient_boosting", "v1", 150, ("topo5", "topo5_lit", "topo5_geo")),
    ("mlp", "v1", 400, ("topo5", "topo5_lit_geo")),
    ("random_forest", "v2", 150, ("topo5_ndvi_lit_geo", "topo5_ndvi")),
    ("hist_gradient_boosting", "v2", 100, ("topo5_ndvi_lit_geo", "topo5_ndvi")),
    ("mlp", "v2", 100, ("topo5_ndvi", "topo5_ndvi_lit_geo")),
)


def _block_b_large(seed: int) -> list[ExperimentConfig]:
    """2.500 búsquedas aleatorias pre-registradas, con cuota por algoritmo."""
    out: list[ExperimentConfig] = []
    seen: set[str] = set()
    for idx, (algorithm, version, quota, feature_keys) in enumerate(B_ALLOC):
        size = _space_size(algorithm)
        params_list = unique_samples(algorithm, size, np.random.default_rng(seed + 1000 + idx))
        if len(params_list) != size:
            raise RuntimeError(f"Bloque B: espacio incompleto para {algorithm}: "
                               f"{len(params_list)}/{size} combinaciones.")
        groups = [(target, key) for target in TARGETS_WITH_CODE for key in feature_keys]
        cursors = {g: 0 for g in groups}
        taken = 0
        while taken < quota:
            added = False
            for target, key in groups:
                if taken >= quota:
                    break
                i = cursors[(target, key)]
                if i >= len(params_list):
                    continue
                cursors[(target, key)] += 1
                note = ("Búsqueda aleatoria pre-registrada; ranking exploratorio." if version == "v1"
                        else "Búsqueda aleatoria en v2 (ablación NDVI).")
                cfg = _cfg_large("B", target, version, key, algorithm, params=params_list[i],
                                 seed=1042, notes=note)
                h = cfg.config_hash
                if h in seen:
                    continue
                seen.add(h)
                out.append(cfg)
                taken += 1
                added = True
            if not added:
                raise RuntimeError(f"Bloque B: no se pudieron generar {quota} configuraciones únicas "
                                   f"para {algorithm} ({version}).")
    if len(out) != BLOCKS_LARGE["B"]:
        raise RuntimeError(f"Bloque B: {len(out)} configuraciones, se esperaban {BLOCKS_LARGE['B']}.")
    return out


def _block_c_large(seed: int) -> list[ExperimentConfig]:
    """2.000 combinaciones de subconjuntos de las 7 variables × target × C."""
    subsets = []
    for size in range(1, 8):
        for combo in itertools.combinations(VARS7, size):
            subsets.append(combo)
    rng = np.random.default_rng(seed)
    rng.shuffle(subsets)
    out: list[ExperimentConfig] = []
    # 125 subconjuntos × 4 targets × 4 valores de C = 2.000.
    for target in TARGETS_WITH_CODE:
        for c in (1.0, 0.1, 3.0, 10.0):
            for subset in subsets[:125]:
                out.append(_cfg_large("C", target, "v1", subset, "logistic", params={"C": c},
                                      seed=1043,
                                      notes="Subconjunto de 7 variables; comparación pareada contra topo5."))
    if len(out) != BLOCKS_LARGE["C"]:
        raise RuntimeError(f"Bloque C: {len(out)} configuraciones, se esperaban {BLOCKS_LARGE['C']}.")
    return out


D_BASES = (
    ("logistic", "topo5", "TODOS", "ninguno"),
    ("random_forest", "topo5", "TODOS", "ninguno"),
    ("hist_gradient_boosting", "topo5", "TODOS", "ninguno"),
    ("mlp", "topo5", "TODOS", "ninguno"),
    ("random_forest", "topo5_geo", "TODOS", "ninguno"),
    ("logistic", "topo5", "1500", "ninguno"),
    ("random_forest", "topo5", "1500", "ninguno"),
    ("hist_gradient_boosting", "topo5_lit_geo", "TODOS", "ninguno"),
    ("decision_tree", "topo5", "TODOS", "ninguno"),
    ("extra_trees", "topo5", "TODOS", "ninguno"),
)


def _block_d_large() -> list[ExperimentConfig]:
    """1.500 estabilidades: 30 valores de C o 30 semillas × 5 bloques espaciales."""
    out: list[ExperimentConfig] = []
    for algorithm, feature_key, target, balance in D_BASES:
        for variant in range(150):
            blocks = 3 + (variant % 5)
            if algorithm == "logistic":
                params = {"C": C_GRID_30[variant // 5]}
                exp_seed = 1142
                note = "Estabilidad: 30 valores de C (logística determinista) × 5 bloques espaciales."
            else:
                params = None
                exp_seed = 1142 + (variant // 5)
                note = "Estabilidad: 30 semillas × 5 bloques espaciales."
            out.append(_cfg_large("D", target, "v1", feature_key, algorithm, params=params,
                                  seed=exp_seed, blocks=blocks, balance=balance, notes=note))
    if len(out) != BLOCKS_LARGE["D"]:
        raise RuntimeError(f"Bloque D: {len(out)} configuraciones, se esperaban {BLOCKS_LARGE['D']}.")
    return out


def _block_e_large() -> list[ExperimentConfig]:
    """1.000 combinaciones de balance × target × C/semilla, solo en entrenamiento."""
    out: list[ExperimentConfig] = []
    for target in TARGETS_WITH_CODE:
        for strategy in ("ninguno", "class_weight", "sub_1_1", "over_1_1", "ratio_2_1"):
            for variant in range(50):
                if strategy in ("ninguno", "class_weight"):
                    params = {"C": C_GRID_50[variant]}
                    exp_seed = 1242
                    note = "Balance + estabilidad de C; el balance se aplica SOLO en entrenamiento."
                else:
                    params = None
                    exp_seed = 1242 + variant
                    note = "Balance con remuestreo: 50 semillas; solo en entrenamiento."
                out.append(_cfg_large("E", target, "v1", "topo5", "logistic", params=params,
                                      seed=exp_seed, balance=strategy, notes=note))
    if len(out) != BLOCKS_LARGE["E"]:
        raise RuntimeError(f"Bloque E: {len(out)} configuraciones, se esperaban {BLOCKS_LARGE['E']}.")
    return out


def _block_f_large() -> list[ExperimentConfig]:
    """1.000 escenarios sintéticos/degradados; SIEMPRE separados de los reales."""
    out: list[ExperimentConfig] = []
    for scenario in ("etiquetas_mezcladas", "ruido_gaussiano_5", "faltantes_mcar_20",
                     "elevacion_mas_200", "eventos_50"):
        for algorithm in ("logistic", "random_forest", "hist_gradient_boosting", "mlp"):
            for variant in range(50):
                if algorithm == "logistic":
                    params = {"C": C_GRID_50[variant]}
                    exp_seed = 1342
                else:
                    params = None
                    exp_seed = 1342 + variant
                out.append(_cfg_large("F", "TODOS", "v1", "topo5", algorithm, params=params,
                                      seed=exp_seed, scenario=scenario, is_synthetic=True,
                                      notes="Estrés del pipeline; NO es evidencia real y se informa aparte."))
    if len(out) != BLOCKS_LARGE["F"]:
        raise RuntimeError(f"Bloque F: {len(out)} configuraciones, se esperaban {BLOCKS_LARGE['F']}.")
    return out


def build_plan_large(total: int = 10000, seed: int = 42) -> list[ExperimentConfig]:
    """Devuelve exactamente 10.000 configuraciones únicas, con IDs EXP-00001…EXP-10000."""
    if total != 10000:
        raise ValueError("El plan grande está definido para exactamente 10.000 experimentos.")
    blocks: list[ExperimentConfig] = []
    seen: set[str] = set()

    def add(items: list[ExperimentConfig]) -> None:
        for cfg in items:
            h = cfg.config_hash
            if h in seen:
                continue
            seen.add(h)
            blocks.append(cfg)

    add(_block_a_large(seed))
    add(_block_b_large(seed))
    add(_block_c_large(seed))
    add(_block_d_large())
    add(_block_e_large())
    add(_block_f_large())

    counts = Counter(c.block for c in blocks)
    if len(blocks) != total or dict(counts) != BLOCKS_LARGE:
        raise RuntimeError(f"El plan generó {len(blocks)} configuraciones únicas, no {total}: "
                           f"{dict(counts)}; esperado {BLOCKS_LARGE}.")

    plan: list[ExperimentConfig] = []
    for i, cfg in enumerate(blocks, start=1):
        plan.append(ExperimentConfig(
            id=f"EXP-{i:05d}", block=cfg.block, target=cfg.target, dataset_version=cfg.dataset_version,
            features=cfg.features, algorithm=cfg.algorithm, hyperparameters=cfg.hyperparameters,
            seed=cfg.seed, validation=cfg.validation, balance=cfg.balance, scenario=cfg.scenario,
            is_synthetic=cfg.is_synthetic, notes=cfg.notes))

    errors = [(c.id, validate_config(c)) for c in plan if validate_config(c)]
    if errors:
        raise RuntimeError(f"El plan contiene configuraciones inválidas: {errors[:5]}")
    if len({c.config_hash for c in plan}) != len(plan):
        raise RuntimeError("El plan contiene hashes duplicados tras asignar IDs.")
    return plan


def plan_summary_large(plan: list[ExperimentConfig]) -> dict:
    return {
        "total": len(plan),
        "unique_hashes": len({c.config_hash for c in plan}),
        "blocks": dict(sorted(Counter(c.block for c in plan).items())),
        "targets": dict(sorted(Counter(c.target for c in plan).items())),
        "versions": dict(sorted(Counter(c.dataset_version for c in plan).items())),
        "algorithms": dict(sorted(Counter(c.algorithm for c in plan).items())),
        "balance": dict(sorted(Counter(c.balance for c in plan).items())),
        "synthetic": sum(c.is_synthetic for c in plan),
        "real": sum(not c.is_synthetic for c in plan),
        "block_titles": BLOCK_TITLES_LARGE,
    }
