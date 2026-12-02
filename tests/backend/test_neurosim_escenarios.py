"""NEUROSIM fase 6: viviendas (daño potencial ilustrativo), evacuación dependiente del tiempo y escenarios A/B/C."""
from __future__ import annotations

import math

import numpy as np
import pytest

from app.modules.neurosim import evacuation as evac
from app.modules.neurosim import housing
from app.modules.neurosim import materials as mat
from app.modules.neurosim import scenarios as sc
from app.modules.neurosim import world as wd


@pytest.mark.parametrize("fluid", ["agua", "detritos"])
def test_damage_is_monotonic_and_masonry_is_more_resistant(fluid):
    hs = np.linspace(0, 4, 41)
    for t in housing.HOUSE_TYPES:
        lv = [housing.damage_level(t, fluid, h, 1.0, 0.0, 2.0 * h * 10) for h in hs]
        assert lv == sorted(lv), t.key                              # más agua nunca reduce el daño
        assert lv[0] == 0 and max(lv) == 3
    adobe, conf = housing.HOUSE_TYPES[housing.TYPE_INDEX["adobe"]], housing.HOUSE_TYPES[housing.TYPE_INDEX["confinada"]]
    for h in hs:
        assert housing.damage_level(conf, fluid, h, 1.0, 0.0, 10.0) <= housing.damage_level(adobe, fluid, h, 1.0, 0.0, 10.0)


def test_adobe_damage_grows_with_water_duration():
    adobe = housing.HOUSE_TYPES[housing.TYPE_INDEX["adobe"]]
    assert housing.damage_level(adobe, "agua", 0.4, 0.1, 0.2, 0) == 1
    assert housing.damage_level(adobe, "agua", 0.4, 0.1, 3.0, 0) == 2      # base humedecida mucho tiempo


def test_flat_route_time_matches_tobler_and_children_are_slower():
    n, dx = 20, 10.0
    z = np.zeros((n, n))
    safe = np.zeros((n, n), dtype=bool)
    safe[10, 15] = True
    never = np.full((n, n), np.inf)
    v_flat = 6.0 * math.exp(-3.5 * 0.05) / 3.6                             # m/s en llano (Tobler)
    r = evac.route(z, dx, never, safe, (10, 5), 0.0)
    assert r["estado"] == "llega" and r["tiempo_min"] == pytest.approx(100.0 / v_flat / 60.0, abs=0.06)
    rk = evac.route(z, dx, never, safe, (10, 5), 0.0, evac.CHILD_SPEED)
    assert rk["tiempo_min"] == pytest.approx(r["tiempo_min"] / evac.CHILD_SPEED, abs=0.06)
    assert r["ruta"][0] == [10, 5] and r["ruta"][-1] == [10, 15]


def test_route_respects_hazard_arrival_and_trapped_state():
    n, dx = 20, 10.0
    z = np.zeros((n, n))
    safe = np.zeros((n, n), dtype=bool)
    safe[:, 18:] = True
    t_haz = np.full((n, n), np.inf)
    t_haz[:, 10] = 30.0                                                    # una franja que se vuelve peligrosa a los 30 s
    assert evac.route(z, dx, t_haz, safe, (10, 5), 0.0)["estado"] == "no llega"   # tarda > 30 s en llegar a la franja
    t_haz[:, 10] = 600.0
    assert evac.route(z, dx, t_haz, safe, (10, 5), 0.0)["estado"] == "llega"
    t_haz[10, 5] = 10.0
    assert evac.route(z, dx, t_haz, safe, (10, 5), 20.0)["estado"] == "atrapado"


def test_houses_are_reproducible_and_on_buildable_ground():
    w = wd.build_valley(64, 10.0, 7)
    a, b = housing.place_houses(w, 30, 7), housing.place_houses(w, 30, 7)
    assert a == b and len(a) == 30
    assert len({(h["i"], h["j"]) for h in a}) == 30
    for h in a:
        assert w.material[h["i"], h["j"]] in (mat.INDEX["tierra"], mat.INDEX["arena"], mat.INDEX["arcilla"])


def test_scenarios_early_warning_never_worse_and_labels():
    r = sc.run({"tipo": "aluvion", "viviendas": 20, "retraso_min": 5, "alerta_min": 0,
                "simulacion": {"duracion_min": 8, "fotogramas": 4}}, "estandar")
    a, b, c = (r["escenarios"][k]["resumen"] for k in "ABC")
    assert b["hogares_que_llegan"] >= a["hogares_que_llegan"]               # misma física, salida antes
    assert b["viviendas_por_dano"] == a["viviendas_por_dano"]               # la alerta no cambia el daño
    severe = housing.LEVELS[3]
    assert c["viviendas_por_dano"][severe] <= a["viviendas_por_dano"][severe]   # menos volumen de laguna
    assert r["procedencia"] == "simulado" and "ILUSTRATIVO" in r["aviso_viviendas"]
    assert r["simulaciones"]["medidas"]["laguna"]["volumen_m3"] < r["simulaciones"]["base"]["laguna"]["volumen_m3"]


def test_scenarios_api_roles_and_validation(client, reader_h, analyst_h):
    body = {"parametros": {"tipo": "huayco", "n": 32, "viviendas": 5,
                           "simulacion": {"saturacion": 1.0, "duracion_min": 2, "fotogramas": 2}}}
    assert client.post("/api/neurosim/escenarios", headers=reader_h, json=body).status_code == 403
    r = client.post("/api/neurosim/escenarios", headers=analyst_h, json=body)
    assert r.status_code == 200 and set(r.json()["escenarios"]) == {"A", "B", "C"}
    for bad in ({"tipo": "sismo"}, {"viviendas": 500}, {"alerta_min": 30, "retraso_min": 10}, {"desague_c": 2},
                {"simulacion": "x"}, {"simulacion": {"n": 4096}}):
        assert client.post("/api/neurosim/escenarios", headers=analyst_h, json={"parametros": bad}).status_code == 422, bad
