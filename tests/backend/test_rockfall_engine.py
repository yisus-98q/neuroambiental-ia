"""NEURO_ROCKFALL_ENGINE: casos de referencia con solución ANALÍTICA (misión 2.2, §14).

Pasar estas pruebas demuestra que el código resuelve correctamente el modelo de masa concentrada; NO valida el
modelo frente a caídas de rocas reales (eso exige trayectorias observadas independientes)."""
from __future__ import annotations

import math

import numpy as np
import pytest

from app.modules.simulator import params as P
from app.modules.simulator import rockfall as R
from app.modules.simulator.terrain import Surface, plane_surface

G = 9.81


def cfg(**kw) -> R.EngineConfig:
    base = dict(mass_kg=1000.0, g=G, restitution_n=0.5, mu_impact=0.0, mu_roll=0.3, dt=0.01, t_max=60.0,
                v_stop=0.05, v_min_bounce=0.5, sample_dt=0.01)
    base.update(kw)
    return R.EngineConfig(**base)


def flat(n=400, cell=10.0):
    return plane_surface(n, n, cell, slope_deg=0.0, z0=1000.0)


def test_surface_bilinear_plane_exact():
    s = plane_surface(50, 50, 10.0, slope_deg=30.0, z0=2000.0, azimuth_deg=180.0)
    t = math.tan(math.radians(30))
    for x, y in ((55.0, 77.0), (123.4, 321.0)):
        assert s.height(x, y) == pytest.approx(2000.0 + t * y, abs=1e-9)
        n = s.normal(x, y)
        assert n[2] == pytest.approx(math.cos(math.radians(30)), abs=1e-12)
        assert n[1] == pytest.approx(-math.sin(math.radians(30)), abs=1e-12)


def test_free_fall_matches_analytic_solution():
    s, h = flat(), 50.0
    tr = R.simulate(s, 2000.0, 2000.0, cfg(restitution_n=0.0, v_min_bounce=100.0), h0=h)
    imp = tr.impacts[0]
    assert imp["t"] == pytest.approx(math.sqrt(2 * h / G), abs=1e-4)
    assert imp["v_antes_m_s"] == pytest.approx(math.sqrt(2 * G * h), abs=1e-3)
    # posiciones registradas durante el vuelo: z = z0 + h − ½gt²
    for t, z in zip(tr.t[:50], tr.z[:50]):
        assert z == pytest.approx(1000.0 + h - 0.5 * G * t * t, abs=1e-9)
    # energía cinética E = ½mv² en el impacto
    assert imp["e_antes_kj"] == pytest.approx(0.5 * 1000 * 2 * G * h / 1000, rel=1e-4)


def test_bounce_on_flat_ground_restitution_and_apex():
    s, h, rn = flat(), 20.0, 0.6
    tr = R.simulate(s, 2000.0, 2000.0, cfg(restitution_n=rn, v_min_bounce=0.5, sample_dt=0.001, dt=0.001), h0=h)
    i1, i2 = tr.impacts[0], tr.impacts[1]
    assert i1["v_despues_m_s"] == pytest.approx(rn * i1["v_antes_m_s"], rel=1e-6)
    # tiempo entre impactos = 2·v'/g y altura del ápice = Rn²·h
    assert i2["t"] - i1["t"] == pytest.approx(2 * i1["v_despues_m_s"] / G, abs=2e-3)
    zs = np.array(tr.z)
    ts = np.array(tr.t)
    apex = zs[(ts > i1["t"]) & (ts < i2["t"])].max() - 1000.0
    assert apex == pytest.approx(rn * rn * h, rel=2e-3)
    # pérdida de energía en el impacto coherente con el modelo: (1 − Rn²) de la energía
    assert i1["e_despues_kj"] == pytest.approx(rn * rn * i1["e_antes_kj"], rel=1e-5)


def test_coulomb_friction_on_oblique_impact():
    s = flat()
    rn, mu = 0.5, 0.2
    tr = R.simulate(s, 2000.0, 2000.0, cfg(restitution_n=rn, mu_impact=mu), v0=(10.0, 0.0, 0.0), h0=10.0)
    imp = tr.impacts[0]
    vn = math.sqrt(2 * G * 10.0)
    vt_after = 10.0 - mu * (1 + rn) * vn
    assert imp["v_despues_m_s"] == pytest.approx(math.hypot(rn * vn, vt_after), rel=1e-4)


def test_sliding_on_incline_matches_analytic_acceleration():
    theta, mu = 35.0, 0.3
    s = plane_surface(300, 300, 10.0, slope_deg=theta, z0=3000.0)
    tr = R.simulate(s, 1500.0, 2800.0, cfg(mu_roll=mu, dt=0.001, sample_dt=0.1), h0=0.0)
    a = G * (math.sin(math.radians(theta)) - mu * math.cos(math.radians(theta)))
    for t, v in zip(tr.t[1:40], tr.speed[1:40]):
        assert v == pytest.approx(a * t, rel=1e-6)
    i = 30
    dist = math.hypot(tr.x[i] - tr.x[0], tr.y[i] - tr.y[0]) / math.cos(math.radians(theta))
    assert dist == pytest.approx(0.5 * a * tr.t[i] ** 2, rel=2e-3)   # semi-implícito: error O(Δt)
    assert all(m == "contacto" for m in tr.mode)


def test_block_does_not_move_when_friction_holds_it():
    s = plane_surface(100, 100, 10.0, slope_deg=20.0, z0=3000.0)
    tr = R.simulate(s, 500.0, 500.0, cfg(mu_roll=0.5), h0=0.0)
    assert tr.end_reason == "detenido"
    assert tr.summary()["alcance_horizontal_m"] == 0.0


def test_stops_on_flat_runout_after_slope():
    """Ladera de 40° que termina en un llano: el bloque baja, rueda por el llano y se detiene."""
    cell, n = 5.0, 400
    xs = (np.arange(n) + 0.5) * cell
    ys = (np.arange(n) + 0.5) * cell
    zrow = np.where(ys > 1000, (ys - 1000) * math.tan(math.radians(40)), 0.0) + 2000
    s = Surface(z=np.repeat(zrow[:, None], n, axis=1), dx=cell, dy=cell, lon0=0, lat0=0, dlon=1e-4, dlat=1e-4)
    tr = R.simulate(s, xs[200], 1500.0, cfg(mu_roll=0.5, mu_impact=0.3, restitution_n=0.3), h0=0.0)
    assert tr.end_reason == "detenido"
    assert tr.y[-1] < 1000.0                     # llegó al llano
    assert R.energy_gain_ok(tr, G)
    assert tr.penetration_max_m <= R.PENETRATION_TOL_M + 1e-9


def test_energy_never_increases_and_no_penetration_on_rough_terrain():
    rng = np.random.default_rng(3)
    n, cell = 200, 10.0
    yy, xx = np.mgrid[0:n, 0:n] * cell
    z = 3000 + 0.6 * yy + 15 * np.sin(xx / 60) * np.cos(yy / 45) + rng.normal(0, 1.5, (n, n))
    s = Surface(z=z, dx=cell, dy=cell, lon0=0, lat0=0, dlon=1e-4, dlat=1e-4)
    for x0 in (600.0, 1000.0, 1400.0):
        tr = R.simulate(s, x0, 1800.0, cfg(restitution_n=0.4, mu_impact=0.4, mu_roll=0.35), h0=2.0)
        assert R.energy_gain_ok(tr, G), tr.energy_gain_max_j
        assert tr.penetration_max_m <= 1e-3
        assert all(math.isfinite(v) for v in tr.speed)


def test_time_step_sensitivity_is_small():
    s = plane_surface(400, 400, 5.0, slope_deg=38.0, z0=3000.0)
    runs = [R.simulate(s, 1000.0, 1900.0, cfg(mu_roll=0.45, dt=dt, t_max=30), h0=1.0).summary() for dt in (0.01, 0.005)]
    assert runs[0]["velocidad_max_m_s"] == pytest.approx(runs[1]["velocidad_max_m_s"], rel=0.02)


def test_leaving_the_area_is_reported():
    s = plane_surface(60, 60, 10.0, slope_deg=45.0, z0=3000.0)
    tr = R.simulate(s, 300.0, 300.0, cfg(mu_roll=0.2), h0=0.0)
    assert tr.end_reason == "sale_del_area"


def test_start_outside_or_without_data_is_rejected():
    s = flat(20)
    with pytest.raises(ValueError):
        R.simulate(s, -5.0, 10.0, cfg())
    s.z[5:8, 5:8] = np.nan
    with pytest.raises(ValueError):
        R.simulate(s, 65.0, 65.0, cfg())


def test_initial_velocity_follows_steepest_descent():
    s = plane_surface(50, 50, 10.0, slope_deg=30.0, azimuth_deg=180.0)
    vx, vy, vz = R.initial_velocity(s, 250.0, 250.0, 5.0, "pendiente")
    assert math.hypot(vx, math.hypot(vy, vz)) == pytest.approx(5.0)
    assert vx == pytest.approx(0.0, abs=1e-9) and vy < 0 and vz < 0


# ---------------------------------------------------------------- parámetros y unidades
def test_scientific_mode_blocks_missing_parameters():
    v = P.validate({}, {}, "cientifico")
    assert not v["apto"]
    assert {i["parametro"] for i in v["problemas"] if i["estado"] == "bloqueante"} >= set(P.REQUIRED)


def test_demo_mode_fills_and_lists_parameters():
    v = P.validate({}, {}, "demostracion")
    assert v["apto"]
    assert set(P.REQUIRED) <= set(v["rellenados"])
    st = P.scientific_state(v["parametros"], "demostracion", {"limita_a_no_calibrado": True}, False)
    assert st["estado_cientifico"] == "ESCENARIO HIPOTÉTICO"
    assert "DEMOSTRACIÓN" in st["etiquetas"] and "ESCENARIO NO CALIBRADO" in st["etiquetas"]


def test_incompatible_units_and_out_of_range_values_are_blocked():
    p = P.literature_preset()["parametros"]
    p["densidad_kg_m3"] = {**p["densidad_kg_m3"], "unidad": "g/cm3", "valor": 2.65}
    p["restitucion_normal"] = {**p["restitucion_normal"], "valor": 1.4}
    v = P.validate(p, {}, "cientifico")
    bad = {i["parametro"] for i in v["problemas"] if i["estado"] == "bloqueante"}
    assert {"densidad_kg_m3", "restitucion_normal"} <= bad


def test_literature_preset_is_experimental_never_calibrated():
    p = P.literature_preset()["parametros"]
    v = P.validate(p, {}, "cientifico")
    assert v["apto"]
    st = P.scientific_state(v["parametros"], "cientifico", {"limita_a_no_calibrado": True}, has_barriers=True)
    assert st["estado_cientifico"] == "SIMULACIÓN EXPERIMENTAL"
    assert {"SUPUESTO EXPERIMENTAL", "ESCENARIO NO CALIBRADO", "ESCENARIO DE DISEÑO NO VALIDADO"} <= set(st["etiquetas"])


def test_mass_from_shape_density_and_dimensions():
    v = P.values({"forma": {"valor": "esfera"}, "dimensiones_m": {"valor": [1.0]}, "densidad_kg_m3": {"valor": 2650.0}}, {})
    assert v["masa_kg"] == pytest.approx(2650.0 * math.pi / 6)


def test_block_in_v_shaped_pit_stops_by_stagnation_not_by_time_limit():
    """Depresión en V con paredes de 35° (> ángulo de fricción): sin el criterio de estancamiento la masa puntual
    oscilaría hasta el tiempo máximo. Debe detenerse en el fondo."""
    n, cell = 120, 5.0
    xs = (np.arange(n) + 0.5) * cell
    z = 2000 + np.abs(xs - xs[n // 2]) * math.tan(math.radians(35))
    s = Surface(z=np.repeat(z[None, :], n, axis=0), dx=cell, dy=cell, lon0=0, lat0=0, dlon=1e-4, dlat=1e-4)
    tr = R.simulate(s, xs[n // 2] + 40.0, 300.0, cfg(mu_roll=0.3, t_max=300), h0=0.0)
    assert tr.end_reason == "detenido_en_depresion"
    assert abs(tr.x[-1] - xs[n // 2]) < 2 * cell
    assert tr.t[-1] < 300
    assert R.energy_gain_ok(tr, G)
