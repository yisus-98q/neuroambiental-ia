"""NEURO 3D SIMULATOR: API, escenarios, reproducibilidad, comparación A–D, permisos, cancelación e informes.
Sin red: DEM sintético (ladera de 40° que termina en un llano) y obstáculos de prueba escritos en disco."""
from __future__ import annotations

import hashlib
import json
import math

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from app.core.config import settings
from app.database.session import SessionLocal
from app.models import DataRecord, Run
from app.modules.neuro3d import dem as demlib
from app.neurodata.service import get_or_create_source

BBOX = [-77.30, -9.30, -77.20, -9.20]
RES = 0.0003
FLOOR_LAT = -9.255          # al sur de esta latitud el terreno es llano
START = {"lon": -77.25, "lat": -9.250, "radio_m": 20.0}
SLOPE = 40.0


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _record(db, rel, data_type, title, extra, sim=False):
    p = settings.uploads_dir / rel
    src = get_or_create_source(db, "Prueba sintética", "prueba", "CC0", "")
    r = DataRecord(source_id=src.id, data_type=data_type, title=title, bbox=BBOX, validation_status="valido",
                   quality="media", provenance="Generado por las pruebas", is_simulated=sim, file_path=rel,
                   file_size=p.stat().st_size, sha256=_sha(p), extra=extra)
    db.add(r)
    db.commit()
    return r.id


@pytest.fixture(scope="module")
def dem_id():
    n = int(round(0.1 / RES))
    lats = BBOX[3] - (np.arange(n) + 0.5) * RES
    z = 2000 + np.maximum(0, (lats - FLOOR_LAT) * demlib.M_PER_DEG_LAT) * math.tan(math.radians(SLOPE))
    data = np.repeat(z[:, None], n, axis=1).astype("float32")
    rel = "terrain/test/sim_dem.tif"
    p = settings.uploads_dir / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(p, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32", crs="EPSG:4326",
                       transform=from_origin(BBOX[0], BBOX[3], RES, RES), nodata=demlib.DEM_NODATA) as dst:
        dst.write(data, 1)
    with SessionLocal() as db:
        return _record(db, rel, "raster_dem", "DEM sintético de prueba (ladera 40°)",
                       {"kind": "dem", "grid": {"bbox": BBOX, "res": RES, "width": n, "height": n}})


@pytest.fixture(scope="module")
def obstacle_ids():
    """Capa «OSM» de prueba (una vivienda en el llano, al pie de la ladera) y una «WorldCover» con árboles."""
    house = [[-77.2505, -9.2575], [-77.2495, -9.2575], [-77.2495, -9.2565], [-77.2505, -9.2565], [-77.2505, -9.2575]]
    fc = {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [house]},
          "properties": {"id": "test:casa1", "tipo": "vivienda", "nombre": "Vivienda de prueba", "fuente": "PRUEBA",
                         "confianza": "nula", "simulado": True, "efecto_fisico": False}}]}
    rel = "obstacles/test/osm.geojson"
    p = settings.uploads_dir / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(fc), encoding="utf-8")
    wrel = "obstacles/test/wc.tif"
    wp = settings.uploads_dir / wrel
    n = 1200
    cls = np.full((n, n), 30, dtype="uint8")
    cls[600:700, :] = 10                       # franja arbórea en la ladera
    with rasterio.open(wp, "w", driver="GTiff", width=n, height=n, count=1, dtype="uint8", crs="EPSG:4326",
                       transform=from_origin(BBOX[0], BBOX[3], 0.1 / n, 0.1 / n), nodata=0) as dst:
        dst.write(cls, 1)
    with SessionLocal() as db:
        osm = _record(db, rel, "geojson", "Obstáculos de prueba", {"kind": "obstaculos_osm", "licencia": "prueba"}, sim=True)
        wc = _record(db, wrel, "raster_cobertura", "Cobertura de prueba", {"kind": "cobertura_worldcover"}, sim=True)
    return {"osm": osm, "wc": wc}


def _scenario(dem_id, **kw):
    body = {"name": "Prueba", "dem_record_id": dem_id, "start": START, "window_half_m": 2500, "mode": "demostracion",
            "n_trajectories": 6, "seed": 7}
    body.update(kw)
    return body


def test_status_and_preset_are_readable(client, reader_h, dem_id):
    st = client.get("/api/simulator/status", headers=reader_h).json()
    assert st["disponible"] and st["version_motor"].startswith("rockfall-lumped-mass")
    pre = client.get("/api/simulator/parameters/preset", headers=reader_h).json()
    assert pre["unidades"]["densidad_kg_m3"] == "kg/m3"
    assert "SUPUESTO EXPERIMENTAL" in pre["parametros"]["restitucion_normal"]["fuente"]


def test_reader_cannot_create_or_run(client, reader_h, dem_id):
    assert client.post("/api/simulator/scenarios", json=_scenario(dem_id), headers=reader_h).status_code == 403
    assert client.post("/api/simulator/scenarios/x/run", headers=reader_h).status_code == 403
    assert client.post("/api/simulator/obstacles/estimate", json={"bbox": BBOX}, headers=reader_h).status_code == 403


def test_terrain_check_derivatives_and_dem_validation(client, reader_h, dem_id):
    r = client.post("/api/simulator/terrain/check", json={"record_id": dem_id, "lon": START["lon"], "lat": START["lat"],
                                                          "half_size_m": 2000}, headers=reader_h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["validacion"]["apto"] and d["validacion"]["limita_a_no_calibrado"]
    assert d["dem"]["sha256"] and d["dem"]["crs"] == "EPSG:4326"
    p = d["propiedades"]["punto"]
    assert p["pendiente_deg"] == pytest.approx(SLOPE, abs=0.5)
    assert p["orientacion_deg"] == pytest.approx(180.0, abs=0.5)        # la ladera desciende hacia el sur
    assert p["rugosidad_tri_m"] == pytest.approx(0.0, abs=0.5) or p["rugosidad_tri_m"] < 30


def test_scientific_mode_requires_all_parameters(client, analyst_h, dem_id):
    r = client.post("/api/simulator/scenarios", json=_scenario(dem_id, mode="cientifico"), headers=analyst_h)
    assert r.status_code == 422 and "indispensable" in r.text


def test_simulated_objects_must_be_labeled(client, analyst_h, dem_id):
    obj = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-77.25, -9.26]}, "properties": {}}
    r = client.post("/api/simulator/scenarios", json=_scenario(dem_id, simulated_objects=[obj]), headers=analyst_h)
    assert r.status_code == 422


def test_profile_limits_trajectories(client, analyst_h, dem_id):
    r = client.post("/api/simulator/scenarios", json=_scenario(dem_id, n_trajectories=4000), headers=analyst_h)
    assert r.status_code == 422 and "trayectorias" in r.text


@pytest.fixture(scope="module")
def demo_run(client, analyst_h, dem_id):
    from app.core import hardware
    with pytest.MonkeyPatch.context() as mp:   # misma memoria simulada que el resto de pruebas (conftest)
        mp.setattr(hardware, "memory_bytes", lambda: (8 * hardware.GB, 4 * hardware.GB))
        sc = client.post("/api/simulator/scenarios", json=_scenario(dem_id), headers=analyst_h)
        assert sc.status_code == 201, sc.text
        r = client.post(f"/api/simulator/scenarios/{sc.json()['id']}/run", headers=analyst_h)
        assert r.status_code == 201, r.text
    return sc.json(), r.json()


def test_demo_run_end_to_end(client, reader_h, demo_run):
    sc, run = demo_run
    assert run["estado_cientifico"] == "ESCENARIO HIPOTÉTICO"
    assert {"DEMOSTRACIÓN", "ESCENARIO NO CALIBRADO", "SUPUESTO EXPERIMENTAL"} <= set(run["etiquetas"])
    assert all(run["comprobaciones_fisicas"][k] for k in ("energia_no_aumenta", "sin_penetracion_grave", "valores_finitos"))
    res = client.get(f"/api/simulator/runs/{run['run_id']}?max_trajectories=3", headers=reader_h).json()
    assert len(res["trayectorias"]) == 3 and res["trayectorias_total"] == 6
    assert set(res["rellenados_demostracion"]) >= {"restitucion_normal", "friccion_rodadura"}
    # los bloques bajan hacia el sur y se detienen en el llano
    stops = [t for t in res["trayectorias"] if t["motivo_fin"] == "detenido"]
    assert stops and all(t["puntos"][-1][1] < FLOOR_LAT + 0.001 for t in stops)
    assert res["analisis"]["acumulacion"] and res["analisis"]["celdas"]
    assert max(c["frecuencia_paso"] for c in res["analisis"]["celdas"]) <= 1.0
    assert "probabilidad" in res["analisis"]["nota_frecuencia"].lower()     # aclara que NO lo es
    assert res["datos"]["dem"]["sha256"]


def test_run_is_a_simulation_in_neuroprediction(client, reader_h, demo_run):
    _, run = demo_run
    cat = client.get("/api/neuroprediction/catalog?tipo=simulacion&limit=200", headers=reader_h).json()
    item = next(i for i in cat["items"] if i["id"] == run["run_id"])
    assert item["estado_cientifico"] == "ESCENARIO HIPOTÉTICO"
    assert cat["totales_por_tipo"]["prediccion"] == 0 or all(i["id"] != run["run_id"] for i in
                                                            client.get("/api/neuroprediction/catalog?tipo=prediccion",
                                                                       headers=reader_h).json()["items"])


def test_report_markdown_and_json(client, analyst_h, demo_run):
    _, run = demo_run
    md = client.get(f"/api/simulator/runs/{run['run_id']}/report?format=md", headers=analyst_h)
    assert md.status_code == 200
    for section in ("## Identificación", "## Datos de entrada y procedencia", "## Parámetros", "## Supuestos",
                    "## Resultados", "## Obstáculos y exposición", "## Incertidumbre", "## Limitaciones",
                    "## Estado científico", "semilla 7"):
        assert section in md.text
    js = client.get(f"/api/simulator/runs/{run['run_id']}/report?format=json", headers=analyst_h).json()
    assert js["motor"].startswith("rockfall") and js["semilla"] == 7
    reports = client.get("/api/reports", headers=analyst_h).json()
    assert any(r.get("module_key") == "simulator" for r in reports)


def test_reproducibility_same_seed_same_result(client, analyst_h, demo_run):
    _, run = demo_run
    r = client.post(f"/api/simulator/runs/{run['run_id']}/reproduce", headers=analyst_h)
    assert r.status_code == 201, r.text
    assert r.json()["identico"] is True


def test_different_seed_changes_dispersion(client, analyst_h, demo_run):
    sc, run = demo_run
    v2 = client.post(f"/api/simulator/scenarios/{sc['id']}/duplicate", json={"seed": 8}, headers=analyst_h).json()
    assert v2["version"] == 2 and v2["familia"] == sc["familia"] and v2["padre"] == sc["id"]
    r2 = client.post(f"/api/simulator/scenarios/{v2['id']}/run", headers=analyst_h).json()
    assert r2["sha256_resultado"] != run["sha256_resultado"]
    hist = client.get(f"/api/simulator/scenarios/{sc['id']}/history", headers=analyst_h).json()
    assert [h["version"] for h in hist] == [1, 2]


def test_abcd_comparison_obstacles_have_no_physical_effect(client, analyst_h, dem_id, obstacle_ids):
    barrier = {"nombre": "Barrera de prueba", "altura_m": 3.0,
               "coordinates": [[-77.26, -9.2525], [-77.24, -9.2525]]}
    body = {"base": _scenario(dem_id, name="ABCD"), "vegetation_record_ids": [obstacle_ids["wc"]],
            "building_record_ids": [obstacle_ids["osm"]], "barriers": [barrier]}
    scs = client.post("/api/simulator/scenarios/abcd", json=body, headers=analyst_h)
    assert scs.status_code == 201, scs.text
    scs = {s["tipo_comparacion"]: s for s in scs.json()}
    runs = {k: client.post(f"/api/simulator/scenarios/{s['id']}/run", headers=analyst_h).json() for k, s in scs.items()}
    assert "ESCENARIO DE DISEÑO NO VALIDADO" in runs["D"]["etiquetas"]
    cmp = client.get(f"/api/simulator/compare?a={runs['A']['run_id']}&b={runs['D']['run_id']}", headers=analyst_h).json()
    assert cmp["fisica_identica"] is True
    assert {"obstaculos", "barreras"} <= set(cmp["cambios"])
    assert "parametros.restitucion_normal" in cmp["constantes"] and "semilla" in cmp["constantes"]
    assert any("NO demuestra" in e for e in cmp["explicacion"])
    b = cmp["barreras_B"][0]
    assert b["trayectorias_que_cruzan"] > 0 and b["etiqueta"] == "ESCENARIO DE DISEÑO NO VALIDADO"
    resC = client.get(f"/api/simulator/runs/{runs['C']['run_id']}", headers=analyst_h).json()
    assert resC["exposicion"]["por_tipo"].get("vivienda") == 1
    resB = client.get(f"/api/simulator/runs/{runs['B']['run_id']}", headers=analyst_h).json()
    assert resB["exposicion"]["celdas_arboreas_alcanzadas"] > 0


def test_cancellation_marks_run_cancelled(client, analyst_h, dem_id, monkeypatch):
    from app.core import jobs
    sc = client.post("/api/simulator/scenarios", json=_scenario(dem_id, name="Cancelar"), headers=analyst_h).json()

    def boom():
        raise jobs.Cancelled("Trabajo cancelado por el usuario.")
    monkeypatch.setattr(jobs, "check_cancel", boom)
    r = client.post(f"/api/simulator/scenarios/{sc['id']}/run", headers=analyst_h)
    assert r.status_code == 409
    with SessionLocal() as db:
        last = db.query(Run).filter(Run.run_type == "escenario_rockfall").order_by(Run.started_at.desc()).first()
        assert last.status == "cancelado"


def test_obstacle_download_requires_size_confirmation(client, analyst_h, monkeypatch, tmp_path):
    from app.modules.simulator import obstacles
    monkeypatch.setattr(obstacles, "osm_count", lambda bbox: {"elementos": 10, "bytes_estimados": 9000})
    fc = {"type": "FeatureCollection", "features": obstacles.osm_to_features({"elements": [
        {"type": "way", "id": 1, "version": 3, "timestamp": "2024-01-01T00:00:00Z",
         "tags": {"building": "house", "name": "Casa"},
         "geometry": [{"lon": -77.25, "lat": -9.26}, {"lon": -77.249, "lat": -9.26}, {"lon": -77.249, "lat": -9.259},
                      {"lon": -77.25, "lat": -9.26}]},
        {"type": "way", "id": 2, "tags": {"highway": "primary"},
         "geometry": [{"lon": -77.26, "lat": -9.27}, {"lon": -77.24, "lat": -9.27}]}]}),
          "metadatos": {"fecha_base_osm": "2026-11-25T00:00:00Z", "consulta": "q"}}
    monkeypatch.setattr(obstacles, "fetch_osm", lambda bbox: fc)
    body = {"bbox": [-77.27, -9.28, -77.23, -9.24], "sources": ["osm"]}
    est = client.post("/api/simulator/obstacles/estimate", json=body, headers=analyst_h).json()
    assert est["total_mb_estimado"] >= 0
    bad = client.post("/api/simulator/obstacles/download", json={**body, "confirmed_mb": -0.0}, headers=analyst_h)
    if est["total_mb_estimado"] > 0:
        assert bad.status_code == 422
    ok = client.post("/api/simulator/obstacles/download", json={**body, "confirmed_mb": est["total_mb_estimado"]},
                     headers=analyst_h)
    assert ok.status_code == 201, ok.text
    rec = ok.json()[0]
    assert rec["sha256"] and rec["extra"]["licencia"].startswith("ODbL") and rec["extra"]["efecto_fisico"] is False
    feats = client.get(f"/api/simulator/obstacles/features?record_ids={rec['id']}&bbox=-77.3,-9.3,-77.2,-9.2",
                       headers=analyst_h).json()
    kinds = {f["properties"]["tipo"] for f in feats["features"]}
    assert kinds == {"vivienda", "carretera"}
    assert all(f["properties"]["efecto_fisico"] is False for f in feats["features"])


def test_neurovoice_answers_from_active_run(client, reader_h, demo_run):
    _, run = demo_run
    res = client.get(f"/api/simulator/runs/{run['run_id']}", headers=reader_h).json()
    p95 = res["analisis"]["resumen"]["velocidad_max_m_s"]["p95"]

    def ask(msg):
        r = client.post("/api/neurovoice/chat", json={"message": msg, "context_module": "simulator",
                                                       "context_ref": run["run_id"]}, headers=reader_h)
        assert r.status_code == 200, r.text
        return r.json()

    v = ask("¿Qué velocidad alcanza?")
    assert v["module_key"] == "simulator" and str(p95) in v["reply"]
    assert run["run_id"][:8] in v["reply"]
    assert "lon -77.25" in ask("¿Dónde comienza la caída?")["reply"]
    assert "E = ½·m·v²" in ask("¿Qué energía tiene el bloque?")["reply"]
    assert "no incorpora capas de viviendas" in ask("¿Qué viviendas están dentro de la zona alcanzada?")["reply"]
    assert "ESCENARIO DE DISEÑO NO VALIDADO" in ask("¿Qué cambia si agrego una barrera?")["reply"]
    assert "SHA-256" in ask("¿Qué datos se utilizaron?")["reply"]
    assert "Limitación" in ask("¿Qué limitaciones tiene este resultado?")["reply"]
    d = ask("¿Cuál es la diferencia entre exposición, impacto, vulnerabilidad y riesgo?")["reply"]
    assert all(w in d for w in ("Exposición:", "Impacto:", "Vulnerabilidad:", "Riesgo:"))


def test_neurovoice_without_run_does_not_invent(client, reader_h):
    r = client.post("/api/neurovoice/chat", json={"message": "¿Qué velocidad alcanza?", "context_module": "simulator",
                                                   "context_ref": "0" * 32}, headers=reader_h).json()
    assert "no respondo con valores inventados" in r["reply"]


def test_neurocore_registers_simulator_operational(client, reader_h):
    m = client.get("/api/neurocore/modules/simulator").json()
    assert m["status"] == "operativo" and m["api_prefix"] == "/api/simulator"
    st = client.get("/api/simulator/status", headers=reader_h).json()
    assert st["simulaciones"]["ok"] >= 1 and "gpu" in st and st["max_trayectorias"] > 0
