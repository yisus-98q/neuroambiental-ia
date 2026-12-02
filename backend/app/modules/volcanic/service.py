"""NEURO VOLCANO · orquestación del escenario de lahares (LAHARZ) sobre DEM de NEURODATA.

- Volúmenes, H/L y umbral de cauce son parámetros EXPLÍCITOS del usuario; el preset es ilustrativo (SUPUESTO
  EXPERIMENTAL) y debe contrastarse con el mapa oficial de peligros del volcán (INGEMMET).
- Ejecución como Run(run_type="escenario_lahar"): NEURO PREDICTION lo cataloga como SIMULACIÓN.
- Exposición: área construida (ESA WorldCover clase 50) dentro de cada zona, si se indica un recorte de WorldCover.
"""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.audit import audit
from app.core.config import settings
from app.models import DataRecord, Run, User
from app.models.common import utcnow
from app.modules.neuro3d import dem as demlib
from app.modules.simulator.params import canonical_sha256
from app.modules.volcanic import laharz
from app.neurodata.service import absolute_path

RUN_TYPE = "escenario_lahar"
MODULE = "volcanic"
VERSION = "laharz-1.0.0"
VOLCANOES = {
    "misti": {"nombre": "Misti", "lon": -71.409, "lat": -16.294, "region": "Arequipa",
              "fuente_coordenadas": "Posición aproximada del cráter según el Global Volcanism Program (Smithsonian); "
                                    "la cumbre se localiza en el propio DEM (celda más alta en 1,5 km)."},
}
WC_BUILT = 50
MAX_WINDOW_DEG = 0.35
LIMITATIONS = [
    "Método semiempírico (regresión de 27 lahares en 9 volcanes): A y B tienen una dispersión de aproximadamente un "
    "orden de magnitud. No es un modelo físico del flujo.",
    "No da velocidades, profundidades fiables, tiempos de llegada ni probabilidades de ocurrencia.",
    "Volúmenes, H/L y umbral de cauce son SUPUESTOS: deben contrastarse con el mapa oficial de peligros del volcán "
    "(INGEMMET) y con depósitos de lahares históricos.",
    "DEM GLO-30 (≈30 m): cauces estrechos, puentes, canales y defensas urbanas no se resuelven; en la ciudad la "
    "trayectoria puede diferir de la real.",
    "Si un trayecto llega al borde de la ventana antes de completar el área B, la zona continuaría más allá (no se calcula): amplíe la ventana o interprete la zona como truncada.",
    "Exposición = área construida (WorldCover 2021, 10 m) dentro de la zona; no es daño ni riesgo.",
]


class NotFound(LookupError):
    pass


class LaharError(ValueError):
    pass


def preset() -> dict:
    lit = "SUPUESTO EXPERIMENTAL: valor ilustrativo; contrastar con el mapa de peligros oficial del volcán (INGEMMET)"
    return {
        "volcanes": VOLCANOES,
        "volumenes_m3": {"valor": [1e5, 1e6, 1e7], "unidad": "m3", "fuente": lit + ". Tres órdenes de magnitud para "
                         "comparar escenarios pequeño, mediano y grande."},
        "h_l": {"valor": 0.3, "unidad": "adimensional", "fuente": lit + ". Pendiente del cono de energía que delimita "
                "la zona proximal (inicio de los lahares)."},
        "area_min_cauce_km2": {"valor": 2.0, "unidad": "km2", "fuente": "Supuesto: solo cauces principales "
                               "(área drenada ≥ 2 km²) inician lahares."},
        "coeficientes": {"A": laharz.COEF_A, "B": laharz.COEF_B, "referencia": laharz.REFERENCE},
        "ventana_misti": [-71.60, -16.47, -71.31, -16.20],
    }


def _read_window(path: Path, bbox: list[float]) -> tuple[np.ndarray, list[float], float, float, float, float]:
    with rasterio.open(path) as src:
        win = from_bounds(*bbox, transform=src.transform).round_offsets().round_lengths()
        z = src.read(1, window=win).astype("float64")
        t = src.window_transform(win)
        nodata = src.nodata
    if nodata is not None:
        z[z == nodata] = np.nan
    z[z <= demlib.DEM_NODATA + 1] = np.nan
    h, w = z.shape
    west, north, dlon, dlat = t.c, t.f, t.a, abs(t.e)
    real = [west, north - h * dlat, west + w * dlon, north]
    lat_c = north - h * dlat / 2
    dx = dlon * demlib.M_PER_DEG_LON * math.cos(math.radians(lat_c))
    dy = dlat * demlib.M_PER_DEG_LAT
    return z, real, dlon, dlat, dx, dy


def _built_fraction(wc_path: Path, bbox: list[float], shape: tuple[int, int]) -> np.ndarray:
    """Fracción de área construida (clase 50) por celda del DEM (agregando los píxeles de 10 m)."""
    with rasterio.open(wc_path) as src:
        win = from_bounds(*bbox, transform=src.transform)
        data = src.read(1, window=win, out_shape=(shape[0] * 3, shape[1] * 3), boundless=True, fill_value=0,
                        resampling=Resampling.nearest)
    return (data == WC_BUILT).reshape(shape[0], 3, shape[1], 3).mean(axis=(1, 3))


def run_lahar(db: Session, user: User, *, dem_record_id: str, volcano: str, bbox: list[float], volumes: list[float],
              hl: float, min_area_km2: float, starts: list[dict] | None, worldcover_record_id: str | None) -> dict:
    if volcano not in VOLCANOES:
        raise LaharError(f"Volcán desconocido: {volcano}.")
    vols = sorted(float(v) for v in volumes)
    if not vols or len(vols) > 5 or any(not (1e3 <= v <= 1e9) for v in vols):
        raise LaharError("Indique de 1 a 5 volúmenes entre 1e3 y 1e9 m³.")
    if not (0.05 <= hl <= 0.6):
        raise LaharError("H/L debe estar entre 0,05 y 0,6.")
    if not (0.1 <= min_area_km2 <= 50):
        raise LaharError("El área mínima de cauce debe estar entre 0,1 y 50 km².")
    if bbox[2] - bbox[0] > MAX_WINDOW_DEG or bbox[3] - bbox[1] > MAX_WINDOW_DEG or bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
        raise LaharError(f"Ventana inválida (máximo {MAX_WINDOW_DEG}° por lado).")
    rec = db.get(DataRecord, dem_record_id)
    if rec is None or rec.data_type != "raster_dem" or not absolute_path(rec).is_file():
        raise NotFound("DEM no encontrado en NEURODATA.")
    v = VOLCANOES[volcano]
    if not (bbox[0] < v["lon"] < bbox[2] and bbox[1] < v["lat"] < bbox[3]):
        raise LaharError("La ventana debe contener la cumbre del volcán.")
    wc = db.get(DataRecord, worldcover_record_id) if worldcover_record_id else None
    if worldcover_record_id and (wc is None or (wc.extra or {}).get("kind") != "cobertura_worldcover"):
        raise LaharError("El registro de WorldCover indicado no existe.")
    params = {"dem": rec.id, "volcan": volcano, "bbox": bbox, "volumenes_m3": vols, "h_l": hl,
              "area_min_cauce_km2": min_area_km2, "inicios": starts or "auto", "worldcover": worldcover_record_id,
              "coeficientes": {"A": laharz.COEF_A, "B": laharz.COEF_B}, "metodo": "LAHARZ", "version": VERSION}
    px = ((bbox[2] - bbox[0]) / 0.0003125) * ((bbox[3] - bbox[1]) / 0.0003125)
    with jobs.exclusive("lahar", 80 + px * 260 / 1e6):
        run = Run(run_type=RUN_TYPE, module_key=MODULE, status="en_proceso",
                  parameters={**params, "record_id": rec.id, "lon": v["lon"], "lat": v["lat"]})
        db.add(run)
        db.commit()
        try:
            with jobs.resources() as res:
                jobs.set_progress(0.02, "leyendo DEM")
                z, real, dlon, dlat, dx, dy = _read_window(absolute_path(rec), bbox)
                if np.isnan(z).mean() > 0.05:
                    raise LaharError("La ventana tiene más de un 5 % de celdas sin dato.")
                z = np.where(np.isfinite(z), z, np.nanmin(z))
                h, w = z.shape
                jobs.set_progress(0.1, "hidrología (relleno, D8, acumulación)")
                jobs.check_cancel()
                recv, acc = laharz.hydrology(z, dx, dy)
                jobs.check_cancel()
                r0 = int((real[3] - v["lat"]) / dlat)
                c0 = int((v["lon"] - real[0]) / dlon)
                summit = laharz.summit_cell(z, r0, c0, int(1500 / dx))
                cone = laharz.energy_cone(z, summit, hl, dx, dy)
                cell_km2 = dx * dy / 1e6
                if starts:
                    st_cells = [_snap(acc, cell_km2, min_area_km2, int((real[3] - s["lat"]) / dlat),
                                      int((s["lon"] - real[0]) / dlon), int(500 / dx)) for s in starts]
                else:
                    st_cells = laharz.auto_starts(acc, recv, cone, cell_km2, min_area_km2)
                if not st_cells:
                    raise LaharError("No hay cauces que salgan de la zona proximal con ese umbral.")
                cls = np.full(h * w, -1, dtype=np.int8)       # índice del menor volumen que alcanza la celda
                per_start = []
                total = len(vols) * len(st_cells)
                k = 0
                for vi in range(len(vols) - 1, -1, -1):       # de mayor a menor: el menor sobrescribe
                    for si, sc in enumerate(st_cells):
                        out = laharz.inundate(z, recv, sc, vols[vi], dx, dy, check_cancel=jobs.check_cancel)
                        idx = np.fromiter(out["celdas"], dtype=np.int64)
                        cls[idx] = vi
                        per_start.append({"inicio": si, "volumen_m3": vols[vi], "area_km2": round(out["area_inundada_m2"] / 1e6, 3),
                                          "longitud_cauce_km": round(out["longitud_cauce_m"] / 1000, 2), "fin": out["fin"],
                                          "A_m2": round(out["A_m2"], 1), "B_km2": round(out["B_m2"] / 1e6, 3)})
                        k += 1
                        jobs.set_progress(0.2 + 0.7 * k / total, "zonas de inundación")
                cls2 = cls.reshape(h, w)
                built = _built_fraction(absolute_path(wc), real, (h, w)) if wc else None
                cells, zones = [], []
                rows, cols_ = np.nonzero(cls2 >= 0)
                for rr, cc in zip(rows, cols_):
                    vi = int(cls2[rr, cc])
                    cells.append({"lon": round(real[0] + (cc + 0.5) * dlon, 6), "lat": round(real[3] - (rr + 0.5) * dlat, 6),
                                  "clase": vi, "volumen_m3": vols[vi], "log10_volumen": round(math.log10(vols[vi]), 2),
                                  "construido": round(float(built[rr, cc]), 2) if built is not None else None})
                for vi, vol in enumerate(vols):
                    m = (cls2 >= 0) & (cls2 <= vi)
                    zones.append({"volumen_m3": vol, "celdas": int(m.sum()), "area_km2": round(float(m.sum()) * cell_km2, 3),
                                  "area_construida_km2": round(float(built[m].sum()) * cell_km2, 3) if built is not None else None})
                start_pts = [{"id": i, "lon": round(real[0] + (c + 0.5) * dlon, 6), "lat": round(real[3] - (r + 0.5) * dlat, 6),
                              "elevacion_m": round(float(z[r, c]), 1),
                              "area_drenada_km2": round(float(acc[r, c]) * cell_km2, 2)} for i, (r, c) in enumerate(st_cells)]
            state = {"estado_cientifico": "ESCENARIO HIPOTÉTICO",
                     "etiquetas": ["ESCENARIO NO CALIBRADO", "SUPUESTO EXPERIMENTAL", "MÉTODO SEMIEMPÍRICO (LAHARZ)"],
                     "aviso": "Zonas que inundaría un lahar del volumen SUPUESTO según una regresión empírica. No predice "
                              "erupciones ni lahares, ni su probabilidad."}
            result = {"run_id": run.id, "fecha": utcnow().isoformat(), "version": VERSION, "volcan": v,
                      "cumbre": {"lon": round(real[0] + (summit[1] + 0.5) * dlon, 6),
                                 "lat": round(real[3] - (summit[0] + 0.5) * dlat, 6), "elevacion_m": round(float(z[summit]), 1)},
                      "parametros": params, "cientifico": state, "inicios": start_pts, "por_inicio": per_start,
                      "zonas": zonas_sorted(zones), "celdas": cells, "resolucion_celda_m": [round(dx, 2), round(dy, 2)],
                      "celda_deg": [dlon, dlat], "ventana": real,
                      "datos": {"dem": {"id": rec.id, "titulo": rec.title, "sha256": rec.sha256,
                                        "fuente": rec.source.name if rec.source else None},
                                "worldcover": {"id": wc.id, "titulo": wc.title, "sha256": wc.sha256,
                                               "licencia": (wc.extra or {}).get("licencia")} if wc else None},
                      "referencia": laharz.REFERENCE, "limitaciones": LIMITATIONS, "recursos": res}
            result["sha256_resultado"] = canonical_sha256({"celdas": cells, "inicios": start_pts})
            now = datetime.now(UTC)
            rel = Path("volcanic") / f"{now:%Y}" / f"{now:%m}" / f"{run.id}.json"
            path = settings.uploads_dir / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result, ensure_ascii=False, default=str), encoding="utf-8")
            summary = {"archivo": rel.as_posix(), "sha256_resultado": result["sha256_resultado"], **state,
                       "disclaimer": state["aviso"], "zonas": result["zonas"], "inicios": len(start_pts), "recursos": res}
            run.status, run.finished_at, run.result_summary = "ok", utcnow(), summary
            audit(db, "lahar_escenario", user_id=user.id, target_type="run", target_id=run.id,
                  details={"volcan": volcano, "volumenes": vols, "inicios": len(start_pts)}, commit=False)
            db.commit()
            return {"run_id": run.id, **summary}
        except jobs.Cancelled:
            db.rollback()
            run = db.get(Run, run.id)
            run.status, run.finished_at, run.result_summary = "cancelado", utcnow(), {"error": "Cancelado por el usuario."}
            db.commit()
            raise
        except Exception as exc:
            db.rollback()
            run = db.get(Run, run.id)
            run.status, run.finished_at, run.result_summary = "error", utcnow(), {"error": str(exc)[:500]}
            db.commit()
            raise


def zonas_sorted(z: list[dict]) -> list[dict]:
    return sorted(z, key=lambda d: d["volumen_m3"])


def _snap(acc: np.ndarray, cell_km2: float, min_area: float, r: int, c: int, rad: int) -> tuple[int, int]:
    """Lleva un inicio manual a la celda de cauce más cercana (área drenada ≥ umbral) en un radio de 500 m."""
    h, w = acc.shape
    if not (0 <= r < h and 0 <= c < w):
        raise LaharError("Un punto de inicio está fuera de la ventana.")
    best, bd = None, None
    for rr in range(max(0, r - rad), min(h, r + rad + 1)):
        for cc in range(max(0, c - rad), min(w, c + rad + 1)):
            if acc[rr, cc] * cell_km2 >= min_area:
                d = (rr - r) ** 2 + (cc - c) ** 2
                if bd is None or d < bd:
                    best, bd = (rr, cc), d
    if best is None:
        raise LaharError("No hay ningún cauce principal a menos de 500 m de un punto de inicio.")
    return best


def load(db: Session, run_id: str) -> dict:
    run = db.get(Run, run_id)
    if run is None or run.run_type != RUN_TYPE:
        raise NotFound("Escenario de lahar no encontrado.")
    if run.status != "ok":
        return {"run_id": run.id, "estado": run.status, **(run.result_summary or {})}
    return json.loads((settings.uploads_dir / run.result_summary["archivo"]).read_text(encoding="utf-8"))


def list_runs(db: Session) -> list[dict]:
    rows = db.scalars(select(Run).where(Run.run_type == RUN_TYPE).order_by(Run.started_at.desc()).limit(50))
    return [{"id": r.id, "estado": r.status, "inicio": r.started_at, "parametros": r.parameters,
             **{k: (r.result_summary or {}).get(k) for k in ("estado_cientifico", "zonas", "error")}} for r in rows]


def status(db: Session) -> dict:
    n = db.scalar(select(func.count()).where(Run.run_type == RUN_TYPE, Run.status == "ok")) or 0
    return {"version": VERSION, "escenarios_ok": n, "volcanes": list(VOLCANOES), "trabajo_en_curso": jobs.current()}
