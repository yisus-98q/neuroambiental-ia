"""NEURO VOLCANO · zonas de inundación por lahares con el método semiempírico LAHARZ.

Referencia: Iverson, R.M., Schilling, S.P., Vallance, J.W. (1998). Objective delineation of lahar-inundation hazard
zones. GSA Bulletin 110(8), 972–984. A partir de 27 lahares en 9 volcanes, el área de la sección transversal inundada
A y el área planimétrica inundada B escalan con el volumen V del lahar:

    A = 0,05 · V^(2/3)      B = 200 · V^(2/3)       (m², con V en m³)

Procedimiento (como LAHARZ):
1. Zona proximal: cono de energía desde la cumbre con pendiente H/L. Los lahares se inician donde un cauce
   (área drenada ≥ umbral) sale del cono.
2. Desde cada inicio se sigue el cauce aguas abajo (D8 sobre el DEM con depresiones rellenadas). En cada celda se
   llena la sección perpendicular al flujo hasta que su área mojada alcanza A; las celdas por debajo del nivel quedan
   inundadas. Se avanza hasta que el área planimétrica acumulada alcanza B (o el cauce sale del DEM).

No es un modelo físico de flujo: no da velocidades, tiempos de llegada ni probabilidades. Delimita zonas de inundación
plausibles para un volumen SUPUESTO, con la incertidumbre de una regresión empírica (Iverson et al. muestran una
dispersión de aproximadamente un orden de magnitud en A y B).
"""
from __future__ import annotations

import math

import numpy as np

from app.modules.disasters import terrain_vars

COEF_A = 0.05
COEF_B = 200.0
REFERENCE = ("Iverson, R.M., Schilling, S.P., Vallance, J.W. (1998). Objective delineation of lahar-inundation hazard "
             "zones. GSA Bulletin 110(8), 972–984.")
MAX_LEVEL_M = 300.0
LEVEL_ITERS = 32


def cross_section_area(z_center: float, left: np.ndarray, right: np.ndarray, level: float, step: float) -> tuple[float, int, int]:
    """Área mojada (m²) de la sección para un nivel: celda central + celdas contiguas por debajo del nivel."""
    area = max(0.0, level - z_center) * step
    nl = 0
    for v in left:
        if not (v < level):
            break
        area += (level - v) * step
        nl += 1
    nr = 0
    for v in right:
        if not (v < level):
            break
        area += (level - v) * step
        nr += 1
    return area, nl, nr


def fill_section(z_center: float, left: np.ndarray, right: np.ndarray, target: float, step: float) -> tuple[float, int, int]:
    """Nivel de agua (m) cuya área mojada iguala `target`, por bisección. Devuelve (nivel, celdas izq., celdas der.)."""
    lo, hi = z_center, z_center + MAX_LEVEL_M
    if cross_section_area(z_center, left, right, hi, step)[0] < target:
        lo = hi  # el valle es más ancho que el perfil muestreado: se inunda todo el perfil
    else:
        for _ in range(LEVEL_ITERS):
            mid = 0.5 * (lo + hi)
            if cross_section_area(z_center, left, right, mid, step)[0] < target:
                lo = mid
            else:
                hi = mid
    lvl = hi if lo != hi else lo
    _, nl, nr = cross_section_area(z_center, left, right, lvl, step)
    return lvl, nl, nr


def _profile(z: np.ndarray, r: int, c: int, ux: float, uy: float, dx: float, dy: float, step: float, n: int):
    """Celdas (fila, col) y elevaciones a lo largo de la dirección métrica (ux, uy) (x este, y sur)."""
    h, w = z.shape
    cells, vals = [], []
    for k in range(1, n + 1):
        cc = int(round(c + k * step * ux / dx))
        rr = int(round(r + k * step * uy / dy))
        if not (0 <= rr < h and 0 <= cc < w) or not np.isfinite(z[rr, cc]):
            break
        cells.append((rr, cc))
        vals.append(z[rr, cc])
    return cells, np.asarray(vals, dtype=float)


def inundate(z: np.ndarray, recv: np.ndarray, start: tuple[int, int], volume_m3: float, dx: float, dy: float,
             max_half_width_m: float = 2000.0, check_cancel=None) -> dict:
    """Zona inundada para un volumen desde una celda de inicio. `z` con filas de norte a sur."""
    h, w = z.shape
    A = COEF_A * volume_m3 ** (2 / 3)
    B = COEF_B * volume_m3 ** (2 / 3)
    step = min(dx, dy)
    n = max(1, int(max_half_width_m / step))
    cell_area = dx * dy
    flooded: set[int] = set()
    r, c = start
    length = 0.0
    path = 0
    reason = "area_planimetrica_alcanzada"
    while True:
        if check_cancel and path % 200 == 0:
            check_cancel()
        i = r * w + c
        nxt = int(recv[i])
        if nxt < 0:
            reason = "borde_de_la_ventana"  # el DEM relleno drena siempre al borde
            break
        r2, c2 = divmod(nxt, w)
        fx, fy = (c2 - c) * dx, (r2 - r) * dy
        norm = math.hypot(fx, fy)
        px, py = -fy / norm, fx / norm           # perpendicular métrica al flujo
        lc, lv = _profile(z, r, c, px, py, dx, dy, step, n)
        rc, rv = _profile(z, r, c, -px, -py, dx, dy, step, n)
        _, nl, nr = fill_section(float(z[r, c]), lv, rv, A, step)
        new = [i] + [rr * w + cc for rr, cc in lc[:nl]] + [rr * w + cc for rr, cc in rc[:nr]]
        flooded.update(new)
        path += 1
        length += norm
        if len(flooded) * cell_area >= B:
            break
        r, c = r2, c2
    return {"celdas": flooded, "A_m2": A, "B_m2": B, "area_inundada_m2": len(flooded) * cell_area,
            "longitud_cauce_m": length, "celdas_cauce": path, "fin": reason}


def hydrology(z: np.ndarray, dx: float, dy: float) -> tuple[np.ndarray, np.ndarray]:
    """Receptores D8 (sobre el DEM con depresiones rellenadas) y acumulación de flujo (celdas)."""
    filled = terrain_vars.fill_depressions(z)
    recv = terrain_vars.d8_receivers(filled, dx, dy)
    acc = terrain_vars.flow_accumulation(filled, recv)
    return recv, acc


def summit_cell(z: np.ndarray, r0: int, c0: int, radius_cells: int) -> tuple[int, int]:
    """Celda más alta en un radio alrededor de la posición nominal de la cumbre."""
    h, w = z.shape
    ra, rb = max(0, r0 - radius_cells), min(h, r0 + radius_cells + 1)
    ca, cb = max(0, c0 - radius_cells), min(w, c0 + radius_cells + 1)
    sub = np.where(np.isfinite(z[ra:rb, ca:cb]), z[ra:rb, ca:cb], -np.inf)
    k = int(np.argmax(sub))
    return ra + k // sub.shape[1], ca + k % sub.shape[1]


def energy_cone(z: np.ndarray, summit: tuple[int, int], hl: float, dx: float, dy: float) -> np.ndarray:
    """Zona proximal: celdas por encima del cono z_cumbre − (H/L)·distancia."""
    h, w = z.shape
    rows, cols = np.indices((h, w))
    dist = np.hypot((cols - summit[1]) * dx, (rows - summit[0]) * dy)
    return z >= z[summit] - hl * dist


def auto_starts(acc: np.ndarray, recv: np.ndarray, cone: np.ndarray, cell_km2: float, min_area_km2: float) -> list[tuple[int, int]]:
    """Primer punto de cada cauce (área drenada ≥ umbral) al salir de la zona proximal."""
    h, w = cone.shape
    chan = (acc * cell_km2 >= min_area_km2).ravel()
    inside = cone.ravel()
    starts = set()
    for i in np.nonzero(chan & inside)[0]:
        j = int(recv[i])
        if j >= 0 and not inside[j]:
            starts.add(j)
    return [divmod(j, w) for j in sorted(starts)]
