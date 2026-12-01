"""Planificador determinista de los 1.000 experimentos (bloques A–F).

El plan se construye, se deduplica por hash canónico y se valida antes de ejecutar.
Si una configuración no es válida o no hay datos suficientes, el runner la marca
`omitido` con su motivo; nunca se rellena el número de experimentos.
"""
from __future__ import annotations

import itertools
from collections import Counter

import numpy as np

from .experiment_config import (
    FEATURE_SETS,
    TARGETS,
    ExperimentConfig,
    ValidationSpec,
    validate_config,
)
from .experiment_search import DEFAULTS, unique_samples

BLOCKS = ("A", "B", "C", "D", "E", "F")
BLOCK_TITLES = {
    "A": "Bases y variables",
    "B": "Hiperparámetros",
    "C": "Combinaciones territoriales",
    "D": "Estabilidad",
    "E": "Balance de clases",
    "F": "Sintéticos/degradados",
}
TARGETS_WITH_CODE = ("TODOS", "1100", "1300", "1500")
VARS7 = ("pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "litologia", "geomorfologia")


def _cfg(block: str, target: str, version: str, feature_key: str | tuple[str, ...], algorithm: str,
         params: dict | None = None, seed: int = 42, blocks: int = 4, balance: str = "ninguno",
         scenario: str = "real", is_synthetic: bool = False, random_reference: bool = False,
         notes: str = "") -> ExperimentConfig:
    features = FEATURE_SETS[feature_key] if isinstance(feature_key, str) else tuple(feature_key)
    return ExperimentConfig(
        id="", block=block, target=target, dataset_version=version, features=features,
        algorithm=algorithm, hyperparameters=dict(params if params is not None else DEFAULTS[algorithm]),
        seed=seed, validation=ValidationSpec(blocks=blocks, random_reference=random_reference),
        balance=balance, scenario=scenario, is_synthetic=is_synthetic, notes=notes)


def _block_a(rng: np.random.Generator) -> list[ExperimentConfig]:
    out: list[ExperimentConfig] = []
    # 16 líneas base nulas: demuestran que un AUC de 0,5 no es un logro.
    for target in TARGETS_WITH_CODE:
        for version in ("v1", "v2"):
            for algorithm in ("dummy_majority", "dummy_stratified"):
                out.append(_cfg("A", target, version, "elevacion", algorithm, seed=42, random_reference=True,
                                notes="Línea base nula: no aprende de las variables."))
    # 184 configuraciones reales, repartidas en round-robin por target/versión/algoritmo.
    groups: dict[tuple[str, str, str], list[ExperimentConfig]] = {}
    for version in ("v1", "v2"):
        feature_keys = [k for k, v in FEATURE_SETS.items() if "ndvi_anillo" not in v or version == "v2"]
        for target in TARGETS_WITH_CODE:
            for algorithm in ("logistic", "decision_tree", "random_forest"):
                pool = [_cfg("A", target, version, key, algorithm, seed=42,
                             random_reference=algorithm in ("logistic", "dummy_majority"))
                        for key in feature_keys]
                rng.shuffle(pool)
                groups[(version, target, algorithm)] = pool
    keys = sorted(groups)
    cursor = {k: 0 for k in keys}
    while len(out) < 200:
        added = False
        for key in keys:
            if len(out) >= 200:
                break
            pool = groups[key]
            if cursor[key] < len(pool):
                out.append(pool[cursor[key]])
                cursor[key] += 1
                added = True
        if not added:
            break
    return out[:200]


def _block_b(rng: np.random.Generator, seen: set[str]) -> list[ExperimentConfig]:
    out: list[ExperimentConfig] = []
    # Copia local: el conjunto global lo actualiza `add()` al incorporar el bloque.
    taken_hashes = set(seen)
    v1_features = {
        "logistic": "topo5",
        "decision_tree": "topo5",
        "random_forest": "topo5_lit_geo",
        "extra_trees": "topo5_geo",
        "hist_gradient_boosting": "topo5_lit",
    }
    for algorithm, feature_key in v1_features.items():
        params_list = unique_samples(algorithm, 50, rng)
        taken = 0
        for i, params in enumerate(params_list):
            if taken >= 40:
                break
            cfg = _cfg("B", TARGETS_WITH_CODE[i % len(TARGETS_WITH_CODE)], "v1", feature_key, algorithm,
                       params=params, seed=42, notes="Búsqueda aleatoria pre-registrada; ranking exploratorio.")
            if cfg.config_hash in taken_hashes:
                continue
            taken_hashes.add(cfg.config_hash)
            out.append(cfg)
            taken += 1
        if taken < 40:
            raise RuntimeError(f"Bloque B: solo {taken}/40 configuraciones únicas para {algorithm} (v1).")
    for algorithm, feature_key in (("random_forest", "topo5_ndvi_lit_geo"),
                                   ("hist_gradient_boosting", "topo5_ndvi")):
        params_list = unique_samples(algorithm, 40, rng)
        taken = 0
        for i, params in enumerate(params_list):
            if taken >= 25:
                break
            cfg = _cfg("B", TARGETS_WITH_CODE[i % len(TARGETS_WITH_CODE)], "v2", feature_key, algorithm,
                       params=params, seed=42, notes="Búsqueda aleatoria en v2 (ablación NDVI).")
            if cfg.config_hash in taken_hashes:
                continue
            taken_hashes.add(cfg.config_hash)
            out.append(cfg)
            taken += 1
        if taken < 25:
            raise RuntimeError(f"Bloque B: solo {taken}/25 configuraciones únicas para {algorithm} (v2).")
    return out


def _subsets_100(rng: np.random.Generator) -> list[tuple[str, ...]]:
    """100 subconjuntos de las 7 variables, cubriendo todos los tamaños 1–7."""
    quotas = {1: 7, 2: 19, 3: 22, 4: 24, 5: 20, 6: 7, 7: 1}
    out: list[tuple[str, ...]] = []
    for size, quota in quotas.items():
        combos = list(itertools.combinations(VARS7, size))
        rng.shuffle(combos)
        if quota > len(combos):
            raise RuntimeError(f"No hay {quota} subconjuntos de tamaño {size}.")
        out.extend(combos[:quota])
    if len(out) != 100:
        raise RuntimeError(f"Se esperaban 100 subconjuntos y hay {len(out)}.")
    return out


def _block_c(rng: np.random.Generator) -> list[ExperimentConfig]:
    out: list[ExperimentConfig] = []
    for subset in _subsets_100(rng):
        for target in ("TODOS", "1500"):
            out.append(_cfg("C", target, "v1", subset, "logistic", seed=43,
                            notes="Subconjunto determinista de 7 variables; comparación pareada contra topo5."))
    return out


C_GRID = (0.1, 0.3, 1.0, 3.0, 10.0)


def _block_d() -> list[ExperimentConfig]:
    bases = [
        ("logistic", "topo5", "TODOS", "ninguno"),
        ("random_forest", "topo5", "TODOS", "ninguno"),
        ("hist_gradient_boosting", "topo5", "TODOS", "ninguno"),
        ("logistic", "topo5_lit", "TODOS", "ninguno"),
        ("random_forest", "topo5_geo", "TODOS", "ninguno"),
        ("logistic", "topo5", "1500", "ninguno"),
        ("random_forest", "topo5", "1500", "ninguno"),
        ("hist_gradient_boosting", "topo5_lit_geo", "TODOS", "ninguno"),
        ("decision_tree", "topo5", "TODOS", "ninguno"),
        ("extra_trees", "topo5", "TODOS", "ninguno"),
    ]
    out: list[ExperimentConfig] = []
    for algorithm, feature_key, target, balance in bases:
        for variant in range(5):
            for blocks in (3, 4, 5):
                if algorithm == "logistic":
                    # La logística es determinista: cambiar la semilla no cambia el ajuste.
                    # Para medir estabilidad real se varía la regularización, no la semilla.
                    params = {**DEFAULTS["logistic"], "C": C_GRID[variant]}
                    seed = 142
                    note = "Estabilidad: 5 valores de C (logística determinista) × 3 bloques espaciales."
                else:
                    params = None
                    seed = 142 + variant
                    note = "Estabilidad: 5 semillas × 3 definiciones de bloque espacial."
                out.append(_cfg("D", target, "v1", feature_key, algorithm, params=params, seed=seed, blocks=blocks,
                                balance=balance, notes=note))
    return out


def _block_e() -> list[ExperimentConfig]:
    out: list[ExperimentConfig] = []
    for target in TARGETS_WITH_CODE:
        for strategy in ("ninguno", "class_weight", "sub_1_1", "over_1_1", "ratio_2_1"):
            for variant in range(5):
                if strategy in ("ninguno", "class_weight"):
                    # Sin remuestreo, la semilla no afecta a la logística. Se varía C.
                    params = {**DEFAULTS["logistic"], "C": C_GRID[variant]}
                    seed = 242
                    note = "Balance + estabilidad de C; el balance se aplica SOLO en entrenamiento."
                else:
                    params = None
                    seed = 242 + variant
                    note = "Balance con remuestreo: 5 semillas × estrategia, solo en entrenamiento."
                out.append(_cfg("E", target, "v1", "topo5", "logistic", params=params, seed=seed,
                                balance=strategy, notes=note))
    return out


def _block_f() -> list[ExperimentConfig]:
    out: list[ExperimentConfig] = []
    for scenario in ("etiquetas_mezcladas", "ruido_gaussiano_5", "faltantes_mcar_20",
                     "elevacion_mas_200", "eventos_50"):
        for algorithm in ("logistic", "decision_tree", "random_forest", "hist_gradient_boosting"):
            for variant in range(5):
                if scenario == "elevacion_mas_200" and algorithm == "logistic":
                    # Un desplazamiento constante lo absorbe el intercepto: la semilla no aporta nada.
                    params = {**DEFAULTS["logistic"], "C": C_GRID[variant]}
                    seed = 342
                else:
                    params = None
                    seed = 342 + variant
                out.append(_cfg("F", "TODOS", "v1", "topo5", algorithm, params=params, seed=seed,
                                scenario=scenario, is_synthetic=True,
                                notes="Estrés del pipeline; NO es evidencia real y se informa aparte."))
    return out


def build_plan(seed: int = 42) -> list[ExperimentConfig]:
    """Devuelve exactamente 1.000 configuraciones únicas, con IDs EXP-0001…EXP-1000."""
    rng = np.random.default_rng(seed)
    seen: set[str] = set()
    blocks: list[ExperimentConfig] = []

    def add(items: list[ExperimentConfig]) -> None:
        for cfg in items:
            if cfg.config_hash in seen:
                continue
            seen.add(cfg.config_hash)
            blocks.append(cfg)

    add(_block_a(rng))
    add(_block_b(rng, seen))
    add(_block_c(rng))
    add(_block_d())
    add(_block_e())
    add(_block_f())

    if len(blocks) != 1000:
        counts = Counter(c.block for c in blocks)
        raise RuntimeError(f"El plan generó {len(blocks)} configuraciones únicas, no 1000: {dict(counts)}.")

    plan: list[ExperimentConfig] = []
    for i, cfg in enumerate(blocks, start=1):
        plan.append(ExperimentConfig(
            id=f"EXP-{i:04d}", block=cfg.block, target=cfg.target, dataset_version=cfg.dataset_version,
            features=cfg.features, algorithm=cfg.algorithm, hyperparameters=cfg.hyperparameters,
            seed=cfg.seed, validation=cfg.validation, balance=cfg.balance, scenario=cfg.scenario,
            is_synthetic=cfg.is_synthetic, notes=cfg.notes))

    errors = [(c.id, validate_config(c)) for c in plan if validate_config(c)]
    if errors:
        raise RuntimeError(f"El plan contiene configuraciones inválidas: {errors[:5]}")
    return plan


def plan_summary(plan: list[ExperimentConfig]) -> dict:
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
        "block_titles": BLOCK_TITLES,
    }
