"""Búsqueda aleatoria reproducible de hiperparámetros (bloque B).

No es una búsqueda exhaustiva: un presupuesto fijo por algoritmo, con semilla
pre-registrada. El ranking de B se selecciona sobre los mismos pliegues que lo
evalúan, así que es exploratorio; la confirmación exigiría validación anidada.
"""
from __future__ import annotations

import numpy as np

DEFAULTS: dict[str, dict] = {
    "dummy_majority": {},
    "dummy_stratified": {},
    "logistic": {"C": 1.0, "class_weight": None, "solver": "lbfgs"},
    "decision_tree": {"max_depth": 6, "min_samples_leaf": 5, "criterion": "gini"},
    "random_forest": {"n_estimators": 100, "max_depth": 8, "min_samples_leaf": 1, "max_features": "sqrt"},
    "extra_trees": {"n_estimators": 100, "max_depth": 8, "min_samples_leaf": 1, "max_features": "sqrt"},
    "hist_gradient_boosting": {"max_iter": 150, "learning_rate": 0.1, "max_leaf_nodes": 31,
                               "l2_regularization": 0.0},
    "gradient_boosting": {"n_estimators": 100, "learning_rate": 0.1, "max_depth": 3, "min_samples_leaf": 5},
    "mlp": {"hidden_layer_sizes": (64,), "activation": "relu", "solver": "adam", "alpha": 0.001,
            "learning_rate_init": 0.001, "max_iter": 500, "early_stopping": True, "n_iter_no_change": 20},
}

SPACES: dict[str, dict[str, list]] = {
    "logistic": {"C": [0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0],
                 "class_weight": [None, "balanced"], "solver": ["lbfgs", "liblinear"]},
    "decision_tree": {"max_depth": [3, 5, 8, None], "min_samples_leaf": [1, 5, 10],
                      "criterion": ["gini", "entropy"], "class_weight": [None, "balanced"]},
    "random_forest": {"n_estimators": [100, 300], "max_depth": [4, 8, None], "min_samples_leaf": [1, 5, 10],
                      "max_features": ["sqrt", 0.5, None], "class_weight": [None, "balanced"]},
    "extra_trees": {"n_estimators": [100, 300], "max_depth": [4, 8, None], "min_samples_leaf": [1, 5, 10],
                    "max_features": ["sqrt", 0.5, None], "class_weight": [None, "balanced"]},
    "hist_gradient_boosting": {"max_iter": [100, 200, 300], "learning_rate": [0.03, 0.05, 0.1, 0.2],
                               "max_leaf_nodes": [15, 31, 63], "l2_regularization": [0.0, 1.0, 10.0],
                               "min_samples_leaf": [10, 20]},
    "gradient_boosting": {"n_estimators": [100, 200], "learning_rate": [0.05, 0.1], "max_depth": [2, 3],
                          "min_samples_leaf": [1, 5]},
    # Entrada -> capa oculta -> salida. El espacio prioriza arquitectura y
    # regularización; max_iter/early stopping quedan fijos en DEFAULTS.
    "mlp": {"hidden_layer_sizes": [(32,), (64,), (64, 32), (128,)],
            "activation": ["relu", "tanh", "logistic"],
            "alpha": [0.0001, 0.001, 0.01, 0.1],
            "learning_rate_init": [0.0003, 0.001, 0.003],
            "solver": ["adam", "sgd"]},
}


def unique_samples(algorithm: str, n: int, rng: np.random.Generator) -> list[dict]:
    """`n` combinaciones únicas (como máximo el tamaño del espacio)."""
    space = SPACES.get(algorithm)
    if space is None:
        return [dict(DEFAULTS.get(algorithm, {}))] if n > 0 else []
    keys = list(space)
    total = 1
    for values in space.values():
        total *= len(values)
    target = min(n, total)
    seen: set[tuple] = set()
    out: list[dict] = []
    attempts = 0
    while len(out) < target and attempts < target * 50 + 100:
        attempts += 1
        params = {k: space[k][int(rng.integers(0, len(space[k])))] for k in keys}
        key = tuple(params[k] for k in keys)
        if key in seen:
            continue
        seen.add(key)
        out.append(params)
    return out
