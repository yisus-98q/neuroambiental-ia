"""Modelos y preprocesamiento del laboratorio.

Todo el ajuste (imputación, escalado, one-hot y balance) ocurre DENTRO del pliegue
de entrenamiento. El pliegue de prueba solo se transforma con lo aprendido.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import (
    ExtraTreesClassifier,
    GradientBoostingClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.class_weight import compute_sample_weight

from .experiment_config import CATEGORICAL_FEATURES

TREE_ALGORITHMS = ("decision_tree", "random_forest", "extra_trees", "hist_gradient_boosting",
                   "gradient_boosting")


def _numeric(features: tuple[str, ...]) -> list[str]:
    return [f for f in features if f not in CATEGORICAL_FEATURES]


def _categorical(features: tuple[str, ...]) -> list[str]:
    return [f for f in features if f in CATEGORICAL_FEATURES]


def make_preprocessor(features: tuple[str, ...], scale: bool) -> ColumnTransformer:
    transformers = []
    numeric = _numeric(features)
    categorical = _categorical(features)
    if numeric:
        steps = [("imputer", SimpleImputer(strategy="median"))]
        if scale:
            steps.append(("scaler", StandardScaler()))
        transformers.append(("num", Pipeline(steps), numeric))
    if categorical:
        transformers.append(("cat", Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]), categorical))
    if not transformers:
        raise ValueError("El experimento no tiene variables utilizables.")
    return ColumnTransformer(transformers, remainder="drop", verbose_feature_names_out=False)


def make_estimator(algorithm: str, params: dict, seed: int):
    p = dict(params)
    if algorithm == "dummy_majority":
        return DummyClassifier(strategy="most_frequent")
    if algorithm == "dummy_stratified":
        return DummyClassifier(strategy="stratified", random_state=seed)
    if algorithm == "logistic":
        p.setdefault("solver", "lbfgs")
        return LogisticRegression(max_iter=2000, random_state=seed, **p)
    if algorithm == "decision_tree":
        return DecisionTreeClassifier(random_state=seed, **p)
    if algorithm == "random_forest":
        return RandomForestClassifier(n_jobs=1, random_state=seed, **p)
    if algorithm == "extra_trees":
        return ExtraTreesClassifier(n_jobs=1, random_state=seed, **p)
    if algorithm == "hist_gradient_boosting":
        return HistGradientBoostingClassifier(random_state=seed, **p)
    if algorithm == "gradient_boosting":
        return GradientBoostingClassifier(random_state=seed, **p)
    if algorithm == "mlp":
        hidden = p.get("hidden_layer_sizes", (64,))
        if isinstance(hidden, list):
            hidden = tuple(hidden)
        p["hidden_layer_sizes"] = hidden
        p.setdefault("activation", "relu")
        p.setdefault("solver", "adam")
        p.setdefault("alpha", 0.001)
        p.setdefault("learning_rate_init", 0.001)
        p.setdefault("max_iter", 500)
        p.setdefault("early_stopping", True)
        p.setdefault("n_iter_no_change", 20)
        p.setdefault("validation_fraction", 0.1)
        return MLPClassifier(random_state=seed, **p)
    raise ValueError(f"Algoritmo desconocido: {algorithm}")


def _resample(y: np.ndarray, strategy: str, rng: np.random.Generator) -> np.ndarray:
    pos = np.flatnonzero(y == 1)
    neg = np.flatnonzero(y == 0)
    if len(pos) == 0 or len(neg) == 0:
        return np.arange(len(y))
    if strategy == "sub_1_1":
        n = min(len(pos), len(neg))
        idx = np.r_[rng.choice(pos, n, replace=False), rng.choice(neg, n, replace=False)]
    elif strategy == "over_1_1":
        n = max(len(pos), len(neg))
        idx = np.r_[rng.choice(pos, n, replace=True), rng.choice(neg, n, replace=True)]
    elif strategy == "ratio_2_1":
        n_neg = min(len(neg), 2 * len(pos))
        idx = np.r_[pos, rng.choice(neg, n_neg, replace=False)]
    else:
        return np.arange(len(y))
    return np.sort(idx)


@dataclass
class FittedModel:
    preprocessor: ColumnTransformer
    estimator: object
    features: tuple[str, ...]
    algorithm: str

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        proba = self.estimator.predict_proba(self.preprocessor.transform(X))
        classes = list(getattr(self.estimator, "classes_", [0, 1]))
        if proba.shape[1] == 1:
            return np.full(len(X), float(classes[0]))
        return proba[:, classes.index(1)]

    def feature_names(self) -> list[str]:
        try:
            return [str(n) for n in self.preprocessor.get_feature_names_out()]
        except Exception:  # noqa: BLE001 - nombres descriptivos, nunca críticos
            return []

    def importances(self) -> dict[str, float]:
        names = self.feature_names()
        values = None
        if hasattr(self.estimator, "coef_"):
            coef = np.asarray(self.estimator.coef_)
            values = coef[0] if coef.ndim > 1 else coef
        elif hasattr(self.estimator, "feature_importances_"):
            values = np.asarray(self.estimator.feature_importances_)
        if values is None or not names or len(names) != len(values):
            return {}
        order = np.argsort(-np.abs(values))[:20]
        return {names[i]: round(float(values[i]), 6) for i in order}


def fit_model(X_train: pd.DataFrame, y_train: np.ndarray, algorithm: str, params: dict, seed: int,
              balance: str = "ninguno") -> FittedModel:
    """Ajusta preprocesador + estimador solo con el pliegue de entrenamiento."""
    params = dict(params)
    sample_weight = None
    if balance == "class_weight":
        if algorithm in ("hist_gradient_boosting", "gradient_boosting", "dummy_majority",
                         "dummy_stratified", "mlp"):
            sample_weight = compute_sample_weight("balanced", y_train)
        else:
            params["class_weight"] = "balanced"
    elif balance in ("sub_1_1", "over_1_1", "ratio_2_1"):
        rng = np.random.default_rng(seed + 1)
        idx = _resample(y_train, balance, rng)
        X_train = X_train.iloc[idx]
        y_train = y_train[idx]

    scale = algorithm in ("logistic", "mlp")
    pre = make_preprocessor(tuple(X_train.columns), scale=scale)
    Xt = pre.fit_transform(X_train)
    est = make_estimator(algorithm, params, seed)
    if sample_weight is not None:
        est.fit(Xt, y_train, sample_weight=sample_weight)
    else:
        est.fit(Xt, y_train)
    return FittedModel(pre, est, tuple(X_train.columns), algorithm)
