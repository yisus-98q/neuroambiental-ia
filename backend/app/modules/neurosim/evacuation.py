"""NEUROSIM · peligro para las personas, zonas seguras y rutas de evacuación dependientes del tiempo.

- Estabilidad de personas en el agua (Cox, Shand y Blacka 2010, «Australian Rainfall and Runoff Revision
  Project 10: Appropriate safety criteria for people», Engineers Australia):
    niños:   peligroso si h > 0,5 m  o  h·v > 0,4 m²/s
    adultos: peligroso si h > 1,2 m  o  h·v > 0,6 m²/s
  Detritos (barro, huayco): cualquier flujo con h > 0,1 m se considera intransitable (supuesto declarado).
- Velocidad al caminar: función de Tobler (1993): v = 6·exp(−3,5·|S + 0,05|) km/h, S = pendiente con signo
  del paso. Hogares con niños caminan al 70 % (supuesto declarado) y usan los umbrales de niños.
  Pendientes > 35° no son caminables (supuesto declarado).
- Zona segura: celdas que el flujo NUNCA alcanza en la ventana simulada (h máx. < 5 cm), a ≥ 2 celdas de
  cualquier celda alcanzada, con pendiente < 20° (lugar de reunión) y fuera del cauce. «Segura» solo
  respecto a ESTE escenario simulado.
- Ruta: Dijkstra en la rejilla (8 vecinos) en tiempo: se sale a t = t_salida y una celda solo es transitable
  si se llega a ella ANTES de que se vuelva peligrosa para ese grupo. Las viviendas no bloquean el paso.
"""
from __future__ import annotations

import heapq
import math

import numpy as np

from app.modules.neurosim import materials as mat

THRESH = {"ninos": (0.5, 0.4), "adultos": (1.2, 0.6)}     # (h m, h·v m²/s)
DEBRIS_H = 0.1
CHILD_SPEED = 0.7
MAX_WALK_SLOPE_DEG = 35.0
SAFE_SLOPE_DEG = 20.0
WET_H = 0.05
DUR_H = 0.3                    # m: umbral para «horas con agua» (viviendas de tierra)
SOURCES = ("Cox, Shand y Blacka (2010) AR&R Proyecto 10; Tobler (1993) «Three presentations on geographical "
           "analysis and modeling», NCGIA TR 93-1")


class HazardTracker:
    """Observador de un motor (engine.run_rain / events.run_event): máximos, duración y tiempos de peligro."""

    def __init__(self, shape: tuple[int, int], fluid: str) -> None:
        self.fluid = fluid
        self.hmax = np.zeros(shape)
        self.vmax = np.zeros(shape)
        self.hvmax = np.zeros(shape)
        self.dur_s = np.zeros(shape)
        self.t_haz = {g: np.full(shape, np.inf) for g in THRESH}

    def __call__(self, t: float, dt: float, h: np.ndarray, v: np.ndarray) -> None:
        hv = h * v
        np.maximum(self.hmax, h, out=self.hmax)
        np.maximum(self.vmax, v, out=self.vmax)
        np.maximum(self.hvmax, hv, out=self.hvmax)
        self.dur_s += np.where(h > DUR_H, dt, 0.0)
        for g, (hl, hvl) in THRESH.items():
            bad = (h > DEBRIS_H) if self.fluid == "detritos" else ((h > hl) | (hv > hvl))
            tg = self.t_haz[g]
            tg[np.isinf(tg) & bad] = t


def safe_zones(hmax: np.ndarray, z: np.ndarray, material: np.ndarray, dx: float) -> np.ndarray:
    wet = hmax >= WET_H
    n, m = wet.shape
    p = np.pad(wet, 2)                      # dilatación de 2 celdas sin «dar la vuelta» en los bordes
    near = np.zeros_like(wet)
    for di in range(5):
        for dj in range(5):
            near |= p[di:di + n, dj:dj + m]
    gy, gx = np.gradient(z, dx)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    return ~near & (slope < SAFE_SLOPE_DEG) & (material != mat.INDEX["cauce"])


def _tobler_s(dz: float, dist: float) -> float:
    s = dz / dist
    return dist / (6.0 * math.exp(-3.5 * abs(s + 0.05)) / 3.6)


def route(z: np.ndarray, dx: float, t_haz: np.ndarray, safe: np.ndarray, start: tuple[int, int], t0: float,
          speed_factor: float = 1.0, walk_mask: np.ndarray | None = None) -> dict:
    n, m = z.shape
    i0, j0 = start
    if t_haz[i0, j0] <= t0:
        return {"estado": "atrapado", "detalle": "el flujo llega a la vivienda antes de iniciar la evacuación",
                "tiempo_min": None, "ruta": [[i0, j0]]}
    best = np.full(z.shape, np.inf)
    prev = -np.ones(z.shape + (2,), dtype=int)
    best[i0, j0] = t0
    pq = [(t0, i0, j0)]
    nbrs = [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]
    while pq:
        t, i, j = heapq.heappop(pq)
        if t > best[i, j]:
            continue
        if safe[i, j]:
            path = [[i, j]]
            while (i, j) != (i0, j0):
                i, j = (int(x) for x in prev[i, j])
                path.append([i, j])
            return {"estado": "llega", "detalle": "alcanza una zona segura antes que el flujo",
                    "tiempo_min": round((t - t0) / 60.0, 1), "ruta": path[::-1]}
        for di, dj in nbrs:
            a, b = i + di, j + dj
            if not (0 <= a < n and 0 <= b < m):
                continue
            if walk_mask is not None and not walk_mask[a, b]:
                continue
            dist = dx * (1.4142135623730951 if di and dj else 1.0)
            nt = t + _tobler_s(z[a, b] - z[i, j], dist) / speed_factor
            if nt < best[a, b] and nt < t_haz[a, b]:
                best[a, b] = nt
                prev[a, b] = (i, j)
                heapq.heappush(pq, (nt, a, b))
    return {"estado": "no llega", "detalle": "no hay ruta a pie hasta una zona segura antes de que llegue el flujo",
            "tiempo_min": None, "ruta": [[i0, j0]]}


def evacuate(houses: list[dict], z: np.ndarray, material: np.ndarray, dx: float, tr: HazardTracker,
             t_start_s: float) -> tuple[list[dict], np.ndarray]:
    safe = safe_zones(tr.hmax, z, material, dx)
    gy, gx = np.gradient(z, dx)
    walk = np.degrees(np.arctan(np.hypot(gx, gy))) <= MAX_WALK_SLOPE_DEG
    out = []
    for hs in houses:
        group = "ninos" if hs["ninos"] > 0 else "adultos"
        r = route(z, dx, tr.t_haz[group], safe, (hs["i"], hs["j"]), t_start_s,
                  CHILD_SPEED if group == "ninos" else 1.0, walk)
        out.append({"id": hs["id"], "grupo": group, **r})
    return out, safe
