"""NEUROVISION consolidado: atributos → NEURODATA (CSV validado) y motores de detección honestos."""
from __future__ import annotations

import cv2
import numpy as np


def _png(img) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def test_engines_report_real_availability(client, reader_h):
    e = {m["clave"]: m for m in client.get("/api/neurovision/engines", headers=reader_h).json()["motores"]}
    assert e["opencv_regiones"]["instalado"] and e["opencv_regiones"]["operativo"]
    assert "AGPL" in e["ultralytics"]["licencia"] and e["ultralytics"]["operativo"] is False   # nunca operativo sin modelo


def test_export_features_goes_through_neurodata_validation(client, analyst_h, reader_h):
    img = np.full((300, 400, 3), 90, np.uint8)
    cv2.rectangle(img, (50, 50), (200, 200), (40, 200, 40), -1)
    rec = client.post("/api/neurodata/upload", headers=analyst_h, data={"source_name": "Fotos de prueba", "is_simulated": "true"},
                      files={"file": ("foto.png", _png(img))}).json()
    r = client.post("/api/neurovision/analyze", headers=analyst_h, json={"record_id": rec["id"], "operation": "canny", "params": None})
    assert r.status_code == 201, r.text
    assert client.post("/api/neurovision/export-features", headers=reader_h).status_code == 403
    out = client.post("/api/neurovision/export-features", headers=analyst_h).json()
    assert "simulado" in out, out
    assert out["simulado"] is True and len(out["sha256"]) == 64          # hereda la marca de simulado
    ds = client.get(f"/api/neurodata/records/{out['id']}", headers=analyst_h).json()
    assert ds["data_type"] == "csv" and ds["validation_status"] == "valido" and "registro_id" in ds["provenance"]


def test_agent_vision_tools(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "¿qué motores de visión hay?"}).json()
    assert r["pasos"][0]["herramienta"] == "vision_estado" and "OpenCV" in r["reply"]
    x = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "exporta los atributos de visión"}).json()
    assert x["estado"] == "WAITING_CONFIRMATION"
