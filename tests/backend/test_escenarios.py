"""NEURO 3D LAB · escenarios: ciudad sintética reproducible, fenómenos etiquetados y medidas con efectos declarados."""
from __future__ import annotations

from app.modules.neuro3d import hazards as hz


def test_city_is_synthetic_and_reproducible(client, reader_h):
    a = client.get("/api/escenarios/ciudad?semilla=7", headers=reader_h).json()
    b = client.get("/api/escenarios/ciudad?semilla=7", headers=reader_h).json()
    assert a == b and a["n"] == hz.N and a["casas"] and a["rio"] and a["arboles"]
    assert "SINTÉTICA" in a["procedencia"] and a["estado"] == hz.STATUS
    assert client.get("/api/escenarios/ciudad?semilla=8", headers=reader_h).json()["alturas"] != a["alturas"]


def test_every_phenomenon_runs_and_is_labelled(client, reader_h):
    for f in hz.PHENOMENA:
        r = client.post("/api/escenarios/simular", headers=reader_h, json={"fenomeno": f}).json()
        assert r["estado"] == hz.STATUS and r["modelo"] and r["exposicion"]
        assert sum(r["resumen"].values()) == len(r["exposicion"])
        assert ("trayectorias" in r) or (r.get("fotogramas") and len(r["fotogramas"]) > 1)
        assert "solo visual" in r["polvo_nota"]


def test_invalid_input_is_rejected(client, reader_h):
    assert client.post("/api/escenarios/simular", headers=reader_h, json={"fenomeno": "terremoto"}).status_code == 422
    assert client.post("/api/escenarios/simular", headers=reader_h,
                       json={"fenomeno": "huayco", "parametros": {"volumen_m3": -5}}).status_code == 422


def test_measures_are_declared_and_compared_with_same_seed():
    cmp = hz.compare("huayco", None, {"base": [], "sin_reubicar": ["muro", "reforestacion"],
                                      "combinado": ["muro", "reforestacion", "reubicacion"]})
    sin, comb = cmp["escenarios"]["sin_reubicar"], cmp["escenarios"]["combinado"]
    # la reubicación retira las casas en exposición alta del escenario con las demás medidas
    assert comb["reubicadas"] == sin["resumen"]["alta"] > 0 and comb["resumen"]["alta"] == 0
    r = hz.simulate("rockfall", None, ["muro", "monitoreo", "reforestacion"])
    texto = " ".join(r["notas"])
    assert "HIPOTÉTICO" in texto and "no cambia la física" in texto and "PARAMÉTRICO" in texto


def test_wall_never_adds_energy_to_rocks():
    base = hz.simulate("rockfall", None, [])
    muro = hz.simulate("rockfall", None, ["muro"])
    e_base = max(p[3] for t in base["trayectorias"] for p in t)
    e_muro = max(p[3] for t in muro["trayectorias"] for p in t)
    assert e_muro <= e_base
    assert muro["resumen"]["alta"] <= base["resumen"]["alta"]


def test_unknown_measures_are_ignored_and_reported():
    r = hz.simulate("inundacion", {"altura_m": 2}, ["muro", "magia"])
    assert r["medidas"] == ["muro"] and r["parametros"]["altura_m"] == 2.0


def test_dust_cloud_moves_downwind_and_is_labelled():
    def centroid_x(direction):
        r = hz.simulate("polvo", {"direccion_deg": direction, "viento_m_s": 5.0}, [], 7)
        last = r["fotogramas"][-1]
        assert last and r["tipo"] == "flujo" and "SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED" in r["estado"]
        w = sum(v for _, _, v in last)
        return sum(x * v for _, x, v in last) / w
    first = hz.simulate("polvo", {"direccion_deg": 90.0}, [], 7)["fotogramas"][0]
    x0 = sum(x for _, x, _ in first) / len(first)
    assert centroid_x(90.0) > x0 + 3          # viento hacia el este: la nube avanza al este
    assert centroid_x(270.0) < x0 - 3         # viento hacia el oeste: al oeste
