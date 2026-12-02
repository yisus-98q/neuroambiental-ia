"""Redes neuronales con parámetros ajustables (MLP de scikit-learn y red profunda opcional en PyTorch)."""
from __future__ import annotations

import numpy as np
import pytest

from app.modules.neurotraining import campaigns, deepnet, trainer


@pytest.fixture(autouse=True)
def _potente(monkeypatch):
    monkeypatch.setenv("NEURO_PROFILE", "potente")   # el equipo ligero no entrena redes


def _dataset(task: str, n: int = 1000) -> trainer.Dataset:
    rng = np.random.default_rng(0)
    X = rng.normal(size=(n, 3))
    if task == "clasificacion":
        y = np.where(X[:, 0] + 0.5 * X[:, 1] > 0, "alto", "bajo")
        return trainer.Dataset(X, y, ["a", "b", "c"], "t", 0, ["alto", "bajo"])
    return trainer.Dataset(X, 2 * X[:, 0] - X[:, 1], ["a", "b", "c"], "t", 0, None)


def test_params_are_validated_with_ranges():
    assert deepnet.validate_params("mlp", {"capas": [8, 4], "activacion": "tanh"}) == {
        "capas": (8, 4), "activacion": "tanh"}
    for algo, bad in [("mlp", {"capas": [4096]}), ("mlp", {"activacion": "gelu"}), ("mlp", {"nada": 1}),
                      ("red_profunda", {"dropout": 0.95}), ("red_profunda", {"tasa_aprendizaje": float("nan")}),
                      ("red_profunda", {"batchnorm": "si"}), ("random_forest", {"max_depth": 3}),
                      ("mlp", {"max_iter": True})]:
        with pytest.raises(deepnet.ParamError):
            deepnet.validate_params(algo, bad)
    assert deepnet.validate_params("random_forest", {}) == {}


def test_mlp_uses_requested_parameters():
    ds = _dataset("clasificacion")
    _, m = trainer.train(ds, task="clasificacion", algorithm="mlp",
                         params={"capas": [8, 4], "activacion": "tanh", "max_iter": 50, "alpha": 0.01})
    hp = m["hiperparametros"]
    assert hp["mlpclassifier__hidden_layer_sizes"] == [8, 4] and hp["mlpclassifier__activation"] == "tanh"
    assert m["parametros_red"]["alpha"] == 0.01


def test_bad_params_are_a_training_error_not_a_crash():
    with pytest.raises(trainer.TrainingError):
        trainer.train(_dataset("clasificacion"), task="clasificacion", algorithm="mlp", params={"capas": [1]})


def test_campaign_validates_and_carries_params():
    plan = campaigns.expand("clasificacion", ["a", "b"], {"algorithms": ["random_forest", "mlp"], "n_seeds": 2,
                                                          "params": {"mlp": {"capas": [8, 4]}}})
    assert {tuple(p["params"]["capas"]) for p in plan if p["algorithm"] == "mlp"} == {(8, 4)}
    assert all("params" not in p for p in plan if p["algorithm"] == "random_forest")
    with pytest.raises(campaigns.CampaignError):
        campaigns.expand("clasificacion", ["a"], {"algorithms": ["mlp"], "params": {"mlp": {"capas": [99999]}}})


@pytest.mark.skipif(not deepnet.HAS_TORCH, reason="PyTorch no está instalado")
@pytest.mark.parametrize("task", ["clasificacion", "regresion"])
def test_deep_net_trains_and_is_reproducible(task):
    ds = _dataset(task)
    params = {"capas": [16, 8], "activacion": "silu", "dropout": 0.1, "batchnorm": True, "optimizador": "adamw",
              "epocas": 15, "batch": 64, "paciencia": 5}
    _, m1 = trainer.train(ds, task=task, algorithm="red_profunda", params=params, seed=7)
    _, m2 = trainer.train(ds, task=task, algorithm="red_profunda", params=params, seed=7)
    key = "accuracy" if task == "clasificacion" else "r2"
    assert m1[key] == m2[key] and m1[key] > 0.8       # misma semilla → mismo resultado; aprende la señal
    assert m1["parametros_red"]["optimizador"] == "adamw"


@pytest.mark.skipif(deepnet.HAS_TORCH, reason="solo sin PyTorch")
def test_deep_net_is_not_offered_without_torch():
    assert "red_profunda" not in trainer.ALGORITHMS["clasificacion"]


def test_algorithms_endpoint_reports_what_is_really_available(client, analyst_h):
    client.post("/api/lab/settings", headers=analyst_h, json={"research_mode": True})
    d = client.get("/api/lab/algorithms", headers=analyst_h).json()
    assert "mlp" in d["algoritmos"]["clasificacion"] and d["pytorch"] is deepnet.HAS_TORCH
    assert ("red_profunda" in d["algoritmos"]["regresion"]) is deepnet.HAS_TORCH
