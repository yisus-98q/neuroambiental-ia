"""NEURO 3D SIMULATOR · Fase 3: terreno FÍSICO para el motor y validación del DEM.

- Lee una VENTANA del DEM a resolución completa (float64), alrededor del punto de inicio: nunca la malla visual.
- La convierte a un sistema LOCAL métrico (x al este, y al norte, z = elevación, en m) con origen en la esquina
  suroeste de la ventana. El paso en metros se calcula con la latitud central de la ventana
  (dx = dlon·111 320·cos φc, dy = dlat·110 574). En una ventana de ≤ 16 km el error de usar un único cos φ es
  < 0,05 % (documentado en NEURO_ROCKFALL_MODELO_FISICO.md).
- `Surface` interpola la elevación de forma BILINEAL y da la normal exacta de esa superficie.
- `validate_dem` comprueba CRS, resolución, datos faltantes, rango de elevaciones, posición del punto y
  procedencia; decide si el DEM limita el estado científico.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window

from app.modules.disasters import terrain_vars
from app.modules.neuro3d import dem as demlib

MAX_HALF_SIZE_M = 8000.0
MIN_HALF_SIZE_M = 300.0
CALIBRATION_MAX_RES_M = 5.0     # resolución a partir de la cual un DEM podría sostener una calibración local
VERTICAL_ACCURACY_NOTE = ("Copernicus GLO-30: la especificación del producto declara un error vertical absoluto "
                          "< 4 m (LE90); en laderas muy empinadas y sombras de radar el error local puede ser mayor.")


class TerrainError(ValueError):
    """Entrada inválida para el terreno físico (se responde 422)."""


@dataclass
class Surface:
    """Superficie del terreno en coordenadas locales (m). z[j, i]: fila j hacia el NORTE, columna i hacia el ESTE.
    El centro de la celda (i, j) está en x = (i + 0,5)·dx, y = (j + 0,5)·dy."""

    z: np.ndarray
    dx: float
    dy: float
    lon0: float          # longitud del borde oeste
    lat0: float          # latitud del borde sur
    dlon: float
    dlat: float

    @property
    def shape(self) -> tuple[int, int]:
        return self.z.shape

    @property
    def size_m(self) -> tuple[float, float]:
        return self.z.shape[1] * self.dx, self.z.shape[0] * self.dy

    # ---------------------------------------------------------------- coordenadas
    def to_local(self, lon: float, lat: float) -> tuple[float, float]:
        return (lon - self.lon0) / self.dlon * self.dx, (lat - self.lat0) / self.dlat * self.dy

    def to_lonlat(self, x: float, y: float) -> tuple[float, float]:
        return self.lon0 + x / self.dx * self.dlon, self.lat0 + y / self.dy * self.dlat

    def cell_of(self, x: float, y: float) -> tuple[int, int]:
        return int(math.floor(x / self.dx)), int(math.floor(y / self.dy))

    def inside(self, x: float, y: float) -> bool:
        """Dentro de la zona donde la interpolación bilineal está definida (entre centros de celda)."""
        h, w = self.z.shape
        return 0.5 * self.dx <= x <= (w - 0.5) * self.dx and 0.5 * self.dy <= y <= (h - 0.5) * self.dy

    # ---------------------------------------------------------------- interpolación
    def _patch(self, x: float, y: float):
        h, w = self.z.shape
        fx, fy = x / self.dx - 0.5, y / self.dy - 0.5
        i, j = min(max(int(math.floor(fx)), 0), w - 2), min(max(int(math.floor(fy)), 0), h - 2)
        return i, j, fx - i, fy - j

    def height(self, x: float, y: float) -> float:
        """Elevación bilineal (m). NaN si alguna esquina no tiene dato."""
        i, j, u, v = self._patch(x, y)
        z = self.z
        return float((1 - u) * (1 - v) * z[j, i] + u * (1 - v) * z[j, i + 1]
                     + (1 - u) * v * z[j + 1, i] + u * v * z[j + 1, i + 1])

    def gradient(self, x: float, y: float) -> tuple[float, float]:
        """(∂z/∂x, ∂z/∂y) exactas de la superficie bilineal."""
        i, j, u, v = self._patch(x, y)
        z = self.z
        gx = ((1 - v) * (z[j, i + 1] - z[j, i]) + v * (z[j + 1, i + 1] - z[j + 1, i])) / self.dx
        gy = ((1 - u) * (z[j + 1, i] - z[j, i]) + u * (z[j + 1, i + 1] - z[j, i + 1])) / self.dy
        return float(gx), float(gy)

    def normal(self, x: float, y: float) -> np.ndarray:
        gx, gy = self.gradient(x, y)
        n = np.array([-gx, -gy, 1.0])
        return n / np.linalg.norm(n)


def plane_surface(nx: int, ny: int, cell_m: float, slope_deg: float = 0.0, z0: float = 1000.0,
                  azimuth_deg: float = 180.0) -> Surface:
    """Plano sintético (pruebas analíticas): desciende hacia `azimuth_deg` (180 = hacia el sur)."""
    t = math.tan(math.radians(slope_deg))
    a = math.radians(azimuth_deg)
    xs = (np.arange(nx) + 0.5) * cell_m
    ys = (np.arange(ny) + 0.5) * cell_m
    z = z0 - t * (math.sin(a) * xs[None, :] + math.cos(a) * ys[:, None])
    deg = cell_m / demlib.M_PER_DEG_LAT
    return Surface(z=z.astype("float64"), dx=cell_m, dy=cell_m, lon0=0.0, lat0=0.0, dlon=deg, dlat=deg)


# ---------------------------------------------------------------- lectura de la ventana
def read_window(path: Path, lon: float, lat: float, half_size_m: float) -> tuple[Surface, dict]:
    """Ventana del DEM (resolución completa) centrada en (lon, lat). Devuelve la superficie y metadatos."""
    if not (MIN_HALF_SIZE_M <= half_size_m <= MAX_HALF_SIZE_M):
        raise TerrainError(f"El radio de la ventana debe estar entre {MIN_HALF_SIZE_M:.0f} y {MAX_HALF_SIZE_M:.0f} m.")
    with rasterio.open(path) as src:
        t = src.transform
        dlon, dlat = t.a, abs(t.e)
        west, north = t.c, t.f
        crs = src.crs.to_string() if src.crs else None
        col = (lon - west) / dlon
        row = (north - lat) / dlat
        if not (0 <= col < src.width and 0 <= row < src.height):
            raise TerrainError("El punto de inicio está fuera del DEM seleccionado.")
        coslat = math.cos(math.radians(lat))
        hx = int(math.ceil(half_size_m / (dlon * demlib.M_PER_DEG_LON * coslat)))
        hy = int(math.ceil(half_size_m / (dlat * demlib.M_PER_DEG_LAT)))
        c0, r0 = max(0, int(col) - hx), max(0, int(row) - hy)
        c1, r1 = min(src.width, int(col) + hx + 1), min(src.height, int(row) + hy + 1)
        if c1 - c0 < 4 or r1 - r0 < 4:
            raise TerrainError("La ventana del DEM es demasiado pequeña.")
        data = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype("float64")
        nodata = src.nodata
        full = {"width": src.width, "height": src.height}
    if nodata is not None:
        data[data == nodata] = np.nan
    data[data <= demlib.DEM_NODATA + 1] = np.nan
    lat_c = north - (r0 + (r1 - r0) / 2) * dlat
    dx = dlon * demlib.M_PER_DEG_LON * math.cos(math.radians(lat_c))
    dy = dlat * demlib.M_PER_DEG_LAT
    surf = Surface(z=data[::-1].copy(), dx=dx, dy=dy, lon0=west + c0 * dlon, lat0=north - r1 * dlat,
                   dlon=dlon, dlat=dlat)
    meta = {"crs": crs, "res_deg": [dlon, dlat], "res_m": [round(dx, 2), round(dy, 2)],
            "ventana_px": [c1 - c0, r1 - r0], "ventana_offset_px": [c0, r0], "dem_px": [full["width"], full["height"]],
            "bbox_ventana": [surf.lon0, surf.lat0, surf.lon0 + (c1 - c0) * dlon, north - r0 * dlat],
            "lat_central": round(lat_c, 6)}
    return surf, meta


# ---------------------------------------------------------------- derivados (Fase 3)
def derivatives(surf: Surface) -> dict[str, np.ndarray]:
    """Pendiente, orientación, rugosidad (TRI) y curvatura en la ventana, con filas de NORTE a SUR."""
    z = surf.z[::-1]
    filled = np.where(np.isfinite(z), z, np.nanmean(z))
    gy = np.gradient(filled, surf.dy, axis=0)
    gx = np.gradient(filled, surf.dx, axis=1)
    slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")
    d2x = np.gradient(np.gradient(filled, surf.dx, axis=1), surf.dx, axis=1)
    d2y = np.gradient(np.gradient(filled, surf.dy, axis=0), surf.dy, axis=0)
    out = {"pendiente_deg": slope, "orientacion_deg": terrain_vars.aspect_deg(filled, surf.dx, surf.dy),
           "rugosidad_tri_m": terrain_vars.roughness_tri(filled), "curvatura": ((d2x + d2y) * 100).astype("float32")}
    missing = ~np.isfinite(z)
    for k in out:
        out[k] = np.where(missing, np.nan, out[k]).astype("float32")
    return out


def _stats(a: np.ndarray) -> dict | None:
    v = a[np.isfinite(a)]
    if v.size == 0:
        return None
    return {"min": round(float(v.min()), 2), "p50": round(float(np.median(v)), 2),
            "p95": round(float(np.percentile(v, 95)), 2), "max": round(float(v.max()), 2)}


def point_properties(surf: Surface, lon: float, lat: float) -> dict:
    """Propiedades del terreno en el punto (celda del DEM) y resumen de la ventana."""
    der = derivatives(surf)
    x, y = surf.to_local(lon, lat)
    i, j = surf.cell_of(x, y)
    h = surf.z.shape[0]
    r = h - 1 - j   # fila en orden norte→sur
    at = {k: (None if not np.isfinite(v[r, i]) else round(float(v[r, i]), 2)) for k, v in der.items()}
    at["elevacion_m"] = round(surf.height(x, y), 2) if surf.inside(x, y) else None
    return {"punto": at, "ventana": {k: _stats(v) for k, v in der.items()},
            "notas": {"rugosidad_tri_m": "TRI de Riley et al. (1999) a la resolución del DEM: indicador geométrico, "
                                         "no una rugosidad de contacto calibrada.",
                      "orientacion_deg": "Hacia donde desciende la ladera, en grados desde el norte (sentido horario); "
                                         "vacío en zonas casi planas.",
                      "curvatura": "Laplaciano (1/100 m): negativo = cóncavo, positivo = convexo."}}


# ---------------------------------------------------------------- NEURO_SIMULATION_VALIDATOR: DEM
def validate_dem(surf: Surface, meta: dict, record_sha256: str | None, provenance: str, lon: float, lat: float) -> dict:
    checks: list[dict] = []

    def add(key: str, estado: str, detalle: str) -> None:
        checks.append({"clave": key, "estado": estado, "detalle": detalle})

    crs = meta.get("crs") or ""
    add("crs", "ok" if crs in ("EPSG:4326", "OGC:CRS84") else "bloqueante",
        f"Sistema de coordenadas {crs or 'desconocido'}; el motor convierte a un sistema local métrico.")
    res = max(meta["res_m"])
    if res <= CALIBRATION_MAX_RES_M:
        add("resolucion", "ok", f"Celda ≈{res:.1f} m: compatible con estudios de caída de rocas (1–5 m).")
    else:
        add("resolucion", "advertencia",
            f"Celda ≈{res:.1f} m: los escarpes, canales y bermas de pocos metros se suavizan. Ningún resultado podrá "
            f"pasar de ESCENARIO NO CALIBRADO con este DEM (se requiere ≤ {CALIBRATION_MAX_RES_M:.0f} m).")
    miss = float(np.mean(~np.isfinite(surf.z)) * 100)
    add("datos_faltantes", "ok" if miss == 0 else ("advertencia" if miss < 5 else "bloqueante"),
        f"{miss:.2f} % de celdas sin dato en la ventana" + ("" if miss == 0 else
                                                            "; una trayectoria que las alcance se detiene con motivo «sin_dato»."))
    v = surf.z[np.isfinite(surf.z)]
    if v.size:
        ok = -500 <= float(v.min()) and float(v.max()) <= 9000
        add("rango_elevaciones", "ok" if ok else "bloqueante",
            f"Elevaciones {float(v.min()):.0f}–{float(v.max()):.0f} m" + ("" if ok else " (fuera de rango físico)."))
    x, y = surf.to_local(lon, lat)
    if not surf.inside(x, y) or not math.isfinite(surf.height(x, y)):
        add("punto_inicio", "bloqueante", "El punto de inicio no tiene elevación válida en la ventana.")
    else:
        w, h = surf.size_m
        margin = min(x, y, w - x, h - y)
        add("punto_inicio", "ok" if margin >= 500 else "advertencia",
            f"Distancia del punto al borde de la ventana: {margin:.0f} m"
            + ("" if margin >= 500 else " (una trayectoria puede salir del área analizada)."))
    add("procedencia", "ok" if record_sha256 and provenance else "advertencia",
        f"SHA-256 {record_sha256[:16]}…" if record_sha256 else "El registro del DEM no tiene SHA-256.")
    add("precision_vertical", "advertencia", VERTICAL_ACCURACY_NOTE)
    blocking = [c for c in checks if c["estado"] == "bloqueante"]
    return {"apto": not blocking, "limita_a_no_calibrado": res > CALIBRATION_MAX_RES_M, "resolucion_m": round(res, 2),
            "faltantes_pct": round(miss, 3), "crs": crs, "comprobaciones": checks}
