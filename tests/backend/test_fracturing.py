"""FRACTURING NEURAL ROCKFALL: masa conservada, energía nunca creada, reproducible y con etiqueta sintética."""
from __future__ import annotations

import random

import pytest

from app.modules.simulator import fracturing as F
from app.modules.simulator import rockfall as R
from app.modules.simulator.terrain import plane_surface


def cfg(**kw) -> R.EngineConfig:
    base = dict(mass_kg=2000.0, g=9.81, restitution_n=0.4, mu_impact=0.2, mu_roll=0.45, dt=0.01, t_max=60.0,
                v_stop=0.05, v_min_bounce=0.5, sample_dt=0.05)
    base.update(kw)
    return R.EngineConfig(**base)


SLOPE = plane_surface(120, 120, 5.0, slope_deg=32.0, z0=1000.0)   # ladera sintética de 600 m


def run(**kw):
    return F.simulate(SLOPE, 300.0, 560.0, cfg(), F.FractureConfig(**kw), h0=40.0)   # cae desde 40 m


def test_split_masses_exact_and_sorted():
    m = F.split_masses(1234.5, 5, 1.5, random.Random(1))
    assert abs(sum(m) - 1234.5) < 1e-9 and m == sorted(m, reverse=True) and all(x > 0 for x in m)


def test_fractures_conserve_mass_and_never_create_energy():
    out = run()
    assert out["etiqueta"] == "SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED"
    assert out["fracturas"], "una caída de 40 m (½·vn² ≈ 390 J/kg) debe superar el umbral de 150 J/kg"
    b = out["balance"]
    assert abs(b["masa_final_kg"] - 2000.0) < 1e-6 and b["fragmentos_finales"] >= 2
    assert b["energia_creada_en_fracturas"] is False
    for f in out["fracturas"]:
        assert f["energia_fragmentos_kj"] <= f["energia_antes_kj"] and abs(sum(f["masas_kg"]) - sum(
            p["masa_kg"] for p in out["piezas"] if p["padre"] == f["bloque"])) < 1e-2
    z = out["zona_deposito"]
    assert z["x_min"] <= z["x_max"] and z["y_min"] <= z["y_max"]
    assert all(len(p["trayectoria"]) >= 1 for p in out["piezas"])


def test_reproducible_with_seed_and_limits():
    a, b = run(semilla=7), run(semilla=7)
    assert a["fracturas"] == b["fracturas"] and a["balance"] == b["balance"]
    assert len(run(max_fragmentos=3)["piezas"]) <= 3
    none = run(umbral_j_kg=1e9)                       # roca «irrompible»: un solo bloque, sin fracturas
    assert not none["fracturas"] and len(none["piezas"]) == 1
    assert max(p["generacion"] for p in run(max_generaciones=1)["piezas"]) <= 1


def test_invalid_parameters_rejected():
    with pytest.raises(ValueError, match="fragmentos"):
        run(fragmentos_min=1)
    with pytest.raises(ValueError, match="perdida_fractura"):
        run(perdida_fractura=1.0)


def test_api_fracture_trial(client, analyst_h, reader_h):
    assert client.post("/api/simulator/fracturamiento", headers=reader_h, json={}).status_code == 403
    r = client.post("/api/simulator/fracturamiento", headers=analyst_h, json={"semilla": 3})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["etiqueta"].startswith("SYNTHETIC") and d["terreno"]["tipo"] == "ladera sintética plana"
    assert abs(d["balance"]["masa_final_kg"] - 2000.0) < 1e-6
    bad = client.post("/api/simulator/fracturamiento", headers=analyst_h, json={"fragmentos_min": 6, "fragmentos_max": 3})
    assert bad.status_code == 422
    caps = client.get("/api/neurocore/modules/simulator", headers=reader_h).json()
    assert "fracturing_neural_rockfall" in str(caps)
