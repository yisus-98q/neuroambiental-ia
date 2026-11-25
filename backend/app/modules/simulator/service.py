"""NEURO 3D SIMULATOR · orquestación (fases 3–8): terreno, obstáculos, NEURO_SCENARIO_MANAGER, ejecución con el
sistema de trabajos existente (un trabajo pesado a la vez, memoria, cancelación), registro en NEURODATA / Run /
NEURO PREDICTION e informes.

- Entradas: SIEMPRE registros del catálogo (DataRecord del DEM y de obstáculos), con SHA-256, CRS, resolución y
  linaje en los parámetros de la ejecución. Los archivos originales no se modifican ni se copian.
- Ejecución: `Run(run_type="escenario_rockfall", module_key="simulator")`; el ledger de NEURO PREDICTION lo
  clasifica como SIMULACIÓN con su estado científico. Nunca como predicción.
- Resultados: un JSON por ejecución en uploads/simulator/AAAA/MM/ con su SHA-256 (no es un dataset nuevo).
"""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import hardware, jobs
from app.core.audit import audit
from app.core.config import settings
from app.models import DataRecord, Report, Run, User
from app.models.common import new_id, utcnow
from app.models.simulator import SimScenario
from app.modules.simulator import impact, obstacles, params as P, rockfall, terrain
from app.modules.simulator.descriptor import DESCRIPTOR
from app.neurodata.service import absolute_path, get_or_create_source

RUN_TYPE = "escenario_rockfall"
MODULE = "simulator"
MAX_TRAJ = {"ligero": 200, "estandar": 1000, "potente": 5000}
KINDS = {"A": "Terreno sin obstáculos incorporados",
         "B": "Terreno con vegetación representada",
         "C": "Terreno con construcciones y muros representados",
         "D": "Terreno con barreras de protección hipotéticas"}
LIMITATIONS = [
    "Modelo de masa concentrada: sin rotación, sin forma en el contacto y sin fragmentación del bloque.",
    "Los obstáculos (árboles, viviendas, muros, barreras) NO intervienen en la física: solo se visualizan y se usan "
    "para medir exposición.",
    "Con el DEM GLO-30 (≈30 m) los escarpes, canales y bermas de pocos metros no se resuelven: las trayectorias "
    "siguen la pendiente media del DEM.",
    "Coeficientes de contacto sin calibración local: los resultados dependen fuertemente de ellos.",
    "La frecuencia de paso no es una probabilidad; no hay modelo de frecuencia de desprendimientos.",
    "Exposición ≠ impacto ≠ vulnerabilidad ≠ riesgo: no se estima daño ni riesgo.",
]


class NotFound(LookupError):
    pass


class SimError(ValueError):
    pass


# ---------------------------------------------------------------- utilidades
def _dem(db: Session, record_id: str) -> DataRecord:
    rec = db.get(DataRecord, record_id)
    if rec is None or rec.data_type != "raster_dem":
        raise NotFound("Terreno (DEM) no encontrado en NEURODATA.")
    if not absolute_path(rec).is_file():
        raise NotFound("El archivo del DEM ya no está en el disco.")
    return rec


def _lineage(rec: DataRecord, meta: dict | None = None) -> dict:
    ex = rec.extra or {}
    return {"data_record": rec.id, "tipo": rec.data_type, "titulo": rec.title, "sha256": rec.sha256,
            "fuente": rec.source.name if rec.source else None, "licencia": rec.source.license if rec.source else None,
            "fecha_recepcion": rec.received_at.isoformat() if rec.received_at else None,
            "procedencia": (rec.provenance or "")[:400], "crs": (meta or {}).get("crs") or ex.get("crs") or "EPSG:4326",
            "resolucion": (meta or {}).get("res_m") or (ex.get("grid") or {}).get("res"),
            "version": ex.get("version") or ex.get("download", {}).get("version") or "según fecha de descarga"}


def _profile_limit() -> tuple[str, int]:
    name = hardware.detect_profile().name
    return name, MAX_TRAJ.get(name, 200)


# ---------------------------------------------------------------- Fase 3: terreno
def terrain_check(db: Session, record_id: str, lon: float, lat: float, half_size_m: float) -> dict:
    rec = _dem(db, record_id)
    surf, meta = terrain.read_window(absolute_path(rec), lon, lat, half_size_m)
    check = terrain.validate_dem(surf, meta, rec.sha256, rec.provenance, lon, lat)
    props = terrain.point_properties(surf, lon, lat) if check["apto"] else None
    return {"dem": _lineage(rec, meta), "ventana": meta, "validacion": check, "propiedades": props}


# ---------------------------------------------------------------- Fase 4: obstáculos
def obstacle_estimate(bbox: list[float], sources: list[str]) -> dict:
    bbox = obstacles.check_bbox(bbox)
    out: dict = {"bbox": bbox, "fuentes": {}}
    if "osm" in sources:
        out["fuentes"]["osm"] = obstacles.osm_count(bbox)
    if "worldcover" in sources:
        out["fuentes"]["worldcover"] = obstacles.worldcover_estimate(bbox)
    total = (out["fuentes"].get("osm", {}).get("bytes_estimados", 0)
             + out["fuentes"].get("worldcover", {}).get("bytes_estimados_max", 0))
    out["total_mb_estimado"] = round(total / 2**20, 2)
    out["limite_mb"] = obstacles.MAX_DOWNLOAD_MB
    return out


def _store_file(rel: Path, data: bytes) -> Path:
    path = settings.uploads_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def download_obstacles(db: Session, user: User | None, bbox: list[float], sources: list[str],
                       confirmed_mb: float) -> list[DataRecord]:
    """Descarga por recorte. Exige que el usuario haya visto la estimación (`confirmed_mb` ≥ estimación)."""
    est = obstacle_estimate(bbox, sources)
    if est["total_mb_estimado"] > obstacles.MAX_DOWNLOAD_MB:
        raise SimError(f"La descarga estimada ({est['total_mb_estimado']} MB) supera el límite de "
                       f"{obstacles.MAX_DOWNLOAD_MB} MB: reduzca el recorte.")
    if confirmed_mb + 1e-9 < est["total_mb_estimado"]:
        raise SimError(f"Confirme primero el tamaño estimado ({est['total_mb_estimado']} MB).")
    bbox = est["bbox"]
    records = []
    now = utcnow()
    with jobs.exclusive("obstaculos", 120):
        if "osm" in sources:
            fc = obstacles.fetch_osm(bbox)
            rid = new_id()
            raw = json.dumps(fc, ensure_ascii=False).encode("utf-8")
            rel = Path("obstacles") / f"{now:%Y}" / f"{now:%m}" / f"{rid}_osm.geojson"
            path = _store_file(rel, raw)
            kinds: dict[str, int] = {}
            for f in fc["features"]:
                kinds[f["properties"]["tipo"]] = kinds.get(f["properties"]["tipo"], 0) + 1
            src = get_or_create_source(db, "OpenStreetMap (Overpass API)", "cartografia_colaborativa",
                                       obstacles.OSM_LICENSE, "https://www.openstreetmap.org/copyright")
            rec = DataRecord(id=rid, source_id=src.id, data_type="geojson", bbox=bbox, file_format="application/geo+json",
                             title=f"Obstáculos OSM [{bbox[0]:.3f}, {bbox[1]:.3f}, {bbox[2]:.3f}, {bbox[3]:.3f}]",
                             validation_status="valido", quality="media", is_simulated=False,
                             provenance=f"Consulta Overpass por recorte ({fc['metadatos']['fecha_base_osm']}). "
                                        f"{obstacles.OSM_ATTRIBUTION}.",
                             file_path=rel.as_posix(), file_size=path.stat().st_size,
                             sha256=obstacles.sha256_file(path), created_by=getattr(user, "id", None),
                             extra={"kind": "obstaculos_osm", "por_tipo": kinds, "crs": "EPSG:4326",
                                    "atribucion": obstacles.OSM_ATTRIBUTION, "licencia": obstacles.OSM_LICENSE,
                                    "consulta": fc["metadatos"]["consulta"],
                                    "fecha_base_osm": fc["metadatos"]["fecha_base_osm"],
                                    "efecto_fisico": False})
            db.add(rec)
            records.append(rec)
        if "worldcover" in sources:
            rid = new_id()
            rel = Path("obstacles") / f"{now:%Y}" / f"{now:%m}" / f"{rid}_worldcover.tif"
            path = settings.uploads_dir / rel
            info = obstacles.fetch_worldcover(bbox, path)
            src = get_or_create_source(db, "ESA WorldCover 10 m v200 (AWS Open Data)", "satelite",
                                       obstacles.WC_LICENSE, "https://esa-worldcover.org")
            rec = DataRecord(id=rid, source_id=src.id, data_type="raster_cobertura", bbox=bbox, file_format="image/tiff",
                             title=f"WorldCover 2021 [{bbox[0]:.3f}, {bbox[1]:.3f}, {bbox[2]:.3f}, {bbox[3]:.3f}]",
                             validation_status="valido", quality="media", is_simulated=False, unit="clase",
                             provenance=f"Recorte de la tesela {info['tesela']} (lectura por rangos HTTP, sin "
                                        f"remuestrear). {obstacles.WC_ATTRIBUTION}.",
                             file_path=rel.as_posix(), file_size=path.stat().st_size,
                             sha256=obstacles.sha256_file(path), created_by=getattr(user, "id", None),
                             extra={"kind": "cobertura_worldcover", "version": "v200 (2021)", "crs": info["crs"],
                                    "resolucion": "10 m (1/12000°)", "clases": info["clases"],
                                    "descarga": info["descarga"], "atribucion": obstacles.WC_ATTRIBUTION,
                                    "licencia": obstacles.WC_LICENSE, "efecto_fisico": False})
            db.add(rec)
            records.append(rec)
        db.flush()
        audit(db, "obstaculos_descarga", user_id=getattr(user, "id", None), target_type="data_record",
              target_id=",".join(r.id for r in records), details={"bbox": bbox, "fuentes": sources,
                                                                   "mb_estimados": est["total_mb_estimado"]},
              commit=False)
        db.commit()
    return records


def obstacle_records(db: Session) -> list[DataRecord]:
    q = (select(DataRecord).where(DataRecord.extra["kind"].as_string().in_(("obstaculos_osm", "cobertura_worldcover")))
         .order_by(DataRecord.received_at.desc()).limit(50))
    return list(db.scalars(q))


def _features(db: Session, record_ids: list[str], surf: terrain.Surface | None, view_bbox: list[float]) -> list[dict]:
    feats: list[dict] = []
    for rid in record_ids:
        rec = db.get(DataRecord, rid)
        if rec is None:
            raise NotFound(f"Registro de obstáculos {rid} no encontrado.")
        kind = (rec.extra or {}).get("kind")
        if kind == "obstaculos_osm":
            fc = json.loads(absolute_path(rec).read_text(encoding="utf-8"))
            for f in fc["features"]:
                if _intersects(f["geometry"], view_bbox):
                    f["properties"]["data_record"] = rec.id
                    feats.append(f)
        elif kind == "cobertura_worldcover":
            dlon = surf.dlon if surf else 1 / 3200
            dlat = surf.dlat if surf else 1 / 3200
            for f in obstacles.tree_cells(absolute_path(rec), view_bbox, dlon, dlat):
                f["properties"]["data_record"] = rec.id
                f["properties"]["area_m2_aprox"] = round(f["properties"]["fraccion_arborea"] * (
                    surf.dx * surf.dy if surf else 0), 1) or None
                feats.append(f)
        else:
            raise SimError(f"El registro {rid} no es una capa de obstáculos.")
    return feats


def _intersects(geom: dict, bbox: list[float]) -> bool:
    pts = list(impact._geom_points(geom, 1.0))
    return any(bbox[0] <= p[0] <= bbox[2] and bbox[1] <= p[1] <= bbox[3] for p in pts)


def obstacles_view(db: Session, record_ids: list[str], bbox: list[float], limit: int) -> dict:
    feats = _features(db, record_ids, None, bbox)
    by: dict[str, int] = {}
    for f in feats:
        by[f["properties"]["tipo"]] = by.get(f["properties"]["tipo"], 0) + 1
    return {"total": len(feats), "por_tipo": by, "features": feats[:limit], "recortado": len(feats) > limit,
            "nota": obstacles.NO_PHYSICS}


# ---------------------------------------------------------------- NEURO_SCENARIO_MANAGER
def _scenario_out(sc: SimScenario) -> dict:
    return {"id": sc.id, "nombre": sc.name, "familia": sc.family_id, "version": sc.version, "padre": sc.parent_id,
            "tipo_comparacion": sc.kind, "descripcion_tipo": KINDS.get(sc.kind or ""), "dem": sc.dem_record_id,
            "inicio": sc.start, "ventana_m": sc.window_half_m, "modo": sc.mode, "parametros": sc.parameters,
            "numericos": sc.numeric, "n_trayectorias": sc.n_trajectories, "semilla": sc.seed,
            "obstaculos": sc.obstacle_record_ids, "barreras": sc.barriers, "objetos_simulados": sc.simulated_objects,
            "sha256_parametros": sc.params_sha256, "cientifico": sc.scientific, "estado": sc.status,
            "ultima_ejecucion": sc.last_run_id, "creado": sc.created_at}


def _frozen(body: dict) -> dict:
    keys = ("dem_record_id", "start", "window_half_m", "mode", "parameters", "numeric", "n_trajectories", "seed",
            "obstacle_record_ids", "barriers", "simulated_objects")
    return {k: body.get(k) for k in keys}


def _validate_barriers(barriers: list[dict]) -> None:
    for b in barriers:
        c = b.get("coordinates")
        if (not isinstance(c, list) or len(c) < 2 or not all(isinstance(p, list) and len(p) == 2 for p in c)):
            raise SimError("Cada barrera hipotética necesita ≥ 2 vértices [lon, lat].")
        h = b.get("altura_m")
        if not isinstance(h, (int, float)) or not 0.5 <= h <= 20:
            raise SimError("La altura de una barrera hipotética debe estar entre 0,5 y 20 m.")


def create_scenario(db: Session, user: User, body: dict, parent: SimScenario | None = None) -> SimScenario:
    rec = _dem(db, body["dem_record_id"])
    prof, cap = _profile_limit()
    if body["n_trajectories"] > cap:
        raise SimError(f"El perfil «{prof}» permite hasta {cap} trayectorias por escenario.")
    v = P.validate(body.get("parameters"), body.get("numeric"), body["mode"])
    if not v["apto"]:
        raise SimError("Parámetros no aptos: " + "; ".join(
            f"{i['parametro']}: {i['detalle']}" for i in v["problemas"] if i["estado"] == "bloqueante"))
    _validate_barriers(body.get("barriers") or [])
    for rid in body.get("obstacle_record_ids") or []:
        r = db.get(DataRecord, rid)
        if r is None or (r.extra or {}).get("kind") not in ("obstaculos_osm", "cobertura_worldcover"):
            raise SimError(f"El registro {rid} no es una capa de obstáculos de NEURODATA.")
    body = {**body, "parameters": v["parametros"], "numeric": v["numericos"],
            "barriers": body.get("barriers") or [], "obstacle_record_ids": body.get("obstacle_record_ids") or [],
            "simulated_objects": body.get("simulated_objects") or []}
    sid = new_id()
    sc = SimScenario(id=sid, name=body["name"], family_id=parent.family_id if parent else sid,
                     version=(parent.version + 1) if parent else 1, parent_id=parent.id if parent else None,
                     kind=body.get("kind"), dem_record_id=rec.id, start=body["start"],
                     window_half_m=body["window_half_m"], mode=body["mode"], parameters=body["parameters"],
                     numeric=body["numeric"], n_trajectories=body["n_trajectories"], seed=body["seed"],
                     obstacle_record_ids=body["obstacle_record_ids"], barriers=body["barriers"],
                     simulated_objects=body["simulated_objects"], params_sha256=P.canonical_sha256(_frozen(body)),
                     scientific={"rellenados": v["rellenados"], "problemas": v["problemas"]}, status="borrador",
                     created_by=user.id)
    db.add(sc)
    db.flush()
    audit(db, "simulador_escenario_crear", user_id=user.id, target_type="sim_scenario", target_id=sc.id,
          details={"version": sc.version, "familia": sc.family_id, "sha256": sc.params_sha256}, commit=False)
    db.commit()
    return sc


def get_scenario(db: Session, sid: str) -> SimScenario:
    sc = db.get(SimScenario, sid)
    if sc is None:
        raise NotFound("Escenario no encontrado.")
    return sc


def list_scenarios(db: Session, limit: int = 100) -> list[dict]:
    rows = db.scalars(select(SimScenario).order_by(SimScenario.created_at.desc()).limit(limit))
    return [_scenario_out(s) for s in rows]


def duplicate(db: Session, user: User, sid: str, changes: dict) -> SimScenario:
    """Nueva VERSIÓN de la misma familia con los cambios indicados (el original no se toca)."""
    sc = get_scenario(db, sid)
    body = {"name": changes.get("name") or sc.name, "kind": changes.get("kind", sc.kind),
            "dem_record_id": sc.dem_record_id, "start": changes.get("start") or sc.start,
            "window_half_m": changes.get("window_half_m") or sc.window_half_m, "mode": changes.get("mode") or sc.mode,
            "parameters": changes.get("parameters") or sc.parameters, "numeric": changes.get("numeric") or sc.numeric,
            "n_trajectories": changes.get("n_trajectories") or sc.n_trajectories,
            "seed": changes.get("seed", sc.seed),
            "obstacle_record_ids": changes.get("obstacle_record_ids", sc.obstacle_record_ids),
            "barriers": changes.get("barriers", sc.barriers),
            "simulated_objects": changes.get("simulated_objects", sc.simulated_objects)}
    return create_scenario(db, user, body, parent=sc)


def history(db: Session, family_id: str) -> list[dict]:
    rows = db.scalars(select(SimScenario).where(SimScenario.family_id == family_id).order_by(SimScenario.version))
    out = []
    for s in rows:
        runs = db.scalars(select(Run).where(Run.run_type == RUN_TYPE, Run.parameters["scenario_id"].as_string() == s.id)
                          .order_by(Run.started_at.desc())).all()
        out.append({**_scenario_out(s), "ejecuciones": [{"id": r.id, "estado": r.status, "inicio": r.started_at,
                                                         "sha256_resultado": (r.result_summary or {}).get("sha256_resultado")}
                                                        for r in runs]})
    return out


# ---------------------------------------------------------------- ejecución
def _result_path(run_id: str) -> tuple[Path, Path]:
    now = datetime.now(UTC)
    rel = Path("simulator") / f"{now:%Y}" / f"{now:%m}" / f"{run_id}.json"
    return rel, settings.uploads_dir / rel


def _result_hash(trs_view: list[dict], analysis: dict) -> str:
    core = {"trayectorias": [[t["puntos"], t["motivo_fin"]] for t in trs_view],
            "celdas": analysis["celdas"], "acumulacion": analysis["acumulacion"]}
    return P.canonical_sha256(core)


def run_scenario(db: Session, user: User, sid: str) -> dict:
    sc = get_scenario(db, sid)
    rec = _dem(db, sc.dem_record_id)
    lon, lat = float(sc.start["lon"]), float(sc.start["lat"])
    v = P.validate(sc.parameters, sc.numeric, sc.mode)
    if not v["apto"]:
        raise SimError("El escenario tiene parámetros no aptos; cree una versión corregida.")
    win_px = (2 * sc.window_half_m / 25) ** 2
    estimate = 60 + win_px * 8 * 10 / 2**20 + sc.n_trajectories * 0.4
    with jobs.exclusive("rockfall", estimate):
        run = Run(run_type=RUN_TYPE, module_key=MODULE, status="en_proceso",
                  parameters={"scenario_id": sc.id, "version": sc.version, "record_id": rec.id, "lon": lon, "lat": lat,
                              "metodo": "lumped_mass", "motor": P.ENGINE_VERSION, "semilla": sc.seed,
                              "n_trayectorias": sc.n_trajectories, "sha256_parametros": sc.params_sha256})
        db.add(run)
        db.commit()
        try:
            with jobs.resources() as res:
                jobs.set_progress(0.0, "leyendo DEM")
                surf, meta = terrain.read_window(absolute_path(rec), lon, lat, sc.window_half_m)
                dem_check = terrain.validate_dem(surf, meta, rec.sha256, rec.provenance, lon, lat)
                if not dem_check["apto"]:
                    raise SimError("El DEM no es apto: " + "; ".join(
                        c["detalle"] for c in dem_check["comprobaciones"] if c["estado"] == "bloqueante"))
                state = P.scientific_state(v["parametros"], sc.mode, dem_check, bool(sc.barriers))
                vals = P.values(v["parametros"], v["numericos"])
                samples = impact.sample_parameters(vals, v["parametros"], sc.n_trajectories, sc.seed,
                                                   float(sc.start.get("radio_m", 0.0)))
                x0, y0 = surf.to_local(lon, lat)
                trs = impact.run_ensemble(surf, x0, y0, samples, check_cancel=jobs.check_cancel,
                                          progress=lambda f: jobs.set_progress(0.05 + 0.85 * f, "trayectorias"))
                jobs.set_progress(0.92, "análisis de alcance")
                analysis = impact.analyze(surf, trs, float(vals["gravedad_m_s2"]))
                feats = _features(db, sc.obstacle_record_ids, surf, meta["bbox_ventana"]) + list(sc.simulated_objects)
                exposed = impact.exposure(surf, analysis["celdas"], feats)
                barriers = impact.barrier_crossings(surf, trs, sc.barriers) if sc.barriers else []
                view = impact.trajectories_for_view(surf, trs)
                result_sha = _result_hash(view, analysis)
            lineage = {"dem": _lineage(rec, meta), "obstaculos": [_lineage(db.get(DataRecord, r))
                                                                 for r in sc.obstacle_record_ids]}
            trees_m2 = sum(1 for e in exposed if e["tipo"] == "cobertura_arborea")
            expo_by: dict[str, int] = {}
            for e in exposed:
                expo_by[e["tipo"] or "?"] = expo_by.get(e["tipo"] or "?", 0) + 1
            result = {
                "run_id": run.id, "escenario": _scenario_out(sc), "fecha": utcnow().isoformat(),
                "motor": P.ENGINE_VERSION, "semilla": sc.seed, "cientifico": state, "datos": lineage,
                "ventana": meta, "validacion_dem": dem_check, "parametros_usados": v["parametros"],
                "numericos_usados": v["numericos"],
                "rellenados_demostracion": (sc.scientific or {}).get("rellenados", []),
                "masa_kg_nominal": round(vals["masa_kg"], 2), "volumen_m3_nominal": round(vals["volumen_m3"], 4),
                "distribucion_parametros": impact.distribution(samples, v["parametros"], float(sc.start.get("radio_m", 0))),
                "analisis": analysis, "exposicion": {"elementos": exposed, "por_tipo": expo_by,
                                                     "celdas_arboreas_alcanzadas": trees_m2,
                                                     "nota": "Exposición geométrica: el elemento está en una celda "
                                                             "alcanzada por al menos una trayectoria simulada. No es daño "
                                                             "ni riesgo (no hay modelo de vulnerabilidad)."},
                "barreras_hipoteticas": barriers, "trayectorias": view, "limitaciones": LIMITATIONS,
                "incertidumbre": _uncertainty(analysis, dem_check), "recursos": res, "sha256_resultado": result_sha,
            }
            rel, path = _result_path(run.id)
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = json.dumps(result, ensure_ascii=False, default=str).encode("utf-8")
            path.write_bytes(raw)
            summary = {"escenario": sc.id, "version": sc.version, "archivo": rel.as_posix(),
                       "sha256_archivo": obstacles.sha256_file(path), "sha256_resultado": result_sha,
                       "estado_cientifico": state["estado_cientifico"], "etiquetas": state["etiquetas"],
                       "resumen": analysis["resumen"], "comprobaciones_fisicas": analysis["comprobaciones_fisicas"],
                       "exposicion_por_tipo": expo_by, "recursos": res, "disclaimer": state["aviso"]}
            run.status, run.finished_at, run.result_summary = "ok", utcnow(), summary
            sc.status, sc.last_run_id = "ejecutado", run.id
            sc.scientific = {**(sc.scientific or {}), **state}
            audit(db, "simulador_ejecutar", user_id=user.id, target_type="run", target_id=run.id,
                  details={"escenario": sc.id, "trayectorias": sc.n_trajectories, "semilla": sc.seed,
                           "sha256_resultado": result_sha}, commit=False)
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
            sc = db.get(SimScenario, sid)
            sc.status = "error"
            db.commit()
            raise


def _uncertainty(analysis: dict, dem_check: dict) -> list[str]:
    r = analysis["resumen"].get("alcance_horizontal_m") or {}
    out = [f"Dispersión del alcance entre trayectorias: P50 {r.get('p50')} m, P95 {r.get('p95')} m, máximo "
           f"{r.get('max')} m (refleja solo la variación de parámetros declarada, no toda la incertidumbre)."]
    out.append(f"Resolución del DEM ≈{dem_check['resolucion_m']} m: los contornos de alcance no son más precisos que "
               "una celda y heredan el error vertical del DEM.")
    out.append("Coeficientes de contacto sin calibrar: un cambio de ±0,1 en Rn o μr puede modificar el alcance de forma "
               "notable; use la comparación de escenarios para explorarlo.")
    return out


def load_result(db: Session, run_id: str) -> dict:
    run = db.get(Run, run_id)
    if run is None or run.run_type != RUN_TYPE:
        raise NotFound("Ejecución no encontrada.")
    if run.status != "ok":
        return {"run_id": run.id, "estado": run.status, **(run.result_summary or {})}
    path = settings.uploads_dir / run.result_summary["archivo"]
    if not path.is_file():
        raise NotFound("El archivo de resultados ya no está en el disco.")
    return json.loads(path.read_text(encoding="utf-8"))


def get_run(db: Session, run_id: str, max_trajectories: int) -> dict:
    res = load_result(db, run_id)
    if "trayectorias" in res:
        res["trayectorias_total"] = len(res["trayectorias"])
        res["trayectorias"] = res["trayectorias"][:max_trajectories]
    return res


def list_runs(db: Session, limit: int = 50) -> list[dict]:
    rows = db.scalars(select(Run).where(Run.run_type == RUN_TYPE).order_by(Run.started_at.desc()).limit(limit))
    return [{"id": r.id, "estado": r.status, "inicio": r.started_at, "fin": r.finished_at, "parametros": r.parameters,
             **{k: (r.result_summary or {}).get(k) for k in ("estado_cientifico", "etiquetas", "resumen", "error")}}
            for r in rows]


def reproduce(db: Session, user: User, run_id: str) -> dict:
    """Vuelve a ejecutar el escenario con la misma semilla y comprueba que el resultado es idéntico (SHA-256)."""
    orig = db.get(Run, run_id)
    if orig is None or orig.run_type != RUN_TYPE or orig.status != "ok":
        raise NotFound("Ejecución terminada no encontrada.")
    new = run_scenario(db, user, orig.parameters["scenario_id"])
    same = new["sha256_resultado"] == orig.result_summary["sha256_resultado"]
    audit(db, "simulador_reproducir", user_id=user.id, target_type="run", target_id=new["run_id"],
          details={"original": run_id, "identico": same})
    return {"original": run_id, "nueva": new["run_id"], "identico": same,
            "sha256_original": orig.result_summary["sha256_resultado"], "sha256_nueva": new["sha256_resultado"]}


# ---------------------------------------------------------------- Fase 7: comparación
def _flat(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        if isinstance(v, dict) and "valor" in v:
            out[key] = v.get("valor") if "rango" not in v else {"valor": v["valor"], "rango": v["rango"]}
        elif isinstance(v, dict):
            out.update(_flat(v, key + "."))
        else:
            out[key] = v
    return out


def compare(db: Session, run_a: str, run_b: str) -> dict:
    A, B = load_result(db, run_a), load_result(db, run_b)
    if "analisis" not in A or "analisis" not in B:
        raise SimError("Solo se comparan ejecuciones terminadas.")
    ea, eb = A["escenario"], B["escenario"]
    fa = _flat({"parametros": A["parametros_usados"], "numericos": A["numericos_usados"]})
    fb = _flat({"parametros": B["parametros_usados"], "numericos": B["numericos_usados"]})
    fa.update({"dem": ea["dem"], "inicio": ea["inicio"], "semilla": ea["semilla"], "n_trayectorias": ea["n_trayectorias"],
               "obstaculos": ea["obstaculos"], "barreras": ea["barreras"], "objetos_simulados": len(ea["objetos_simulados"])})
    fb.update({"dem": eb["dem"], "inicio": eb["inicio"], "semilla": eb["semilla"], "n_trayectorias": eb["n_trayectorias"],
               "obstaculos": eb["obstaculos"], "barreras": eb["barreras"], "objetos_simulados": len(eb["objetos_simulados"])})
    changed = {k: {"A": fa.get(k), "B": fb.get(k)} for k in sorted(set(fa) | set(fb)) if fa.get(k) != fb.get(k)}
    constant = sorted(k for k in set(fa) & set(fb) if fa[k] == fb[k])
    ra, rb = A["analisis"]["resumen"], B["analisis"]["resumen"]
    metrics = {}
    for k in ("alcance_horizontal_m", "velocidad_max_m_s", "energia_max_kj", "angulo_alcance_deg"):
        if ra.get(k) and rb.get(k):
            metrics[k] = {"A": ra[k], "B": rb[k], "diferencia_p95": round(rb[k]["p95"] - ra[k]["p95"], 3)}
    metrics["area_alcanzada_km2"] = {"A": ra["area_alcanzada_km2"], "B": rb["area_alcanzada_km2"]}
    physics_equal = A["sha256_resultado"] == B["sha256_resultado"]
    obstacles_only = set(changed) <= {"obstaculos", "barreras", "objetos_simulados"}
    explanation = []
    if physics_equal:
        explanation.append("Las trayectorias son IDÉNTICAS (mismo SHA-256): lo que cambió no interviene en la física "
                           "(los obstáculos y barreras no tienen modelo de interacción validado).")
    elif obstacles_only:
        explanation.append("Solo cambiaron obstáculos o barreras, pero el resultado difiere: revise la versión del motor.")
    else:
        explanation.append("Cambiaron parámetros que sí intervienen en la física: " + ", ".join(sorted(changed)) + ".")
    explanation.append("Una diferencia en el visor o en la exposición NO demuestra una mejora de seguridad.")
    return {"A": {"run": run_a, "escenario": ea["id"], "tipo": ea.get("tipo_comparacion"), "nombre": ea["nombre"],
                  "estado_cientifico": A["cientifico"]["estado_cientifico"], "etiquetas": A["cientifico"]["etiquetas"]},
            "B": {"run": run_b, "escenario": eb["id"], "tipo": eb.get("tipo_comparacion"), "nombre": eb["nombre"],
                  "estado_cientifico": B["cientifico"]["estado_cientifico"], "etiquetas": B["cientifico"]["etiquetas"]},
            "cambios": changed, "constantes": constant, "metricas": metrics,
            "exposicion": {"A": A["exposicion"]["por_tipo"], "B": B["exposicion"]["por_tipo"]},
            "barreras_B": B.get("barreras_hipoteticas") or [], "fisica_identica": physics_equal,
            "explicacion": explanation}


def create_abcd(db: Session, user: User, base: dict, vegetation_ids: list[str], building_ids: list[str],
                barriers: list[dict]) -> list[SimScenario]:
    """Cuatro escenarios comparables (§6) con los MISMOS parámetros, semilla y punto de inicio."""
    if not barriers:
        raise SimError("El escenario D necesita al menos una barrera hipotética.")
    out = []
    for k, obs, bar in (("A", [], []), ("B", vegetation_ids, []), ("C", building_ids, []),
                        ("D", building_ids, barriers)):
        out.append(create_scenario(db, user, {**base, "kind": k, "name": f"{base['name']} · {k}: {KINDS[k]}",
                                              "obstacle_record_ids": obs, "barriers": bar}))
    return out


# ---------------------------------------------------------------- informes
def report(db: Session, user: User | None, run_id: str, fmt: str) -> dict | str:
    R = load_result(db, run_id)
    if "analisis" not in R:
        raise SimError("La ejecución no terminó correctamente: no hay informe.")
    if fmt == "json":
        R = {**R, "trayectorias": R["trayectorias"][:50], "trayectorias_omitidas": max(0, len(R["trayectorias"]) - 50)}
        return R
    md = report_markdown(R)
    if user is not None:
        db.add(Report(title=f"Informe de simulación de caída de rocas {run_id[:8]}", module_key=MODULE, content_md=md,
                      created_by=user.id))
        audit(db, "simulador_informe", user_id=user.id, target_type="run", target_id=run_id, commit=False)
        db.commit()
    return md


def _fmt_stats(s: dict | None, unit: str) -> str:
    if not s:
        return "—"
    return f"mín {s['min']} · P50 {s['p50']} · P95 {s['p95']} · máx {s['max']} {unit}"


def report_markdown(R: dict) -> str:
    e, c, a = R["escenario"], R["cientifico"], R["analisis"]
    r = a["resumen"]
    L = [f"# Informe de simulación de caída de rocas — {R['run_id']}", "",
         f"> **{c['estado_cientifico']}** · {' · '.join(c['etiquetas'])}", f"> {c['aviso']}", "",
         "## Identificación", "",
         f"- Ejecución: `{R['run_id']}` · fecha {R['fecha']}",
         f"- Escenario: «{e['nombre']}» (`{e['id']}`, versión {e['version']}, familia `{e['familia']}`)"
         + (f" · tipo {e['tipo_comparacion']}: {e['descripcion_tipo']}" if e.get("tipo_comparacion") else ""),
         f"- Zona: ventana {R['ventana']['bbox_ventana']} · inicio lon {e['inicio']['lon']}, lat {e['inicio']['lat']} "
         f"(radio de dispersión {e['inicio'].get('radio_m', 0)} m)",
         f"- Motor: {R['motor']} · semilla {R['semilla']} · {a['n_trayectorias']} trayectorias",
         f"- SHA-256 del resultado: `{R['sha256_resultado']}`", "",
         "## Datos de entrada y procedencia", ""]
    d = R["datos"]["dem"]
    L.append(f"- DEM: {d['titulo']} (`{d['data_record']}`), SHA-256 `{(d['sha256'] or '')[:16]}…`, {d['fuente']}, "
             f"licencia {d['licencia']}, CRS {d['crs']}, celda {d['resolucion']} m")
    for o in R["datos"]["obstaculos"]:
        L.append(f"- Obstáculos: {o['titulo']} (`{o['data_record']}`), SHA-256 `{(o['sha256'] or '')[:16]}…`, "
                 f"{o['fuente']}, licencia {o['licencia']}")
    if e["objetos_simulados"]:
        L.append(f"- {len(e['objetos_simulados'])} objeto(s) SIMULADO(s) de prueba (no existen en el territorio)")
    L += ["", "### Validación del DEM", ""]
    L += [f"- [{x['estado']}] {x['clave']}: {x['detalle']}" for x in R["validacion_dem"]["comprobaciones"]]
    L += ["", "## Parámetros (unidades SI)", "", "| Parámetro | Valor | Unidad | Rango de dispersión | Fuente |",
          "|---|---|---|---|---|"]
    for k, p in {**R["parametros_usados"], **R["numericos_usados"]}.items():
        L.append(f"| {k} | {p['valor']} | {p['unidad']} | {p.get('rango') or '—'} | {p['fuente']} ({p['tipo_fuente']}) |")
    L.append(f"\nMasa nominal {R['masa_kg_nominal']} kg (volumen {R['volumen_m3_nominal']} m³).")
    if R["rellenados_demostracion"]:
        L.append(f"\n**Rellenados para la demostración (preset publicado):** {', '.join(R['rellenados_demostracion'])}.")
    L += ["", "### Distribución de parámetros muestreados", ""]
    for k, s in R["distribucion_parametros"].items():
        L.append(f"- {k}: {json.dumps(s, ensure_ascii=False)}")
    L += ["", "## Supuestos", "",
          "- Modelo de masa concentrada; contacto con restitución normal y fricción de Coulomb; rodadura como "
          "deslizamiento con resistencia μr.",
          "- Gravedad constante, sin rozamiento del aire.",
          "- Los obstáculos no intervienen en la física.",
          f"- Criterios numéricos de parada: velocidad < velocidad_parada con fricción que retiene el bloque; o estancamiento "
          f"(rodando, < {rockfall.STAGNATION_DIST_M} m de desplazamiento y < {rockfall.STAGNATION_VMAX_M_S} m/s en "
          f"{rockfall.STAGNATION_WINDOW_S} s: fondo de una depresión del DEM).", "",
          "## Resultados", "",
          f"- Motivos de fin: {r['motivos_fin']}",
          f"- Alcance horizontal: {_fmt_stats(r['alcance_horizontal_m'], 'm')}",
          f"- Ángulo de alcance (línea de energía): {_fmt_stats(r['angulo_alcance_deg'], '°')}",
          f"- Velocidad máxima: {_fmt_stats(r['velocidad_max_m_s'], 'm/s')}",
          f"- Energía cinética máxima: {_fmt_stats(r['energia_max_kj'], 'kJ')}",
          f"- Impactos por trayectoria: {_fmt_stats(r['impactos'], '')}",
          f"- Zona alcanzada: {r['celdas_alcanzadas']} celdas del DEM ({r['area_alcanzada_km2']} km²) a "
          f"{a['resolucion_celda_m']} m",
          f"- Zonas de acumulación (celdas donde se detienen bloques): {len(a['acumulacion'])}",
          f"- {a['nota_frecuencia']}", "",
          "### Comprobaciones físicas", ""]
    L += [f"- {k}: {v}" for k, v in a["comprobaciones_fisicas"].items()]
    L += ["", "### Trayectorias (primeras 10)", "", "| # | Fin | Alcance (m) | v máx (m/s) | E máx (kJ) | Impactos |",
          "|---|---|---|---|---|---|"]
    for t in R["trayectorias"][:10]:
        L.append(f"| {t['id']} | {t['motivo_fin']} | {t['alcance_horizontal_m']} | {t['velocidad_max_m_s']} | "
                 f"{t['energia_max_kj']} | {t['impactos']} |")
    L += ["", "## Obstáculos y exposición", "", R["exposicion"]["nota"], ""]
    L.append(f"- Elementos expuestos por tipo: {R['exposicion']['por_tipo'] or 'ninguno'}")
    for x in R["exposicion"]["elementos"][:30]:
        if x["tipo"] != "cobertura_arborea":
            L.append(f"  - {x['tipo']} {x['nombre'] or x['id']} ({x['fuente']}"
                     f"{', SIMULADO' if x['simulado'] else ''}): frecuencia de paso máx {x['frecuencia_paso_max']}, "
                     f"E P95 {x['e_p95_kj']} kJ")
    for b in R["barreras_hipoteticas"]:
        L += ["", f"### {b['etiqueta']}: {b['nombre']} (altura {b['altura_m']} m)", "",
              f"- Trayectorias que cruzan su traza: {b['trayectorias_que_cruzan']}; por debajo de su altura: "
              f"{b['cruzan_por_debajo_de_la_altura']}", f"- Energía en el cruce: {b['energia_en_cruce_kj']}",
              f"- {b['nota']}"]
    L += ["", "## Mapas", "", "Las zonas alcanzadas, la acumulación y las trayectorias se visualizan en NEURO 3D "
          "SIMULATOR (modo científico, con leyenda y escala) a partir de este mismo archivo de resultados.", "",
          "## Incertidumbre", ""] + [f"- {u}" for u in R["incertidumbre"]]
    L += ["", "## Limitaciones", ""] + [f"- {x}" for x in R["limitaciones"]]
    L += ["", "## Estado científico", "", f"**{c['estado_cientifico']}**", ""] + [f"- {m}" for m in c["motivos"]]
    L += ["", f"Recursos: {R.get('recursos')}", ""]
    return "\n".join(L)


# ---------------------------------------------------------------- NEUROCORE
def status(db: Session) -> dict:
    total = db.scalar(select(func.count()).where(Run.run_type == RUN_TYPE)) or 0
    ok = db.scalar(select(func.count()).where(Run.run_type == RUN_TYPE, Run.status == "ok")) or 0
    errors = db.scalars(select(Run).where(Run.run_type == RUN_TYPE, Run.status.in_(("error", "cancelado")))
                        .order_by(Run.started_at.desc()).limit(5)).all()
    dems = db.scalar(select(func.count()).where(DataRecord.data_type == "raster_dem")) or 0
    obs = len(obstacle_records(db))
    prof, cap = _profile_limit()
    cur = jobs.current()
    return {"modulo": DESCRIPTOR.codename, "version_modulo": DESCRIPTOR.version, "version_motor": P.ENGINE_VERSION,
            "estado": DESCRIPTOR.status.value, "disponible": dems > 0,
            "motivo_no_disponible": None if dems else "No hay DEM en NEURODATA.",
            "trabajo_en_curso": cur, "recursos": hardware.snapshot(), "perfil": prof, "max_trayectorias": cap,
            "datos": {"dem": dems, "capas_obstaculos": obs},
            "escenarios": db.scalar(select(func.count()).select_from(SimScenario)) or 0,
            "simulaciones": {"total": total, "ok": ok},
            "errores_recientes": [{"run": r.id, "estado": r.status, "inicio": r.started_at,
                                   "error": (r.result_summary or {}).get("error")} for r in errors],
            "gpu": "No se usa: la física corre en CPU (NumPy/Python); el navegador dibuja con WebGL."}


def guard_coords(lon: float, lat: float) -> None:
    if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
        raise SimError("Coordenadas inválidas.")
