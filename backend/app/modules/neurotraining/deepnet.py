"""Redes neuronales con parámetros ajustables.

- «mlp»: perceptrón multicapa de scikit-learn (siempre disponible).
- «red_profunda»: red densa en PyTorch, OPCIONAL: solo se ofrece si `torch` está instalado.

Todo parámetro que llega de la API se valida aquí con rangos; nunca se pasa tal cual a la librería.
"""
from __future__ import annotations

import importlib.util
import math

import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin, RegressorMixin

HAS_TORCH = importlib.util.find_spec("torch") is not None
NN_ALGORITHMS = ("mlp", "red_profunda")


class ParamError(ValueError):
    pass


def _layers(v):
    if not isinstance(v, (list, tuple)) or not 1 <= len(v) <= 8:
        raise ParamError("«capas» debe ser una lista de 1 a 8 tamaños.")
    if any(isinstance(n, bool) or not isinstance(n, int) or not 2 <= n <= 1024 for n in v):
        raise ParamError("Cada capa debe tener entre 2 y 1024 neuronas.")
    return tuple(v)


def _opt(*choices):
    def check(v):
        if v not in choices:
            raise ParamError(f"Valor «{v}» no permitido; use uno de: {', '.join(choices)}.")
        return v
    return check


def _num(lo, hi, kind=float):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
            raise ParamError(f"Debe ser un número entre {lo} y {hi}.")
        return kind(v)
    return check


def _bool(v):
    if not isinstance(v, bool):
        raise ParamError("Debe ser verdadero o falso.")
    return v


SPECS = {
    "mlp": {
        "capas": _layers, "activacion": _opt("relu", "tanh", "logistic"), "solver": _opt("adam", "sgd", "lbfgs"),
        "alpha": _num(0.0, 1.0), "tasa_aprendizaje": _num(1e-5, 1.0), "max_iter": _num(10, 2000, int),
        "batch": _num(8, 2048, int), "early_stopping": _bool, "paciencia": _num(1, 100, int),
    },
    "red_profunda": {
        "capas": _layers, "activacion": _opt("relu", "tanh", "gelu", "silu", "leaky_relu"),
        "dropout": _num(0.0, 0.7), "batchnorm": _bool, "optimizador": _opt("adam", "adamw", "sgd", "rmsprop"),
        "tasa_aprendizaje": _num(1e-5, 1.0), "weight_decay": _num(0.0, 0.1), "epocas": _num(1, 500, int),
        "batch": _num(8, 2048, int), "paciencia": _num(1, 100, int),
    },
}


def validate_params(algorithm: str, params) -> dict:
    """Devuelve los parámetros limpios o lanza ParamError. Los algoritmos que no son redes no admiten parámetros."""
    if not params:
        return {}
    if algorithm not in SPECS:
        raise ParamError(f"«{algorithm}» no admite parámetros ajustables (solo: {', '.join(SPECS)}).")
    if not isinstance(params, dict):
        raise ParamError("Los parámetros deben ser un objeto {nombre: valor}.")
    unknown = sorted(set(params) - set(SPECS[algorithm]))
    if unknown:
        raise ParamError(f"Parámetros desconocidos para {algorithm}: {unknown}. Válidos: {sorted(SPECS[algorithm])}.")
    out = {}
    for k, v in params.items():
        try:
            out[k] = SPECS[algorithm][k](v)
        except ParamError as exc:
            raise ParamError(f"{algorithm}.{k}: {exc}") from exc
    return out


def make_mlp(task: str, seed: int, p: dict):
    from sklearn.neural_network import MLPClassifier, MLPRegressor
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    cls = MLPClassifier if task == "clasificacion" else MLPRegressor
    kw = dict(hidden_layer_sizes=p.get("capas", (32, 16)), activation=p.get("activacion", "relu"),
              solver=p.get("solver", "adam"), alpha=p.get("alpha", 1e-4),
              learning_rate_init=p.get("tasa_aprendizaje", 1e-3), max_iter=p.get("max_iter", 500),
              early_stopping=p.get("early_stopping", True), n_iter_no_change=p.get("paciencia", 10),
              random_state=seed)
    if kw["solver"] != "lbfgs":
        kw["batch_size"] = p.get("batch", 200)
    else:
        kw["early_stopping"] = False   # lbfgs no admite parada temprana
    return make_pipeline(StandardScaler(), cls(**kw))


class _TorchNet(BaseEstimator):
    """Red densa en PyTorch con la interfaz de scikit-learn (fit/predict) para reutilizar el motor de métricas."""

    def __init__(self, capas=(64, 32), activacion="relu", dropout=0.0, batchnorm=False, optimizador="adam",
                 tasa_aprendizaje=1e-3, weight_decay=1e-4, epocas=100, batch=64, paciencia=10, random_state=0,
                 n_threads=1):
        self.capas, self.activacion, self.dropout, self.batchnorm = capas, activacion, dropout, batchnorm
        self.optimizador, self.tasa_aprendizaje, self.weight_decay = optimizador, tasa_aprendizaje, weight_decay
        self.epocas, self.batch, self.paciencia = epocas, batch, paciencia
        self.random_state, self.n_threads = random_state, n_threads

    def _build(self, n_in: int, n_out: int):
        import torch.nn as nn
        act = {"relu": nn.ReLU, "tanh": nn.Tanh, "gelu": nn.GELU, "silu": nn.SiLU, "leaky_relu": nn.LeakyReLU}
        layers, prev = [], n_in
        for n in self.capas:
            layers.append(nn.Linear(prev, n))
            if self.batchnorm:
                layers.append(nn.BatchNorm1d(n))
            layers.append(act[self.activacion]())
            if self.dropout:
                layers.append(nn.Dropout(self.dropout))
            prev = n
        layers.append(nn.Linear(prev, n_out))
        return nn.Sequential(*layers)

    def _fit(self, X, t, n_out: int, loss_fn):
        import copy

        import torch
        torch.manual_seed(self.random_state)
        torch.set_num_threads(max(1, int(self.n_threads)))
        X = torch.as_tensor(np.asarray(X, dtype="float32"))
        rng = np.random.default_rng(self.random_state)
        order = rng.permutation(len(X))
        n_val = max(1, len(X) // 10)
        va, tr = order[:n_val], order[n_val:]       # 10 % para la parada temprana
        net = self._build(X.shape[1], n_out)
        opts = {"adam": torch.optim.Adam, "adamw": torch.optim.AdamW, "sgd": torch.optim.SGD,
                "rmsprop": torch.optim.RMSprop}
        kw = {"lr": self.tasa_aprendizaje, "weight_decay": self.weight_decay}
        if self.optimizador == "sgd":
            kw["momentum"] = 0.9
        opt = opts[self.optimizador](net.parameters(), **kw)
        best, best_state, wait = math.inf, None, 0
        self.historial_ = []
        for epoch in range(self.epocas):
            net.train()
            perm = rng.permutation(tr)
            for i in range(0, len(perm), self.batch):
                idx = perm[i:i + self.batch]
                if len(idx) < 2:        # BatchNorm necesita ≥ 2 filas
                    continue
                opt.zero_grad()
                loss_fn(net(X[idx]), t[idx]).backward()
                opt.step()
            net.eval()
            with torch.no_grad():
                vl = float(loss_fn(net(X[va]), t[va]))
            self.historial_.append(round(vl, 5))
            if vl < best - 1e-6:
                best, best_state, wait = vl, copy.deepcopy(net.state_dict()), 0
            else:
                wait += 1
                if wait >= self.paciencia:
                    break
        net.load_state_dict(best_state)
        net.eval()
        self.net_, self.epocas_usadas_ = net, len(self.historial_)
        return self

    def _raw(self, X):
        import torch
        with torch.no_grad():
            return self.net_(torch.as_tensor(np.asarray(X, dtype="float32"))).numpy()


class TorchNetClassifier(_TorchNet, ClassifierMixin):
    def fit(self, X, y):
        import torch
        import torch.nn as nn
        self.classes_ = np.unique(y)
        t = torch.as_tensor(np.searchsorted(self.classes_, y), dtype=torch.long)
        return self._fit(X, t, len(self.classes_), nn.CrossEntropyLoss())

    def predict_proba(self, X):
        z = self._raw(X)
        e = np.exp(z - z.max(axis=1, keepdims=True))
        return e / e.sum(axis=1, keepdims=True)

    def predict(self, X):
        return self.classes_[self.predict_proba(X).argmax(axis=1)]


class TorchNetRegressor(_TorchNet, RegressorMixin):
    def fit(self, X, y):
        import torch
        import torch.nn as nn
        y = np.asarray(y, dtype="float64")
        self.y_mean_, self.y_std_ = float(y.mean()), float(y.std()) or 1.0
        t = torch.as_tensor(((y - self.y_mean_) / self.y_std_).astype("float32")).reshape(-1, 1)
        return self._fit(X, t, 1, nn.MSELoss())

    def predict(self, X):
        return self._raw(X).ravel() * self.y_std_ + self.y_mean_


def make_deep(task: str, seed: int, p: dict):
    if not HAS_TORCH:
        raise ParamError("PyTorch no está instalado en este equipo: instálelo (pip install torch) para usar «red_profunda».")
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    from app.core import hardware
    kw = {"capas": p.get("capas", (64, 32)), "activacion": p.get("activacion", "relu"),
          "dropout": p.get("dropout", 0.0), "batchnorm": p.get("batchnorm", False),
          "optimizador": p.get("optimizador", "adam"), "tasa_aprendizaje": p.get("tasa_aprendizaje", 1e-3),
          "weight_decay": p.get("weight_decay", 1e-4), "epocas": p.get("epocas", 100), "batch": p.get("batch", 64),
          "paciencia": p.get("paciencia", 10), "random_state": seed,
          "n_threads": hardware.detect_profile().n_jobs}
    cls = TorchNetClassifier if task == "clasificacion" else TorchNetRegressor
    return make_pipeline(StandardScaler(), cls(**kw))


def make(algorithm: str, task: str, seed: int, params: dict):
    return make_mlp(task, seed, params) if algorithm == "mlp" else make_deep(task, seed, params)
