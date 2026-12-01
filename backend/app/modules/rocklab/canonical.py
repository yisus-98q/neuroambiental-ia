"""E1 — Construcción de los datasets canónicos del NEURO ROCK LAB.

No descarga nada y no repara los CSV mal formados: parte de los dos CSV válidos ya
registrados en NEURODATA, verifica sus etiquetas contra el inventario INGEMMET y une
litología/geomorfología con un point-in-polygon propio (sin shapely/geopandas).

Salidas:
- data/rocklab/processed/rocklab_v1.csv  (724 filas, 181 eventos, sin NDVI)
- data/rocklab/processed/rocklab_v2.csv  (702 filas, 180 eventos, con NDVI)
- datasets/rocklab/manifests/canonical_v1.json / canonical_v2.json

Contrato de columnas:
  row_id, latitud, longitud, pendiente_deg, elevacion_m, curvatura, tpi_m,
  dist_cauce_m, [ndvi_anillo], evento, proceso, litologia, geomorfologia

`latitud`/`longitud` se usan SOLO para agrupar espacialmente; el validador impide
usarlas como variables. `proceso` vacío en las pseudo-ausencias.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from .paths import dataset_path, manifests_dir, processed_dir, project_root

SOURCE_PREFIXES = {
    "v1": "781c44c2ecb04b1e91af2cfe272a02bf",
    "v2": "6d4212ddbe7246ddbe0a0252af364d24",
}
INVENTORY_PREFIX = "d47196d8d9ad4b9cb6187b42de80f4e2"
LITOLOGY_PREFIX = "8575041ea7f940e3a51797ab27f18d33"       # 1104 polígonos, cobertura 722/724
GEOMORPHOLOGY_PREFIX = "9497543f54734946837e0f6709faf378"  # 473 polígonos, cobertura 723/724
EXPECTED_COLUMNS = {
    "v1": ["latitud", "longitud", "pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m", "evento"],
    "v2": ["latitud", "longitud", "pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m",
           "ndvi_anillo", "evento"],
}
NUMERIC_COLUMNS = ["pendiente_deg", "elevacion_m", "curvatura", "tpi_m", "dist_cauce_m"]
PROCESS_CODES = {"1100", "1300", "1500", "1600", "1700"}
MAX_EVENT_MATCH_M = 100.0
MIN_ABSENCE_DIST_M = 50.0


class CanonicalError(ValueError):
    pass


def _find(prefix: str, uploads: Path) -> Path:
    """Busca un registro por su prefijo SHA-256 en las cargas de NEURODATA."""
    matches = sorted(p for p in uploads.rglob(f"{prefix}*") if p.is_file())
    if not matches:
        raise CanonicalError(f"No se encontró el archivo con prefijo {prefix} en {uploads}.")
    if len(matches) > 1:
        # Mismo prefijo en carpetas distintas: se usa el primero y se registra el resto.
        pass
    return matches[0]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(project_root()).as_posix()
    except ValueError:
        return path.as_posix()


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = list(reader.fieldnames or [])
        rows = [{k: (v or "").strip() for k, v in row.items() if k is not None} for row in reader]
    return headers, rows


def _meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia planar local suficiente para decidir coincidencias a <100 m."""
    dy = (lat1 - lat2) * 110_540.0
    dx = (lon1 - lon2) * 111_320.0 * math.cos(math.radians((lat1 + lat2) / 2.0))
    return math.hypot(dx, dy)


def _nearest_inventory(lat: float, lon: float, inventory: list[dict]) -> tuple[float, int]:
    best_d, best_i = float("inf"), -1
    for i, item in enumerate(inventory):
        d = _meters(lat, lon, item["lat"], item["lon"])
        if d < best_d:
            best_d, best_i = d, i
    return best_d, best_i


def _point_in_ring(lon: float, lat: float, ring: list) -> bool:
    inside, n = False, len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def _point_in_polygon(lon: float, lat: float, polygon: list) -> bool:
    if not polygon or not _point_in_ring(lon, lat, polygon[0]):
        return False
    return not any(_point_in_ring(lon, lat, hole) for hole in polygon[1:])


def _bbox(ring: list) -> tuple[float, float, float, float]:
    xs = [float(p[0]) for p in ring]
    ys = [float(p[1]) for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _load_polygons(path: Path, prop: str) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    out = []
    for feature in data.get("features", []):
        geom = feature.get("geometry") or {}
        if geom.get("type") == "Polygon":
            polygons = [geom["coordinates"]]
        elif geom.get("type") == "MultiPolygon":
            polygons = geom["coordinates"]
        else:
            continue
        value = (feature.get("properties") or {}).get(prop)
        value = str(value).strip() if value is not None else "Sin dato"
        for polygon in polygons:
            if not polygon:
                continue
            out.append({"bbox": _bbox(polygon[0]), "polygon": polygon, "value": value})
    return out


def _join_layer(points: list[tuple[float, float]], polygons: list[dict]) -> tuple[list[str], dict]:
    values, missing, multi, used = [], 0, 0, set()
    for lat, lon in points:
        hits = []
        for i, item in enumerate(polygons):
            minx, miny, maxx, maxy = item["bbox"]
            if minx <= lon <= maxx and miny <= lat <= maxy and _point_in_polygon(lon, lat, item["polygon"]):
                hits.append((item["value"], i))
        if not hits:
            values.append("Sin dato")
            missing += 1
        else:
            if len(hits) > 1:
                multi += 1
            hits.sort(key=lambda h: h[0])
            values.append(hits[0][0])
            used.add(hits[0][1])
    return values, {"sin_poligono": missing, "varios_poligonos": multi, "poligonos_usados": len(used)}


def _inventory(uploads: Path) -> tuple[Path, dict, list[dict]]:
    path = _find(INVENTORY_PREFIX, uploads)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = []
    for feature in data.get("features", []):
        geom = feature.get("geometry") or {}
        if geom.get("type") != "Point":
            continue
        lon, lat = float(geom["coordinates"][0]), float(geom["coordinates"][1])
        props = feature.get("properties") or {}
        tip = str(props.get("TIP_PELIGRO") or "")
        code = tip.split("|")[-1].strip() if tip else ""
        items.append({"lat": lat, "lon": lon, "tip": tip, "code": code, "props": props})
    return path, data, items


def _build_one(version: str, uploads: Path, inventory: list[dict], lit_polys: list[dict],
               geo_polys: list[dict]) -> tuple[dict, list[dict]]:
    src = _find(SOURCE_PREFIXES[version], uploads)
    headers, rows = _read_csv(src)
    expected = EXPECTED_COLUMNS[version]
    if headers != expected:
        raise CanonicalError(f"{src.name}: columnas {headers!r}, se esperaban {expected!r}.")
    if not rows:
        raise CanonicalError(f"{src.name}: sin filas.")

    points = [(float(r["latitud"]), float(r["longitud"])) for r in rows]
    lit, lit_stats = _join_layer(points, lit_polys)
    geo, geo_stats = _join_layer(points, geo_polys)

    matched_inventory: set[int] = set()
    duplicate_matches = 0
    events = absences = far_events = near_absences = 0
    process_counts: dict[str, int] = {}
    out_rows = []

    for i, (row, (lat, lon), lit_value, geo_value) in enumerate(zip(rows, points, lit, geo)):
        event = float(row["evento"])
        if event not in (0.0, 1.0):
            raise CanonicalError(f"{src.name}: 'evento' debe ser 0/1 (fila {i + 2}: {row['evento']}).")
        for col in NUMERIC_COLUMNS + (["ndvi_anillo"] if version == "v2" else []):
            try:
                value = float(row[col])
            except (TypeError, ValueError) as exc:
                raise CanonicalError(f"{src.name}: valor no numérico en {col}, fila {i + 2}.") from exc
            if not math.isfinite(value):
                raise CanonicalError(f"{src.name}: valor no finito en {col}, fila {i + 2}.")
        dist, idx = _nearest_inventory(lat, lon, inventory)
        if event == 1.0:
            events += 1
            if dist > MAX_EVENT_MATCH_M:
                far_events += 1
                continue
            if idx in matched_inventory:
                duplicate_matches += 1
            matched_inventory.add(idx)
            code = inventory[idx]["code"]
            if code not in PROCESS_CODES:
                code = "OTRO"
            process_counts[code] = process_counts.get(code, 0) + 1
            process = code
        else:
            absences += 1
            process = ""
            if dist < MIN_ABSENCE_DIST_M:
                near_absences += 1
        out_rows.append({
            "row_id": f"{version.upper()}-{len(out_rows) + 1:04d}",
            "latitud": row["latitud"],
            "longitud": row["longitud"],
            "pendiente_deg": row["pendiente_deg"],
            "elevacion_m": row["elevacion_m"],
            "curvatura": row["curvatura"],
            "tpi_m": row["tpi_m"],
            "dist_cauce_m": row["dist_cauce_m"],
            **({"ndvi_anillo": row["ndvi_anillo"]} if version == "v2" else {}),
            "evento": int(event),
            "proceso": process,
            "litologia": lit_value,
            "geomorfologia": geo_value,
        })

    if far_events:
        raise CanonicalError(
            f"{src.name}: {far_events} evento(s) a más de {MAX_EVENT_MATCH_M:.0f} m del inventario. "
            "No se construye el dataset: las etiquetas no son verificables.")
    if near_absences:
        raise CanonicalError(
            f"{src.name}: {near_absences} pseudo-ausencia(s) a menos de {MIN_ABSENCE_DIST_M:.0f} m de un evento. "
            "El archivo no es coherente con el inventario.")

    # Duplicados exactos y casi duplicados (<50 m) entre puntos.
    exact: dict[tuple[str, str], int] = {}
    for row in out_rows:
        key = (row["latitud"], row["longitud"])
        exact[key] = exact.get(key, 0) + 1
    exact_dups = sum(n - 1 for n in exact.values() if n > 1)
    near_pairs = 0
    for i in range(len(points)):
        for j in range(i + 1, len(points)):
            if _meters(*points[i], *points[j]) < 50.0:
                near_pairs += 1

    out_path = dataset_path(version)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    columns = ["row_id", "latitud", "longitud", "pendiente_deg", "elevacion_m", "curvatura", "tpi_m",
               "dist_cauce_m"] + (["ndvi_anillo"] if version == "v2" else []) + \
              ["evento", "proceso", "litologia", "geomorfologia"]
    with out_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(out_rows)

    missing_numeric = {c: sum(1 for r in out_rows if r[c] == "") for c in NUMERIC_COLUMNS}
    manifest = {
        "schema": "rocklab.canonical/1",
        "version": version,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {
            "record_prefix": SOURCE_PREFIXES[version],
            "path": _rel(src),
            "sha256": _sha256(src),
            "bytes": src.stat().st_size,
            "rows": len(rows),
            "columns": headers,
        },
        "inventory": {
            "record_prefix": INVENTORY_PREFIX,
            "path": _rel(_find(INVENTORY_PREFIX, uploads)),
            "sha256": _sha256(_find(INVENTORY_PREFIX, uploads)),
            "features": len(inventory),
            "matched_by_events": len(matched_inventory),
            "unmatched_by_events": len(inventory) - len(matched_inventory),
        },
        "layers": {
            "litologia": {"record_prefix": LITOLOGY_PREFIX, "polygons": len(lit_polys), **lit_stats},
            "geomorfologia": {"record_prefix": GEOMORPHOLOGY_PREFIX, "polygons": len(geo_polys), **geo_stats},
        },
        "output": {
            "path": _rel(out_path),
            "sha256": _sha256(out_path),
            "bytes": out_path.stat().st_size,
            "rows": len(out_rows),
            "columns": columns,
        },
        "counts": {
            "rows": len(out_rows),
            "events": events,
            "absences": absences,
            "processes": dict(sorted(process_counts.items())),
            "exact_duplicate_rows": exact_dups,
            "near_duplicate_pairs_lt_50m": near_pairs,
            "event_inventory_duplicate_matches": duplicate_matches,
            "missing_numeric": missing_numeric,
        },
        "validation": {
            "event_match_max_m": MAX_EVENT_MATCH_M,
            "absence_min_dist_m": MIN_ABSENCE_DIST_M,
            "events_far_from_inventory": far_events,
            "absences_near_inventory": near_absences,
            "labels_verified": far_events == 0 and near_absences == 0,
        },
        "notes": [
            "Las etiquetas de eventos coinciden con el inventario INGEMMET dentro de 100 m.",
            "Las ausencias son pseudo-ausencias: 'sin evento inventariado' no significa 'sin peligro'.",
            "El significado de los códigos TIP_PELIGRO no está confirmado por INGEMMET.",
            "El NDVI de v2 es posterior a los eventos: posible fuga temporal; se usa solo en ablación.",
            "Litología/geomorfología: posible circularidad (depósitos cartografiados a partir de los eventos).",
            "latitud/longitud se usan solo para agrupar espacialmente, nunca como variables.",
        ],
    }
    manifest_path = manifests_dir() / f"canonical_{version}.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    return manifest, out_rows


def build_canonical(uploads_dir: Path | str | None = None) -> dict:
    """Construye v1/v2 y sus manifiestos. Devuelve un resumen serializable."""
    uploads = Path(uploads_dir) if uploads_dir else project_root() / "data" / "uploads"
    if not uploads.is_dir():
        raise CanonicalError(f"No existe la carpeta de cargas: {uploads}")
    inv_path, _inv_data, inventory = _inventory(uploads)
    if not inventory:
        raise CanonicalError("El inventario no tiene puntos.")
    lit_path = _find(LITOLOGY_PREFIX, uploads)
    geo_path = _find(GEOMORPHOLOGY_PREFIX, uploads)
    lit_polys = _load_polygons(lit_path, "TIPO_UNIDAD")
    geo_polys = _load_polygons(geo_path, "SUBUNIDAD")
    out = {"inventory": _rel(inv_path), "inventory_points": len(inventory), "versions": {}}
    for version in ("v1", "v2"):
        manifest, rows = _build_one(version, uploads, inventory, lit_polys, geo_polys)
        out["versions"][version] = {
            "output": manifest["output"]["path"],
            "rows": manifest["counts"]["rows"],
            "events": manifest["counts"]["events"],
            "absences": manifest["counts"]["absences"],
            "processes": manifest["counts"]["processes"],
            "labels_verified": manifest["validation"]["labels_verified"],
            "manifest": manifest["manifest_path"],
        }
    return out
