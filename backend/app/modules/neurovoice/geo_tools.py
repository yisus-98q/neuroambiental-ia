"""NEURO AGENT CORE · herramientas geoespaciales (get_coordinates, get_territory_data).

Solo informan lo que EXISTE en los datos cargados (DEM reales de NEURODATA, territorios registrados). No inventan
coordenadas, no atribuyen precisión que la fuente no tiene y dicen qué falta (p. ej. no hay capa de ríos cargada, así que
no se calculan distancias a cauces). Las coordenadas se usan tal como las indica la persona (WGS84, grados decimales).
"""
from __future__ import annotations

import math
import re

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Territory, User
from app.modules.neuro3d import dem as demlib
from app.modules.neuro3d import scenarios as dem_scenarios
from app.modules.neuro3d import service as neuro3d
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice.agent import Result, Tool
from app.neurodata.service import absolute_path

# Solo espacios, «:» o «=» entre la palabra y el número: así el signo (hemisferio) nunca se pierde.
_LAT = re.compile(r"\blat(?:itud)?\s*[:=]?\s*(-?\d{1,2}(?:[.,]\d+)?)", re.I)
_LON = re.compile(r"\blon(?:g|gitud)?\s*[:=]?\s*(-?\d{1,3}(?:[.,]\d+)?)", re.I)
TERR: dict[str, dict] = {}      # último punto analizado por usuario (para el informe); solo en memoria
_PAIR = re.compile(r"(-?\d{1,2}\.\d+)\s*[,;/ ]\s*(-?\d{1,3}\.\d+)")


def parse_point(text: str) -> tuple[float, float] | None:
    """(lat, lon) en grados decimales si el texto los trae («latitud -9.53 longitud -77.53» o «-9.53, -77.53»)."""
    la, lo = _LAT.search(text), _LON.search(text)
    if la and lo:
        return float(la.group(1).replace(",", ".")), float(lo.group(1).replace(",", "."))
    if m := _PAIR.search(text):
        return float(m.group(1)), float(m.group(2))
    return None


def _km2(bbox) -> float:
    mid = (bbox[1] + bbox[3]) / 2
    return (bbox[2] - bbox[0]) * demlib.M_PER_DEG_LON * math.cos(math.radians(mid)) * (bbox[3] - bbox[1]) * demlib.M_PER_DEG_LAT / 1e6


def dem_at(db: Session, lat: float, lon: float) -> list[dict]:
    """Elevación y pendiente en el punto, de cada DEM cargado que lo cubre (datos reales; nada interpolado fuera del DEM)."""
    out = []
    for rec in neuro3d.list_terrains(db):
        bb = rec.bbox
        if not bb or not (bb[0] <= lon <= bb[2] and bb[1] <= lat <= bb[3]):
            continue
        try:
            arr, bbox = demlib.read_dem(absolute_path(rec), max_size=2048)
            row, col = dem_scenarios.locate(arr, bbox, lon, lat)
            slope = demlib.slope_deg(arr, bbox)
        except (demlib.DemError, OSError, ValueError):
            continue
        dlon, dlat = demlib.cell_size(bbox, arr)
        res_m = max(dlon * demlib.M_PER_DEG_LON * math.cos(math.radians(lat)), dlat * demlib.M_PER_DEG_LAT)
        s = float(slope[row, col])
        out.append({"id": rec.id, "titulo": rec.title or rec.id[:8], "fuente": rec.provenance or "sin procedencia declarada",
                    "elevacion_m": round(float(arr[row, col])), "pendiente_deg": round(s, 1) if np.isfinite(s) else None,
                    "celda_m": round(res_m), "area_km2": round(_km2(bbox), 1), "bbox": [round(v, 4) for v in bbox]})
    return out


def _coordinates(db: Session, user: User, a: dict) -> Result:
    ctx = a.setdefault("_ctx", {})
    pt = parse_point(a.get("texto", ""))
    if pt is None and ctx.get("territorio"):
        pt = (ctx["territorio"]["lat"], ctx["territorio"]["lon"])
    if pt is None:
        return Result("Necesito una ubicación. Indíquela como latitud y longitud en grados decimales (por ejemplo «latitud -9.53 "
                      "longitud -77.53») o selecciónela en el mapa. No invento coordenadas.")
    lat, lon = pt
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return Result(f"Esas coordenadas no son válidas (latitud {lat}, longitud {lon}): la latitud va de -90 a 90 y la longitud de -180 a 180.")
    hits = dem_at(db, lat, lon)
    base = f"Ubicación: latitud {lat}, longitud {lon} (WGS84, EPSG:4326, grados decimales; uso la precisión que usted indicó, no la verifico)."
    if not hits:
        ctx["territorio"] = {"lat": lat, "lon": lon}
        TERR[user.id] = ctx["territorio"]
        return Result(base + " No hay ningún DEM cargado que cubra este punto, así que no tengo altitud ni pendiente reales: puede cargar o "
                      "descargar un DEM en NEURODATA. Tampoco hay capa de ríos o quebradas cargada: no calculo distancias a cauces.",
                      data={"lat": lat, "lon": lon})
    h = hits[0]
    ctx["territorio"] = {"lat": lat, "lon": lon, "altitud_m": h["elevacion_m"], "pendiente_deg": h["pendiente_deg"], "dem": h["id"]}
    TERR[user.id] = ctx["territorio"]
    slope_txt = f"{h['pendiente_deg']}°" if h["pendiente_deg"] is not None else "sin dato"
    more = f" (hay {len(hits)} DEM que cubren el punto; uso el primero)" if len(hits) > 1 else ""
    return Result(
        base + f" Según el DEM «{h['titulo']}»{more}: altitud {h['elevacion_m']} m y pendiente {slope_txt}; la celda mide unos {h['celda_m']} m, "
        f"así que ambos son valores promedio de esa celda, no de una ladera concreta. El DEM cubre unos {h['area_km2']} km² "
        f"(límites {h['bbox']}). Fuente: {h['fuente']}. No hay capa de ríos o quebradas cargada: no calculo distancias a cauces. "
        "Son datos de elevación, no una evaluación de riesgo.",
        data={"lat": lat, "lon": lon, "dem": hits})


def _territory_data(db: Session, user: User, a: dict) -> Result:
    terr = list(db.scalars(select(Territory).order_by(Territory.name).limit(30)))
    dems = neuro3d.list_terrains(db)
    parts = []
    parts.append(f"Territorios registrados: {', '.join(f'{t.name} ({t.level})' for t in terr)}." if terr
                 else "No hay territorios registrados.")
    if dems:
        parts.append("DEM cargados: " + "; ".join(
            f"{d.title or d.id[:8]} (≈{_km2(d.bbox):.0f} km²)" if d.bbox else f"{d.title or d.id[:8]} (sin límites registrados)"
            for d in dems[:8]) + ("…" if len(dems) > 8 else "") + ".")
    else:
        parts.append("No hay ningún DEM cargado.")
    parts.append("Solo cuento lo que está cargado en NEURODATA; para analizar un punto dígame su latitud y longitud.")
    return Result(" ".join(parts), data={"territorios": len(terr), "dem": len(dems)})


TOOLS_NEW = [
    Tool("get_coordinates", "Mostrar coordenadas, altitud, pendiente y datos disponibles de una ubicación", [
        "analiza esta ubicacion", "dame las coordenadas de este punto", "latitud y longitud de la zona", "que altitud tiene este punto",
        "cual es la pendiente en latitud -9.53 longitud -77.53", "analiza la ubicacion -9.53 -77.53", "que datos hay para esta ubicacion",
        "muestrame latitud longitud altitud y pendiente", "consulta las coordenadas -9.5 -77.5", "que sistema de coordenadas usa"],
        run=_coordinates, args=lambda text: {"texto": text}, needs_ctx=True),
    Tool("get_territory_data", "Listar territorios y DEM cargados", [
        "que territorios hay cargados", "que datos territoriales tenemos", "que dem hay disponibles", "con que territorios puedo trabajar",
        "que zonas tengo registradas", "lista los territorios", "que area cubren los datos cargados"],
        run=_territory_data),
]
ag.TOOLS.update({t.key: t for t in TOOLS_NEW})
