"""Herramientas geoespaciales del agente: solo datos reales cargados; dicen lo que falta."""
from __future__ import annotations

import numpy as np
import pytest

from app.core.config import settings
from app.database.session import SessionLocal
from app.models import DataRecord, Source
from app.modules.neuro3d import dem as demlib
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice import geo_tools as gt
from app.modules.environmental import raster

AGENT = "/api/neurovoice/agent"
BBOX = [-77.60, -9.60, -77.50, -9.50]


def test_parse_point_formats():
    assert gt.parse_point("analiza latitud -9.53 longitud -77.53") == (-9.53, -77.53)
    assert gt.parse_point("lat -9,53 lon -77,53") == (-9.53, -77.53)
    assert gt.parse_point("analiza la ubicación -9.53, -77.53") == (-9.53, -77.53)
    assert gt.parse_point("analiza esta ubicación") is None


def test_intents_route_to_geo_tools():
    for text, want in [("analiza esta ubicación", "get_coordinates"), ("dame las coordenadas de este punto", "get_coordinates"),
                       ("qué territorios hay cargados", "get_territory_data"), ("hola, buenos días", "saludo")]:
        assert ag.NET.predict(text)[0] == want, text


def test_asks_for_a_point_and_rejects_invalid_ones(client, reader_h):
    r = client.post(AGENT, headers=reader_h, json={"message": "analiza esta ubicación"}).json()["reply"]
    assert "No invento coordenadas" in r
    bad = client.post(AGENT, headers=reader_h, json={"message": "analiza la ubicación latitud 95.5 longitud -77.5"}).json()["reply"]
    assert "no son válidas" in bad


@pytest.fixture()
def dem_record():
    """DEM real (GeoTIFF) con un plano inclinado: ≈5° hacia el sur, 3000–4000 m."""
    res = 0.0025
    grid = raster.make_grid(BBOX, res)
    lat = BBOX[3] - (np.arange(grid.height) + 0.5) * res
    arr = (3000 + 1000 * (lat - BBOX[1]) / (BBOX[3] - BBOX[1]))[:, None] * np.ones((1, grid.width))
    path = settings.uploads_dir / "dem_prueba_geo.tif"
    path.parent.mkdir(parents=True, exist_ok=True)
    demlib.write_dem(path, arr.astype("float32"), grid)
    with SessionLocal() as db:
        src = db.query(Source).filter_by(name="DEM de prueba (geo)").first() or Source(name="DEM de prueba (geo)", kind="archivo")
        db.add(src)
        db.flush()
        rec = DataRecord(source_id=src.id, data_type="raster_dem", title="DEM de prueba", bbox=BBOX, file_path=path.name,
                         is_simulated=False, provenance="plano inclinado sintético de prueba")
        db.add(rec)
        db.commit()
        rid = rec.id
    yield rid
    with SessionLocal() as db:
        db.query(DataRecord).filter_by(id=rid).delete()
        db.commit()


def test_point_inside_a_loaded_dem_gets_real_elevation_and_slope(client, analyst_h, dem_record):
    r = client.post(AGENT, headers=analyst_h, json={"message": "analiza la ubicación latitud -9.55 longitud -77.55"}).json()
    assert "WGS84" in r["reply"] and "DEM de prueba" in r["reply"] and "No hay capa de ríos" in r["reply"]
    hit = gt.dem_at(SessionLocal(), -9.55, -77.55)[0]
    # el punto está en el borde de dos celdas de 0,0025° (≈ ±12,5 m de altura en este plano): el valor es el de su celda
    assert 3487 <= hit["elevacion_m"] <= 3513 and 4.0 <= hit["pendiente_deg"] <= 6.5 and hit["celda_m"] > 100
    assert r["contexto"]["territorio"]["lat"] == -9.55 and r["contexto"]["territorio"]["dem"] == dem_record


def test_context_remembers_the_territory_for_the_next_question(client, analyst_h, dem_record):
    first = client.post(AGENT, headers=analyst_h, json={"message": "analiza la ubicación latitud -9.55 longitud -77.55"}).json()
    again = client.post(AGENT, headers=analyst_h, json={"message": "dame las coordenadas de este punto", "conversation_id": first["conversation_id"]}).json()
    assert "latitud -9.55" in again["reply"] and "DEM de prueba" in again["reply"]


def test_point_outside_any_dem_says_so(client, analyst_h, dem_record):
    r = client.post(AGENT, headers=analyst_h, json={"message": "analiza la ubicación latitud -12.04 longitud -77.03"}).json()["reply"]
    assert "No hay ningún DEM cargado que cubra este punto" in r and "altitud" in r


def test_territory_data_lists_what_is_loaded(client, analyst_h, dem_record):
    r = client.post(AGENT, headers=analyst_h, json={"message": "qué datos territoriales tenemos"}).json()["reply"]
    assert "DEM cargados" in r and "DEM de prueba" in r
