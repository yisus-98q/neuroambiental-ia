"""NEURO_OBSTACLE_ENGINE · Fase 4: objetos del territorio con procedencia, SIN efecto físico.

Fuentes autorizadas por el usuario (24 nov. 2026), descargadas POR RECORTE y solo tras informar el tamaño:
- OpenStreetMap (Overpass API): edificaciones, vías, muros y barreras. Licencia ODbL 1.0: atribución
  «© colaboradores de OpenStreetMap» y compartir igual las bases de datos derivadas.
- ESA WorldCover 10 m v200 (2021): clase 10 = cobertura arbórea. Licencia CC BY 4.0.

Cada elemento lleva geometría, posición, dimensiones (solo si están documentadas), fuente, calidad, fecha de
observación, confianza y estado de validación. Ningún obstáculo detiene un bloque: el motor no los usa hasta que
exista un modelo específico, parámetros y validación. Los objetos de prueba se marcan SIMULADO.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import from_bounds

from app.core import tls

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_HOST = "overpass-api.de"
OVERPASS_MIRRORS = ("https://overpass.kumi.systems/api/interpreter",)
ALLOWED_OVERPASS_HOSTS = {OVERPASS_HOST, "overpass.kumi.systems"}
USER_AGENT = "neuroambiental-ia/2.2 (uso local, investigación ambiental)"
OSM_LICENSE = "ODbL 1.0 (Open Database License)"
OSM_ATTRIBUTION = "© colaboradores de OpenStreetMap (ODbL 1.0)"
WC_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
WC_LICENSE = "CC BY 4.0"
WC_ATTRIBUTION = ("© ESA WorldCover project 2021 / Contiene datos modificados de Copernicus Sentinel (2021) "
                  "procesados por el consorcio ESA WorldCover")
WC_TREE_CLASS = 10
MAX_BBOX_DEG = 0.3
MAX_DOWNLOAD_MB = 50.0
NO_PHYSICS = ("Sin efecto físico: el motor no lo considera una protección ni un obstáculo hasta que exista un "
              "modelo de interacción, parámetros y validación.")
# Estimación prudente del tamaño de un «way» con geometría en la respuesta JSON de Overpass.
BYTES_PER_WAY = 900


class ObstacleError(ValueError):
    pass


class RemoteFailure(RuntimeError):
    pass


def check_bbox(bbox: list[float]) -> list[float]:
    minx, miny, maxx, maxy = (float(v) for v in bbox)
    if not (-180 <= minx < maxx <= 180 and -90 <= miny < maxy <= 90):
        raise ObstacleError("bbox inválido: [minLon, minLat, maxLon, maxLat].")
    if maxx - minx > MAX_BBOX_DEG or maxy - miny > MAX_BBOX_DEG:
        raise ObstacleError(f"El recorte máximo es {MAX_BBOX_DEG}° × {MAX_BBOX_DEG}°.")
    return [minx, miny, maxx, maxy]


# ---------------------------------------------------------------- OpenStreetMap
def overpass_query(bbox: list[float], count_only: bool = False) -> str:
    s, w, n, e = bbox[1], bbox[0], bbox[3], bbox[2]
    b = f"({s},{w},{n},{e})"
    body = (f'way["building"]{b};way["highway"]{b};way["barrier"~"^(wall|retaining_wall|city_wall|fence)$"]{b};'
            f'way["man_made"="embankment"]{b};')
    return f"[out:json][timeout:90];({body});" + ("out count;" if count_only else "out meta geom;")


def _post(query: str) -> dict:
    """POST a Overpass. Los servidores públicos devuelven 429/502/504 cuando están saturados: se reintenta una vez
    y luego se prueba el espejo público (misma base de datos OSM)."""
    data = urllib.parse.urlencode({"data": query}).encode()
    errors = []
    for url in (OVERPASS_URL, OVERPASS_URL, *OVERPASS_MIRRORS):
        if urllib.parse.urlsplit(url).hostname not in ALLOWED_OVERPASS_HOSTS:
            raise RemoteFailure("Host no permitido.")
        req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
        try:
            with tls.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            errors.append(f"{urllib.parse.urlsplit(url).hostname}: {exc.code}")
            if exc.code not in (429, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            errors.append(f"{urllib.parse.urlsplit(url).hostname}: {exc}")
        time.sleep(2)
    raise RemoteFailure("Overpass no disponible (" + "; ".join(errors) + ")")


def osm_count(bbox: list[float]) -> dict:
    res = _post(overpass_query(check_bbox(bbox), count_only=True))
    total = sum(int(el.get("tags", {}).get("ways", 0)) for el in res.get("elements", []))
    return {"elementos": total, "bytes_estimados": total * BYTES_PER_WAY}


def _osm_kind(tags: dict) -> str | None:
    if "building" in tags:
        return "vivienda" if tags["building"] in ("house", "residential", "detached", "hut") else "edificacion"
    if tags.get("barrier") in ("wall", "retaining_wall", "city_wall"):
        return "muro"
    if tags.get("barrier") == "fence":
        return "cerco"
    if "highway" in tags:
        return "carretera" if tags["highway"] in ("primary", "secondary", "tertiary", "trunk", "motorway",
                                                  "unclassified", "residential") else "camino"
    if tags.get("man_made") == "embankment":
        return "elemento_topografico"
    return None


def _dims(tags: dict) -> dict:
    d: dict = {}
    for k in ("height", "building:levels", "width"):
        if k in tags:
            d[k] = tags[k]
    return d or {"nota": "Dimensiones no documentadas en la fuente: no se inventan."}


def osm_to_features(res: dict) -> list[dict]:
    feats = []
    for el in res.get("elements", []):
        if el.get("type") != "way" or not el.get("geometry"):
            continue
        tags = el.get("tags", {})
        kind = _osm_kind(tags)
        if kind is None:
            continue
        coords = [[round(p["lon"], 7), round(p["lat"], 7)] for p in el["geometry"]]
        closed = len(coords) >= 4 and coords[0] == coords[-1]
        geom = ({"type": "Polygon", "coordinates": [coords]} if closed and kind in ("vivienda", "edificacion")
                else {"type": "LineString", "coordinates": coords})
        feats.append({"type": "Feature", "geometry": geom, "properties": {
            "id": f"osm:way/{el['id']}", "tipo": kind, "nombre": tags.get("name"), "etiquetas_osm": tags,
            "dimensiones": _dims(tags), "fuente": "OpenStreetMap", "licencia": OSM_LICENSE,
            "calidad": "colaborativa (cartografía voluntaria, sin control de calidad oficial)",
            "fecha_observacion": el.get("timestamp"), "version_osm": el.get("version"),
            "confianza": "media" if kind in ("vivienda", "edificacion", "carretera") else "baja",
            "estado_validacion": "no_validado", "simulado": False, "efecto_fisico": False, "nota": NO_PHYSICS}})
    return feats


def fetch_osm(bbox: list[float]) -> dict:
    res = _post(overpass_query(check_bbox(bbox)))
    feats = osm_to_features(res)
    return {"type": "FeatureCollection", "features": feats,
            "metadatos": {"fuente": "OpenStreetMap vía Overpass API", "licencia": OSM_LICENSE,
                          "atribucion": OSM_ATTRIBUTION, "consulta": overpass_query(bbox),
                          "fecha_base_osm": (res.get("osm3s") or {}).get("timestamp_osm_base"), "bbox": bbox}}


# ---------------------------------------------------------------- ESA WorldCover
def worldcover_tile(lon: float, lat: float) -> str:
    la, lo = int(math.floor(lat / 3) * 3), int(math.floor(lon / 3) * 3)
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"


def worldcover_tiles(bbox: list[float]) -> list[str]:
    out = []
    for la in range(int(math.floor(bbox[1] / 3)), int(math.floor((bbox[3] - 1e-9) / 3)) + 1):
        for lo in range(int(math.floor(bbox[0] / 3)), int(math.floor((bbox[2] - 1e-9) / 3)) + 1):
            out.append(worldcover_tile(lo * 3 + 0.1, la * 3 + 0.1))
    return out


def worldcover_estimate(bbox: list[float]) -> dict:
    bbox = check_bbox(bbox)
    px = round((bbox[2] - bbox[0]) / (1 / 12000)) * round((bbox[3] - bbox[1]) / (1 / 12000))
    # COG con compresión: se leen bloques enteros; cota superior ≈ 1 byte/píxel más los bloques del borde.
    return {"teselas": worldcover_tiles(bbox), "pixeles": px, "bytes_estimados_max": int(px * 1.2)}


class WorldCoverBackend:
    """Acceso remoto abstraído (las pruebas lo sustituyen por un archivo local)."""

    def open(self, tile: str):
        from app.modules.environmental import remote
        self.opener = remote.HttpsOpener()
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            return rasterio.open(WC_URL.format(tile=tile), opener=self.opener)

    def stats(self) -> dict:
        return dict(getattr(self, "opener", None).stats) if getattr(self, "opener", None) else {}


wc_backend = WorldCoverBackend()


def fetch_worldcover(bbox: list[float], out_path: Path) -> dict:
    """Recorte de WorldCover (clases originales, uint8) guardado como GeoTIFF; sin modificar la fuente."""
    bbox = check_bbox(bbox)
    tiles = worldcover_tiles(bbox)
    if len(tiles) != 1:
        raise ObstacleError("El recorte cruza teselas de WorldCover (3°): redúzcalo para que quede en una sola.")
    with wc_backend.open(tiles[0]) as src:
        win = from_bounds(*bbox, transform=src.transform).round_offsets().round_lengths()
        data = src.read(1, window=win)
        transform = src.window_transform(win)
        crs = src.crs
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(out_path, "w", driver="GTiff", width=data.shape[1], height=data.shape[0], count=1,
                       dtype="uint8", crs=crs, transform=transform, nodata=0, compress="deflate") as dst:
        dst.write(data.astype("uint8"), 1)
    classes, counts = np.unique(data, return_counts=True)
    return {"tesela": tiles[0], "forma_px": list(data.shape), "clases": {int(c): int(n) for c, n in zip(classes, counts)},
            "descarga": wc_backend.stats(), "crs": crs.to_string() if crs else None}


def tree_cells(wc_path: Path, surf_bbox: list[float], dlon: float, dlat: float, min_fraction: float = 0.5,
               limit: int = 20000) -> list[dict]:
    """Agrega la cobertura arbórea (clase 10, 10 m) a celdas del DEM: fracción arbórea por celda.
    Devuelve Puntos (centro de celda) con la fracción: SIN árboles individuales (un píxel de 10 m no es un árbol)."""
    with rasterio.open(wc_path) as src:
        win = from_bounds(*surf_bbox, transform=src.transform)
        data = src.read(1, window=win, boundless=True, fill_value=0)
        t = src.window_transform(win)
    lon0, lat_top = t.c, t.f
    pw, ph = t.a, abs(t.e)
    fx, fy = max(1, int(round(dlon / pw))), max(1, int(round(dlat / ph)))
    h, w = (data.shape[0] // fy) * fy, (data.shape[1] // fx) * fx
    if h == 0 or w == 0:
        return []
    frac = (data[:h, :w] == WC_TREE_CLASS).reshape(h // fy, fy, w // fx, fx).mean(axis=(1, 3))
    rows, cols = np.nonzero(frac >= min_fraction)
    out = []
    for r, c in zip(rows[:limit], cols[:limit]):
        lon = lon0 + (c + 0.5) * fx * pw
        lat = lat_top - (r + 0.5) * fy * ph
        out.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 7), round(lat, 7)]},
                    "properties": {"id": f"wc:{r}:{c}", "tipo": "cobertura_arborea",
                                   "fraccion_arborea": round(float(frac[r, c]), 3),
                                   "area_m2_aprox": None, "fuente": "ESA WorldCover 2021 (10 m)", "licencia": WC_LICENSE,
                                   "calidad": "producto global validado a escala continental; exactitud local no evaluada",
                                   "fecha_observacion": "2021", "confianza": "media", "estado_validacion": "no_validado",
                                   "simulado": False, "efecto_fisico": False,
                                   "nota": "Celda con cobertura arbórea según WorldCover; no representa árboles "
                                           "individuales. " + NO_PHYSICS}})
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def simulated_object(kind: str, coords, name: str) -> dict:
    """Objeto de PRUEBA de la interfaz: siempre etiquetado SIMULADO."""
    geom = {"type": "Point", "coordinates": coords} if isinstance(coords[0], (int, float)) else {
        "type": "LineString", "coordinates": coords}
    return {"type": "Feature", "geometry": geom,
            "properties": {"id": f"sim:{name}", "tipo": kind, "nombre": f"{name} (SIMULADO)", "fuente": "SIMULADO",
                           "calidad": "ficticio", "fecha_observacion": None, "confianza": "nula",
                           "estado_validacion": "no_aplica", "simulado": True, "efecto_fisico": False,
                           "nota": "Objeto SIMULADO para probar la interfaz: no existe en el territorio."}}
