"""NEUROVISION · consolidación con NEURODATA y el Training Core.

1) export_features: convierte los resultados de NEUROVISION (atributos deterministas de OpenCV) en un CSV que entra
   a NEURODATA por el MISMO flujo de validación que una carga normal; así el dominio «vision» del Training Core
   entrena sobre atributos tabulares. La procedencia queda registrada y se hereda la marca de simulado.
2) detector_engines: interfaz de detectores DESACOPLADA del frontend y de NEUROCORE. Informa qué motores están
   realmente instalados; no descarga modelos ni afirma capacidades que no existen.
"""
from __future__ import annotations

import csv
import importlib.util
import io
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import DataRecord, User
from app.neurodata.service import store_file
from app.neurodata.validators import validate_file

COLUMNS = ["registro_id", "operacion", "regiones", "ancho_px", "alto_px", "media_r", "media_g", "media_b",
           "desv_r", "desv_g", "desv_b", "densidad_bordes_pct", "nitidez_laplaciano", "latitud", "longitud", "simulado"]


def _row(r: DataRecord) -> dict | None:
    ex = r.extra or {}
    f = ex.get("features") or {}
    if not isinstance(f, dict) or "densidad_bordes_pct" not in f:
        return None
    m, d = (f.get("media_rgb") or [None] * 3), (f.get("desv_rgb") or [None] * 3)
    return {"registro_id": r.id, "operacion": ex.get("operation", ""), "regiones": ex.get("regions_total", ""),
            "ancho_px": f.get("ancho_px"), "alto_px": f.get("alto_px"), "media_r": m[0], "media_g": m[1], "media_b": m[2],
            "desv_r": d[0], "desv_g": d[1], "desv_b": d[2], "densidad_bordes_pct": f.get("densidad_bordes_pct"),
            "nitidez_laplaciano": f.get("nitidez_laplaciano"), "latitud": r.latitude if r.latitude is not None else "",
            "longitud": r.longitude if r.longitude is not None else "", "simulado": int(r.is_simulated)}


class ExportError(ValueError):
    pass


def export_features(db: Session, user: User) -> DataRecord:
    results = db.scalars(select(DataRecord).where(DataRecord.data_type == "imagen_procesada")
                         .order_by(DataRecord.received_at)).all()
    rows = [x for x in (_row(r) for r in results) if x]
    if not rows:
        raise ExportError("No hay resultados de NEUROVISION con atributos para exportar. Analice imágenes primero.")
    simulated = any(r["simulado"] for r in rows)
    cols = list(COLUMNS)
    if not all(r["latitud"] != "" and r["longitud"] != "" for r in rows):
        # NEURODATA rechaza coordenadas vacías: se incluyen solo si TODAS las imágenes están georreferenciadas
        cols = [c for c in cols if c not in ("latitud", "longitud")]
        rows = [{k: v for k, v in r.items() if k in cols} for r in rows]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    raw = buf.getvalue().encode("utf-8")
    result = validate_file(".csv", raw, settings.max_csv_rows)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
    return store_file(db, raw=raw, extension=".csv", original_name=f"neurovision_atributos_{stamp[:10]}.csv", result=result,
                      source_name="NEUROVISION (OpenCV)", source_license="Derivado de los registros originales; hereda su licencia",
                      title=f"Atributos NEUROVISION ({len(rows)} imágenes, {stamp})", observed_at=None, is_simulated=simulated,
                      provenance=f"Exportado de {len(rows)} resultados de NEUROVISION (atributos deterministas de OpenCV). "
                                 "Registros de origen en la columna registro_id. Sin etiquetas: añada la columna objetivo "
                                 "(p. ej. revisión humana) antes de entrenar.",
                      user_id=user.id, module_key="neurovision")


# ───────────── Motores de detección (interfaz desacoplada) ─────────────
ENGINES = [
    {"clave": "opencv_regiones", "nombre": "Regiones OpenCV (Otsu/Canny)", "modulo": "cv2", "licencia": "Apache-2.0",
     "capacidad": "Propuestas de regiones sin clase (determinista). Ya operativo en NEUROVISION.", "requiere_modelo": False},
    {"clave": "onnxruntime", "nombre": "ONNX Runtime (CPU)", "modulo": "onnxruntime", "licencia": "MIT",
     "capacidad": "Ejecutaría un modelo de detección exportado a ONNX. Falta elegir un modelo con licencia compatible y datos.",
     "requiere_modelo": True},
    {"clave": "ultralytics", "nombre": "Ultralytics YOLO", "modulo": "ultralytics", "licencia": "AGPL-3.0 (o licencia comercial)",
     "capacidad": "Detección/segmentación. AGPL-3.0 obliga a publicar el código de un servicio en red que lo use: "
                  "no se adopta sin decisión explícita del responsable del proyecto.", "requiere_modelo": True},
]


def detector_engines() -> dict:
    out = []
    for e in ENGINES:
        installed = importlib.util.find_spec(e["modulo"]) is not None
        out.append({**{k: v for k, v in e.items() if k != "modulo"}, "instalado": installed,
                    "operativo": installed and not e["requiere_modelo"]})
    return {"motores": out, "nota": "No se descargan modelos ni dependencias pesadas sin autorización. Un detector "
                                    "entrenado requiere imágenes anotadas, licencias revisadas y validación."}
