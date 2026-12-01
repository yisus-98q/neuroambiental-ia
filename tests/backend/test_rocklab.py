"""Pruebas del NEURO ROCK LAB.

No lanzan la campaña real: usan bases, carpetas y datos temporales. Las pruebas
que dependen de los CSV canónicos se omiten si `build-data` no se ha ejecutado.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.modules.rocklab.experiments.experiment_checkpoint import (
    CampaignLock,
    CancelledByUser,
    LockBusy,
    cancel_requested,
    check_cancel,
    clear_cancel,
    request_cancel,
)
from app.modules.rocklab.experiments.experiment_config import (
    ExperimentConfig,
    ValidationSpec,
    validate_config,
)
from app.modules.rocklab.experiments.experiment_data import (
    DatasetError,
    dataset_summary,
    select_target,
    spatial_groups,
)
from app.modules.rocklab.experiments.experiment_metrics import _classification, evaluate, summarize
from app.modules.rocklab.experiments.experiment_registry import ExperimentRegistry
from app.modules.rocklab.experiments.experiment_scheduler import BLOCK_TITLES, build_plan, plan_summary
from app.modules.rocklab.experiments.experiment_scheduler_large import build_plan_large, plan_summary_large
from app.modules.rocklab.experiments.experiment_validator import validate_against_dataset
from app.modules.rocklab.paths import dataset_path


def _cfg(**kwargs) -> ExperimentConfig:
    base = dict(id="EXP-0001", block="A", target="TODOS", dataset_version="v1",
                features=("pendiente_deg",), algorithm="logistic", hyperparameters={"C": 1.0},
                seed=42, validation=ValidationSpec(), balance="ninguno", scenario="real",
                is_synthetic=False, notes="")
    base.update(kwargs)
    return ExperimentConfig(**base)


# --------------------------------------------------------------------- plan
def test_plan_is_1000_unique_and_respects_blocks():
    plan = build_plan(42)
    summary = plan_summary(plan)
    assert len(plan) == 1000
    assert summary["unique_hashes"] == 1000
    assert summary["blocks"] == {"A": 200, "B": 250, "C": 200, "D": 150, "E": 100, "F": 100}
    assert summary["synthetic"] == 100 and summary["real"] == 900
    assert [c.id for c in plan] == [f"EXP-{i:04d}" for i in range(1, 1001)]
    assert all(not validate_config(c) for c in plan)
    assert {c.block for c in plan if c.is_synthetic} == {"F"}
    assert all(not c.is_synthetic for c in plan if c.block != "F")
    assert all(c.scenario == "real" for c in plan if c.block != "F")
    assert all(c.scenario != "real" for c in plan if c.block == "F")
    assert set(summary["block_titles"]) == set(BLOCK_TITLES)
    # Nunca se usan coordenadas como variable ni NDVI en v1.
    assert all(not ({"latitud", "longitud", "x", "y"} & set(c.features)) for c in plan)
    assert all("ndvi_anillo" not in c.features for c in plan if c.dataset_version == "v1")


def test_large_plan_is_10000_unique_and_respects_blocks():
    plan = build_plan_large(10000, 42)
    summary = plan_summary_large(plan)
    assert len(plan) == 10000
    assert summary["unique_hashes"] == 10000
    assert summary["blocks"] == {"A": 2000, "B": 2500, "C": 2000, "D": 1500, "E": 1000, "F": 1000}
    assert summary["synthetic"] == 1000 and summary["real"] == 9000
    assert [c.id for c in plan] == [f"EXP-{i:05d}" for i in range(1, 10001)]
    assert all(not validate_config(c) for c in plan)
    assert {c.block for c in plan if c.is_synthetic} == {"F"}
    assert all(not c.is_synthetic for c in plan if c.block != "F")
    assert all("ndvi_anillo" not in c.features for c in plan if c.dataset_version == "v1")
    # La red neuronal no es un adorno: aparece en bases, búsqueda, estabilidad y estrés.
    assert summary["algorithms"]["mlp"] >= 500
    assert {c.block for c in plan if c.algorithm == "mlp"} == {"A", "B", "D", "F"}


def test_mlp_estimator_and_fit():
    from app.modules.rocklab.experiments.experiment_models import fit_model, make_estimator

    est = make_estimator("mlp", {"hidden_layer_sizes": [32], "max_iter": 20,
                                 "early_stopping": False}, 42)
    assert est.hidden_layer_sizes == (32,)
    X, y, _ = _toy_problem(rows=120, seed=5)
    model = fit_model(X, y, "mlp", {"hidden_layer_sizes": (32,), "max_iter": 50,
                                    "early_stopping": False}, 42)
    p = model.predict_proba(X)
    assert p.shape == (120,)
    assert np.all((p >= 0) & (p <= 1))
    # class_weight en MLP se aplica como sample_weight, sin tocar el pliegue de prueba.
    balanced = fit_model(X, y, "mlp", {"hidden_layer_sizes": (16,), "max_iter": 30,
                                       "early_stopping": False}, 42, balance="class_weight")
    assert balanced.predict_proba(X).shape == (120,)


def test_stability_blocks_vary_something_real():
    """Una semilla que no cambia el ajuste no es diversidad: D/E/F varían C cuando
    el algoritmo es determinista y semilla cuando el algoritmo/remuestreo la usa."""
    plan = build_plan(42)
    for block in ("D", "E", "F"):
        groups: dict[tuple, list] = defaultdict(list)
        for c in plan:
            if c.block == block:
                groups[(c.algorithm, c.features, c.target, c.balance, c.validation.blocks, c.scenario)].append(c)
        for key, items in groups.items():
            signatures = {(c.seed, tuple(sorted(c.hyperparameters.items()))) for c in items}
            assert len(signatures) == len(items), (block, key)
    # En concreto: la logística determinista de E varía C, no solo la semilla.
    e_logistic = [c for c in plan if c.block == "E" and c.target == "TODOS" and c.balance == "ninguno"]
    assert len({c.hyperparameters["C"] for c in e_logistic}) == 5
    assert len({c.seed for c in e_logistic}) == 1


def test_plan_is_deterministic():
    assert [c.config_hash for c in build_plan(42)] == [c.config_hash for c in build_plan(42)]
    assert [c.config_hash for c in build_plan(7)] != [c.config_hash for c in build_plan(42)]


def test_config_hash_ignores_id_block_and_notes():
    a = _cfg(id="EXP-0001", block="A", notes="primera")
    b = _cfg(id="EXP-0999", block="B", notes="otra nota")
    assert a.config_hash == b.config_hash
    c = _cfg(features=("pendiente_deg", "elevacion_m"))
    assert c.config_hash != a.config_hash


def test_config_rejects_leakage_and_bad_targets():
    assert validate_config(_cfg(features=("latitud",)))  # coordenada como variable
    assert validate_config(_cfg(features=("ndvi_anillo",)))  # NDVI no existe en v1
    assert validate_config(_cfg(target="9999"))
    assert validate_config(_cfg(algorithm="red_neuronal_inventada"))
    assert validate_config(_cfg(scenario="etiquetas_mezcladas"))  # sintético mal marcado
    assert validate_config(_cfg(scenario="real", is_synthetic=True))


# ------------------------------------------------------------------- datos
def _toy_frame(rows: int = 60) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    lat = -9.5 + rng.normal(0, 0.02, rows)
    lon = -77.5 + rng.normal(0, 0.02, rows)
    evento = np.r_[np.ones(rows // 3, dtype=int), np.zeros(rows - rows // 3, dtype=int)]
    proceso = np.where(evento == 1, np.where(np.arange(rows) % 2 == 0, "1300", "1500"), "")
    return pd.DataFrame({
        "row_id": [f"T-{i:04d}" for i in range(rows)],
        "latitud": lat, "longitud": lon,
        "pendiente_deg": rng.normal(20, 5, rows), "elevacion_m": rng.normal(3000, 200, rows),
        "curvatura": rng.normal(0, 0.1, rows), "tpi_m": rng.normal(0, 2, rows),
        "dist_cauce_m": rng.uniform(0, 500, rows),
        "evento": evento, "proceso": proceso,
        "litologia": np.where(np.arange(rows) % 5 == 0, "Sin dato", "Granodiorita"),
        "geomorfologia": np.where(np.arange(rows) % 7 == 0, "Sin dato", "Vertiente"),
    })


def test_dataset_summary_and_target_selection():
    df = _toy_frame()
    summary = dataset_summary(df, "v1")
    assert summary["rows"] == 60 and summary["events"] == 20 and summary["absences"] == 40
    assert summary["feature_coverage"]["litologia"] == pytest.approx(0.8)
    assert summary["targets"]["1300"] == 10 and summary["targets"]["1500"] == 10
    subset, y = select_target(df, "1300")
    # Los eventos de otros procesos se excluyen: no son ausencias de 1300.
    assert len(subset) == 50 and int(y.sum()) == 10
    assert set(subset.loc[subset["evento"] == 1, "proceso"]) == {"1300"}
    with pytest.raises(DatasetError):
        select_target(df, "1100")


def test_spatial_groups_are_a_grid():
    lat = np.repeat(np.linspace(-9.8, -9.2, 8), 8)
    lon = np.tile(np.linspace(-77.8, -77.2, 8), 8)
    groups = spatial_groups(np.c_[lat, lon], 4)
    assert len(groups) == 64
    assert len(np.unique(groups)) == 16
    assert groups.min() == 0 and groups.max() == 15


def test_validator_flags_low_events_and_missing_features():
    summary = {"v1": {"targets": {"TODOS": 5}, "feature_coverage": {"pendiente_deg": 0.5}}}
    issues = validate_against_dataset(_cfg(), summary)
    assert any("5 eventos" in i for i in issues)
    summary = {"v1": {"targets": {"TODOS": 181}, "feature_coverage": {"pendiente_deg": 0.5}}}
    assert any("Cobertura insuficiente" in i for i in validate_against_dataset(_cfg(), summary))
    assert validate_against_dataset(_cfg(features=("latitud",)), summary)


# ---------------------------------------------------------------- métricas
def _toy_problem(rows: int = 200, seed: int = 3):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=rows)
    y = (x + rng.normal(0, 0.6, size=rows) > 0).astype(int)
    lat = -9.5 + rng.normal(0, 0.05, rows)
    lon = -77.5 + rng.normal(0, 0.05, rows)
    X = pd.DataFrame({"pendiente_deg": x, "elevacion_m": rng.normal(3000, 200, rows)})
    return X, y, np.c_[lat, lon]


def test_spatial_validation_predicts_only_unseen_points():
    X, y, coords = _toy_problem()
    cfg = _cfg(features=("pendiente_deg", "elevacion_m"),
               validation=ValidationSpec(blocks=4, folds=5, buffer_m=0.0, random_reference=False))
    result = evaluate(cfg, X, y, coords)
    spatial = result["espacial"]
    assert spatial["n_evaluado"] >= 150
    assert spatial["folds_ok"] >= 3
    assert 0.6 <= spatial["auc"] <= 1.0
    assert spatial["auc_ic95_bloques"][0] <= spatial["auc"] <= spatial["auc_ic95_bloques"][1]
    assert spatial["pr_auc"] >= spatial["pr_auc_azar"]
    # El pliegue de prueba nunca aparece en el entrenamiento.
    for fold in result["pliegues_espaciales"]:
        assert fold["n_train"] + fold["n_test"] == len(y) + fold["removed_by_buffer"]


def test_classification_uses_na_instead_of_zero():
    y = np.array([0, 0, 0, 1, 1, 1])
    all_negative = _classification(y, np.zeros(6), np.zeros(6, dtype=int))
    assert all_negative["precision"] is None and all_negative["f1"] is None
    assert all_negative["recall_sensibilidad"] == 0.0 and all_negative["especificidad"] == 1.0
    all_positive = _classification(y, np.ones(6), np.ones(6, dtype=int))
    assert all_positive["recall_sensibilidad"] == 1.0 and all_positive["especificidad"] == 0.0
    assert all_positive["precision"] == pytest.approx(0.5)


def test_summarize_marks_unavailable_metrics_as_none():
    y = np.array([0, 0, 1, 1])
    result = {"oof": np.array([np.nan, np.nan, np.nan, np.nan]), "pred": np.zeros(4, dtype=int),
              "folds": [{"status": "omitido", "auc": None}], "removed_by_buffer": 0, "groups": None}
    summary = summarize(y, result, seed=42)
    assert summary["auc"] is None and summary["pr_auc"] is None and summary["brier"] is None
    assert summary["motivo_na"]


# ---------------------------------------------------------------- registro
def test_registry_lifecycle_and_resume(tmp_path):
    db = tmp_path / "rocklab.db"
    registry = ExperimentRegistry(db)
    try:
        plan = build_plan(42)[:3]
        registry.create_campaign("test", "Prueba", "hash", "plan.json")
        assert registry.add_experiments("test", plan) == 3
        assert registry.add_experiments("test", plan) == 0  # deduplicación por hash
        assert registry.counts("test") == {"planificado": 3}
        assert registry.claim(plan[0].id) is True
        assert registry.claim(plan[0].id) is False  # ya está en proceso
        registry.finish(plan[0].id, "completado", metrics={"espacial": {"auc": 0.7}},
                        resources={"duracion_s": 1.0}, folds=[
                            {"fold": 1, "n_train": 10, "n_test": 5, "n_events_train": 3,
                             "n_events_test": 2, "test_hash": "abc", "status": "ok", "auc": 0.7}])
        got = registry.get_experiment(plan[0].id)
        assert got["status"] == "completado" and got["metrics"]["espacial"]["auc"] == 0.7
        assert registry.folds(plan[0].id)[0]["test_hash"] == "abc"
        # Un proceso muerto deja `en_proceso`: se recupera como interrumpido.
        registry.claim(plan[1].id)
        assert registry.recover_stale("test") == 1
        assert registry.get_experiment(plan[1].id)["status"] == "interrumpido"
        # Un fallo se puede reintentar.
        registry.finish(plan[2].id, "fallido", error="boom")
        assert registry.retry_failed("test") == 1
        assert registry.get_experiment(plan[2].id)["status"] == "planificado"
        # No se reconstruye una campaña con resultados.
        with pytest.raises(ValueError):
            registry.create_campaign("test", "Prueba", "hash", "plan.json", replace=True)
        assert registry.events("test")
    finally:
        registry.close()


def test_campaign_lock_and_cancel(tmp_path, monkeypatch):
    lock = tmp_path / "campaign.lock"
    with CampaignLock(lock):
        with pytest.raises(LockBusy):
            with CampaignLock(lock):
                pass
    with CampaignLock(lock):
        pass  # se liberó correctamente

    monkeypatch.setenv("NEURO_ROCKLAB_DIR", str(tmp_path / "lab"))
    assert cancel_requested() is False
    request_cancel("prueba")
    assert cancel_requested() is True
    with pytest.raises(CancelledByUser):
        check_cancel()
    clear_cancel()
    assert cancel_requested() is False


# ---------------------------------------------------------------- informes
def _fake_metrics(auc: float, fold_hashes: tuple[str, ...]) -> dict:
    return {
        "espacial": {
            "auc": auc, "auc_ic95_bloques": [auc - 0.05, auc + 0.05], "pr_auc": 0.4,
            "pr_auc_azar": 0.25, "brier": 0.2, "n_evaluado": 700, "n_eventos": 180,
            "n_ausencias": 520,
            "confusion_0_5": {"precision": 0.5, "recall_sensibilidad": 0.6, "especificidad": 0.7,
                              "f1": 0.55, "balanced_accuracy": 0.65, "vp": 100, "fp": 100,
                              "fn": 80, "vn": 420},
        },
        "pliegues_espaciales": [
            {"fold": i + 1, "status": "ok", "auc": auc, "test_hash": h,
             "n_train": 500, "n_test": 140, "n_events_train": 120, "n_events_test": 40,
             "removed_by_buffer": 2}
            for i, h in enumerate(fold_hashes)
        ],
    }


def test_comparison_and_report(tmp_path, monkeypatch):
    lab = tmp_path / "lab"
    monkeypatch.setenv("NEURO_ROCKLAB_DIR", str(lab))
    monkeypatch.setenv("NEURO_ROCKLAB_DB", str(lab / "rocklab.db"))
    from app.modules.rocklab.experiments.experiment_comparison import compare_campaign, paired_differences
    from app.modules.rocklab.experiments.experiment_report import generate_report

    registry = ExperimentRegistry(lab / "rocklab.db")
    plan = build_plan(42)
    try:
        registry.create_campaign("cmp", "Comparación", "hash")
        chosen = plan[:2]
        registry.add_experiments("cmp", chosen)
        for i, cfg in enumerate(chosen):
            registry.claim(cfg.id)
            registry.finish(cfg.id, "completado", metrics=_fake_metrics(0.70 + i * 0.02, ("a", "b", "c")),
                            resources={"duracion_s": 1.0, "pico_proceso_mb": 170})
        # Un sintético y un experimento no comparable.
        synthetic = next(c for c in plan if c.is_synthetic)
        registry.add_experiments("cmp", [synthetic])
        registry.claim(synthetic.id)
        registry.finish(synthetic.id, "completado", metrics=_fake_metrics(0.49, ("a", "b", "c")),
                        resources={"duracion_s": 0.5})
        other = next(c for c in plan if c.block == "A" and c.target == "1500" and not c.is_synthetic)
        registry.add_experiments("cmp", [other])
        registry.claim(other.id)
        registry.finish(other.id, "completado", metrics=_fake_metrics(0.65, ("a", "b", "c")),
                        resources={"duracion_s": 0.8})
    finally:
        registry.close()

    comparison = compare_campaign("cmp")
    assert comparison["real"] == 3 and comparison["synthetic"] == 1
    assert len(comparison["groups"]) >= 2
    group = next(g for g in comparison["groups"] if g["n"] == 2)
    assert group["auc"]["media"] == pytest.approx(0.71)
    assert comparison["synthetic_groups"][0]["scenario"] == synthetic.scenario
    paired = paired_differences({"metrics": _fake_metrics(0.7, ("a", "b", "c"))},
                                {"metrics": _fake_metrics(0.6, ("a", "b", "c"))})
    assert paired["pliegues_comunes"] == 3 and paired["diferencia_media"] == pytest.approx(0.1)

    out = generate_report("cmp")
    md = Path(out["markdown"]).read_text(encoding="utf-8")
    assert "análisis de multiverso" in md
    assert "NO es un modelo validado" in md or "no es un modelo validado" in md
    assert "Experimentos sintéticos" in md
    assert Path(out["csv"]).is_file() and Path(out["json"]).is_file()
    payload = json.loads(Path(out["json"]).read_text(encoding="utf-8"))
    assert payload["counts"]["completado"] == 4


# --------------------------------------------------------- datos canónicos
@pytest.mark.skipif(not dataset_path("v1").is_file() or not dataset_path("v2").is_file(),
                    reason="Ejecute `build-data` para generar los CSV canónicos.")
def test_canonical_datasets_are_verified():
    from app.modules.rocklab.experiments.experiment_data import load_dataset

    v1 = load_dataset("v1")
    v2 = load_dataset("v2")
    assert len(v1) == 724 and int(v1["evento"].sum()) == 181
    assert len(v2) == 702 and int(v2["evento"].sum()) == 180
    assert "ndvi_anillo" not in v1.columns and "ndvi_anillo" in v2.columns
    assert set(v1["proceso"].unique()) <= {"", "1100", "1300", "1500", "1600", "1700"}
    assert not v1.duplicated(subset=["latitud", "longitud"]).any()
    manifest = json.loads((Path("datasets/rocklab/manifests/canonical_v1.json")).read_text(encoding="utf-8"))
    assert manifest["validation"]["labels_verified"] is True
    assert manifest["counts"]["events"] == 181
    assert manifest["output"]["sha256"]
