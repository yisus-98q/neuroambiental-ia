"""NEUROSIM (fase 4): mundo por capas, lluvia, infiltración y agua superficial local-inercial.
Pruebas físicas (reposo, conservación, Ritter), de comportamiento (el agua va al cauce) y de la API."""
from __future__ import annotations

import base64

import numpy as np
import pytest

from app.modules.neurosim import engine, hydro as hy, materials as mat, world as wd


def _run(z, h0, manning, seconds, dx, rain=lambda t: 0.0, ks=None, cap=None, boundary="cerrado"):
    s = hy.WaterState.dry(z.shape)
    s.h = h0.copy()
    ks = np.zeros(z.shape) if ks is None else ks
    cap = np.zeros(z.shape) if cap is None else cap
    t = 0.0
    while t < seconds:
        dt = min(hy.cfl_dt(s.h, dx), seconds - t)
        hy.step(s, z, manning, dx, dt, rain(t), ks, cap, boundary)
        t += dt
    return s


def test_lake_at_rest_stays_at_rest():
    """Equilibrio: superficie libre plana sobre fondo irregular → ningún caudal espurio."""
    rng = np.random.default_rng(0)
    z = rng.random((48, 48)) * 0.5
    s = _run(z, np.maximum(1.0 - z, 0), np.full(z.shape, 0.03), 600.0, 1.0)
    assert max(np.abs(s.qx).max(), np.abs(s.qy).max()) < 1e-12
    assert np.abs((z + s.h)[s.h > 0] - 1.0).max() < 1e-12


@pytest.mark.parametrize("boundary", ["cerrado", "abierto"])
def test_mass_is_conserved_with_rain_and_infiltration(boundary):
    rng = np.random.default_rng(1)
    n = 48
    z = np.add.outer(np.linspace(8, 0, n), np.zeros(n)) + rng.random((n, n))
    s = _run(z, np.zeros((n, n)), np.full((n, n), 0.03), 2400.0, 10.0,
             rain=hy.hyetograph("triangular", 60.0, 1200.0), ks=np.full((n, n), 2e-6),
             cap=np.full((n, n), 0.005), boundary=boundary)
    b = hy.mass_balance(s, 0.0, 10.0)
    assert b["error_relativo"] < 1e-9 and (s.h >= 0).all()
    assert b["infiltracion_m3"] > 0 and (b["salida_m3"] > 0) == (boundary == "abierto")


def test_dam_break_against_ritter_with_documented_front_lag():
    """Rotura de presa sobre fondo seco sin fricción frente a la solución analítica de Ritter (1892).
    La aproximación local-inercial (sin advección) reproduce el perfil con error L1 moderado pero RETRASA el
    frente (~1/3 de la velocidad): limitación documentada en engine.LIMITATIONS. Si esto cambia, revisar la doc."""
    nx, L, x0, h0, T = 400, 1000.0, 500.0, 1.0, 50.0
    dx = L / nx
    x = (np.arange(nx) + 0.5) * dx
    h_init = np.zeros((3, nx))
    h_init[:, x < x0] = h0
    s = _run(np.zeros((3, nx)), h_init, np.zeros((3, nx)), T, dx)
    c0 = np.sqrt(hy.G * h0)
    xi = (x - x0) / T
    ha = np.where(xi < -c0, h0, np.where(xi > 2 * c0, 0.0, (2 * c0 - xi) ** 2 / (9 * hy.G)))
    l1 = np.abs(s.h[1] - ha).sum() / ha.sum()
    front = x[np.nonzero(s.h[1] > 1e-3)[0].max()] - x0
    assert l1 < 0.15
    assert 0.2 < front / (2 * c0 * T) < 0.6
    assert np.any("RETRASA" in t for t in engine.LIMITATIONS)


def test_infiltration_depends_on_material():
    roca, arena, arcilla = (mat.MATERIALS[mat.INDEX[k]] for k in ("roca", "arena", "arcilla"))
    assert roca.ks_m_s == 0 and arena.ks_m_s > 100 * arcilla.ks_m_s > 0
    n = 32
    material = np.array([[mat.INDEX["roca"], mat.INDEX["arena"]]] * (n // 2), dtype=np.int8).repeat(n // 2, axis=1)
    ks = np.array([m.ks_m_s for m in mat.MATERIALS])[material]
    s = _run(np.zeros(material.shape), np.zeros(material.shape), np.full(material.shape, 0.03), 600.0, 10.0,
             rain=hy.hyetograph("constante", 30.0, 600.0), ks=ks, cap=np.full(material.shape, 1.0))
    assert s.infiltrated[material == mat.INDEX["roca"]].max() == 0
    assert s.infiltrated[material == mat.INDEX["arena"]].min() > 0


def test_world_is_reproducible_and_layered():
    a, b = wd.build_valley(64, 10.0, 3), wd.build_valley(64, 10.0, 3)
    assert np.array_equal(a.z, b.z) and np.array_equal(a.material, b.material)
    assert not np.array_equal(a.z, wd.build_valley(64, 10.0, 4).z)
    present = set(np.unique(a.material).tolist())
    assert {mat.INDEX["roca"], mat.INDEX["tierra"], mat.INDEX["cauce"], mat.INDEX["arena"]} <= present
    assert (a.soil_depth[a.material == mat.INDEX["roca"]] == 0).all()
    # regresión: el lecho del río desciende siempre hacia el sur (sin pozas artificiales de varios metros)
    bed = np.where(a.material == mat.INDEX["cauce"], a.z, np.inf).min(axis=1)
    assert (np.diff(bed) < 0).all()
    with pytest.raises(wd.WorldError):
        wd.build_valley(50)


def test_rain_concentrates_water_in_the_channel():
    r = engine.run_rain({"n": 64, "duracion_total_min": 60, "duracion_lluvia_min": 40, "intensidad_mm_h": 80,
                         "fotogramas": 4, "contorno": "abierto"}, "ligero")
    n = r["n"]
    h_max = np.frombuffer(base64.b64decode(r["maximos"]["h_cm"]), dtype="<u2").reshape(n, n) / 100.0
    w = wd.build_valley(64, 10.0, 7)
    channel = h_max[w.material == mat.INDEX["cauce"]].mean()
    slopes = h_max[w.material == mat.INDEX["roca"]].mean()
    assert channel > 2 * slopes
    # regresión: con q/h en celdas que se vacían salían cientos de m/s; con q/h_f quedan valores físicos
    assert 0.1 < r["resumen"]["v_max_m_s"] < 10.0
    assert r["balance_masa"]["error_relativo"] < 1e-9
    assert r["balance_masa"]["salida_m3"] > 0


def test_api_labels_reproducibility_and_profile_limits(client, reader_h, analyst_h):
    cfg = client.get("/api/neurosim/config", headers=reader_h).json()
    assert cfg["estado"] == wd.STATUS and cfg["sector"] == wd.CHUNK and len(cfg["materiales"]) == len(mat.MATERIALS)
    m = client.get("/api/neurosim/mundo?n=64", headers=reader_h).json()
    assert m["procedencia"] == "simulado" and len(m["sectores"]) == 4 and len(m["sectores"][0]["z_dm"]) == wd.CHUNK
    body = {"parametros": {"n": 64, "duracion_total_min": 20, "duracion_lluvia_min": 10, "fotogramas": 3}}
    # trabajo pesado: el lector no puede lanzarlo (igual que las ejecuciones del simulador)
    assert client.post("/api/neurosim/lluvia", headers=reader_h, json=body).status_code == 403
    r1 = client.post("/api/neurosim/lluvia", headers=analyst_h, json=body).json()
    r2 = client.post("/api/neurosim/lluvia", headers=analyst_h, json=body).json()
    assert r1["procedencia"] == "simulado" and r1["estado"] == wd.STATUS and r1["limitaciones"]
    assert r1["resumen"] == r2["resumen"] and r1["fotogramas"]["h_cm"] == r2["fotogramas"]["h_cm"]
    assert len(base64.b64decode(r1["fotogramas"]["h_cm"][-1])) == 64 * 64 * 2
    for bad in ({"n": 1024}, {"n": 50}, {"duracion_lluvia_min": 999, "duracion_total_min": 60},
                {"intensidad_mm_h": -1}, {"contorno": "magico"}, {"hietograma": "x"}):
        assert client.post("/api/neurosim/lluvia", headers=analyst_h, json={"parametros": bad}).status_code == 422, bad
