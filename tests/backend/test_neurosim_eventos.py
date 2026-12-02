"""NEUROSIM fase 5: solucionador completo de aguas someras (swe.py), estabilidad de laderas (stability.py) y
eventos aluvión/huayco (events.py). Pruebas frente a soluciones exactas y de conservación."""
from __future__ import annotations

import base64

import numpy as np
import pytest

from app.modules.neurosim import events as ev
from app.modules.neurosim import materials as mat
from app.modules.neurosim import stability as stab
from app.modules.neurosim import swe
from app.modules.neurosim import world as wd


def _ritter(axis: str):
    nx, L, x0, h0, T = 400, 1000.0, 500.0, 1.0, 50.0
    dx = L / nx
    x = (np.arange(nx) + 0.5) * dx
    h = np.zeros((3, nx))
    h[:, x < x0] = h0
    if axis == "y":
        h = h.T.copy()
    s = swe.SweState.from_depth(h)
    swe.run(s, np.zeros_like(h), swe.Friction("agua", 0.0), dx, T)
    prof = s.h[1] if axis == "x" else s.h[:, 1]
    c0 = np.sqrt(swe.G * h0)
    xi = (x - x0) / T
    ha = np.where(xi < -c0, h0, np.where(xi > 2 * c0, 0.0, (2 * c0 - xi) ** 2 / (9 * swe.G)))
    return prof, ha, x, x0, c0, T


@pytest.mark.parametrize("axis", ["x", "y"])
def test_dam_break_matches_ritter(axis):
    """Ritter (1892): perfil con error L1 < 2 % y frente a ≥ 80 % de la distancia analítica (primer orden)."""
    prof, ha, x, x0, c0, T = _ritter(axis)
    assert np.abs(prof - ha).sum() / ha.sum() < 0.02
    front = x[np.nonzero(prof > 1e-3)[0].max()] - x0
    assert 0.8 < front / (2 * c0 * T) <= 1.02
    assert abs(prof[200] - 4.0 / 9.0) < 0.02          # h en la posición de la presa = 4/9·h0


def test_lake_at_rest_with_islands_is_exact():
    rng = np.random.default_rng(0)
    z = rng.random((40, 40)) * 1.5                      # parte del fondo emerge (islas): seco/mojado
    s = swe.SweState.from_depth(np.maximum(1.0 - z, 0))
    swe.run(s, z, swe.Friction("agua", 0.03), 1.0, 200.0)
    assert max(np.abs(s.hu).max(), np.abs(s.hv).max()) < 1e-10
    assert np.abs((z + s.h)[s.h > 1e-6] - 1.0).max() < 1e-12


def test_radial_dam_break_conserves_mass_and_symmetry():
    n = 64
    yy, xx = np.mgrid[0:n, 0:n]
    h = np.where(np.hypot(xx - 32, yy - 32) < 8, 3.0, 0.0)
    s = swe.SweState.from_depth(h)
    swe.run(s, 0.002 * (xx + yy), swe.Friction("agua", 0.03), 2.0, 60.0, "abierto")
    b = swe.mass_balance(s, h.sum() * 4.0, 2.0)
    assert b["error_relativo"] < 1e-12 and b["correccion_positividad_m3"] == 0.0 and (s.h >= 0).all()
    assert np.abs(s.h - s.h.T).max() < 1e-12


@pytest.mark.parametrize("kind", ["agua", "detritos"])
def test_uniform_flow_on_steep_slope_matches_exact_velocity(kind):
    """Régimen uniforme en ladera del 30 % con Δz por celda (1,5 m) MAYOR que la profundidad (1 m): sin la
    corrección de laderas empinadas se obtenía la mitad de la fuerza motriz (Voellmy: 4,9 frente a 10 m/s)."""
    n, dx, S = 240, 5.0, 0.3
    z = ((n - np.arange(n)) * S * dx)[:, None] * np.ones((1, 4))
    fr = swe.Friction("agua", 0.05) if kind == "agua" else swe.Friction("detritos", mu=0.1, xi=500.0)
    s = swe.SweState.from_depth(np.full((n, 4), 1.0))
    swe.run(s, z, fr, dx, 40.0, "abierto")
    mid = slice(n // 2 - 10, n // 2 + 10)
    h = s.h[mid, 1].mean()
    u = (s.hv[mid, 1] / s.h[mid, 1]).mean()
    exact = h ** (2 / 3) * S ** 0.5 / 0.05 if kind == "agua" else (500.0 * h * (S - 0.1)) ** 0.5
    assert abs(u - exact) / exact < 0.04


def test_voellmy_stops_below_friction_slope_and_flows_above():
    out = {}
    for slope in (0.05, 0.40):
        n = 64
        z = (n - np.arange(n))[:, None] * slope * 2.0 * np.ones((1, n))
        h = np.zeros((n, n))
        h[5:12, 28:36] = 2.0
        s = swe.SweState.from_depth(h)
        swe.run(s, z, swe.Friction("detritos", mu=0.2, xi=500.0), 2.0, 60.0)
        out[slope] = np.nonzero(s.h.sum(axis=1) > 1e-3)[0].max()
        if slope < 0.2:
            assert swe.speed(s).max() == 0.0           # detenido (Coulomb)
    assert out[0.05] < 25 < 55 < out[0.40]


def test_infinite_slope_exact_and_monotonic():
    z = np.add.outer(np.arange(32) * 10.0 * np.tan(np.radians(25)), np.zeros(32))
    arena = np.full((32, 32), mat.INDEX["arena"], dtype=np.int8)
    fs = stab.factor_of_safety(z, 10.0, arena, np.full((32, 32), 2.0), np.zeros((32, 32)), 0.0)
    assert fs[16, 16] == pytest.approx(np.tan(np.radians(33)) / np.tan(np.radians(25)), rel=1e-9)
    w = wd.build_valley(64, 10.0, 7)
    counts = [int((stab.factor_of_safety(w.z, 10.0, w.material, w.soil_depth, w.veg, m) < 1).sum()) for m in (0, .5, 1)]
    assert counts[0] <= counts[1] <= counts[2] and counts[2] > counts[0]   # saturar nunca estabiliza
    no_soil = w.soil_depth == 0
    assert (stab.factor_of_safety(w.z, 10.0, w.material, w.soil_depth, w.veg, 1.0)[no_soil] == stab.FS_CAP).all()


def test_aluvion_conserves_volume_and_reaches_downstream():
    r = ev.run_event({"evento": "aluvion", "n": 64, "volumen_laguna_m3": 100_000, "duracion_min": 8,
                      "fotogramas": 4}, "estandar")
    assert r["laguna"]["volumen_m3"] == pytest.approx(100_000, rel=1e-9)
    assert r["balance_masa"]["error_relativo"] < 1e-12
    assert r["resumen"]["alcance_filas"] > 40 and 1.0 < r["resumen"]["v_max_m_s"] < 40.0
    arr = np.frombuffer(base64.b64decode(r["maximos"]["llegada_s"]), "<u2")
    assert (arr == 0).any() and (arr == ev.NO_ARRIVAL).any()


def test_huayco_releases_unstable_soil_only():
    r = ev.run_event({"evento": "huayco", "n": 64, "saturacion": 1.0, "duracion_min": 5, "fotogramas": 3}, "estandar")
    st = r["estabilidad"]
    fs = np.frombuffer(base64.b64decode(st["fs_x100"]), "<u2") / 100.0
    scar = np.frombuffer(base64.b64decode(st["cicatriz_cm"]), "<u2") / 100.0
    assert st["celdas_inestables"] == int((fs < 1.0).sum()) > 0
    assert (scar[fs >= 1.0] == 0).all() and (scar[fs < 1.0] > 0).all()
    assert r["balance_masa"]["error_relativo"] < 1e-12
    dry = ev.run_event({"evento": "huayco", "n": 64, "saturacion": 0.0, "duracion_min": 2, "fotogramas": 2}, "estandar")
    assert dry["estabilidad"]["celdas_inestables"] < st["celdas_inestables"]


@pytest.mark.parametrize("boundary", ["abierto", "cerrado"])
def test_erosion_conserves_sediment_and_spares_rock(boundary):
    r = ev.run_event({"evento": "aluvion", "reologia": "agua", "erosion": True, "n": 64, "duracion_min": 4,
                      "volumen_laguna_m3": 100_000, "fotogramas": 2, "contorno": boundary}, "estandar")
    e = r["erosion"]
    assert e["error_relativo_sedimento"] < 1e-10 and e["erosionado_m3"] > 0
    assert (e["salida_solido_m3"] > 0) == (boundary == "abierto")
    dz = (np.frombuffer(base64.b64decode(e["cambio_lecho_cm"]), "<u2").astype(float) - 32768) / 100
    w = wd.build_valley(64, 10.0, 7)
    assert (dz[(w.material == mat.INDEX["roca"]).ravel()] >= 0).all()      # la roca no se erosiona
    assert r["balance_masa"]["error_relativo"] < 1e-12


def test_still_water_does_not_erode():
    from app.modules.neurosim import sediment as sedm
    n = 32
    z = np.zeros((n, n))
    material = np.full((n, n), mat.INDEX["arena"], dtype=np.int8)
    s = swe.SweState.from_depth(np.full((n, n), 1.0))
    sed = sedm.SedState.new(np.full((n, n), 1.0), material)
    man = np.full((n, n), 0.03)
    for _ in range(50):
        c_old = sedm.concentration(sed, s.h)
        swe.step(s, z, swe.Friction("agua", man), 1.0, 0.1)
        sedm.step(sed, c_old, s.h, swe.speed(s), s.fx, s.fy, z, man, sedm.tau_c_map(material), 0.1, 1.0)
    assert sed.volumes["erosionado_solido_m3"] == 0.0 and (z == 0).all()


def test_event_api_roles_and_limits(client, reader_h, analyst_h):
    body = {"parametros": {"evento": "aluvion", "n": 32, "volumen_laguna_m3": 20_000, "duracion_min": 2, "fotogramas": 2}}
    assert client.post("/api/neurosim/evento", headers=reader_h, json=body).status_code == 403
    r = client.post("/api/neurosim/evento", headers=analyst_h, json=body)
    assert r.status_code == 200 and r.json()["procedencia"] == "simulado" and r.json()["limitaciones"]
    for bad in ({"evento": "tsunami"}, {"n": 2048}, {"mu": 2.0}, {"saturacion": 1.5}, {"volumen_laguna_m3": 1},
                {"erosion": True, "reologia": "detritos"}, {"erosion": "si"}):
        assert client.post("/api/neurosim/evento", headers=analyst_h, json={"parametros": bad}).status_code == 422, bad
