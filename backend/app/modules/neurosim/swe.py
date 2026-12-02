"""NEUROSIM · solucionador COMPLETO de aguas someras 2D (con advección) para frentes rápidos: aluvión, huayco,
rotura de presa. Complementa a hydro.py (local-inercial, más barato, para escorrentía gradual).

Método (volúmenes finitos de primer orden, variables conservadas h, hu, hv en el centro de la celda):
  - Flujo numérico HLL (Harten, Lax y van Leer 1983; Toro 2001, «Shock-capturing methods for free-surface
    shallow flows»); el momento tangencial se transporta por upwind del flujo de masa.
  - Reconstrucción hidrostática por subceldas (Chen y Noelle 2017, SIAM J. Numer. Anal. 55) con término fuente
    centrado: bien equilibrada (lago en reposo exacto), h ≥ 0, y correcta en laderas empinadas con capas delgadas,
    donde la de Audusse et al. (2004) subestima el empuje gravitatorio (Delestre et al. 2012; aquí se midió: una
    masa de detritos se detenía en una ladera del 40 % con μ = 0,2).
  - Paso de tiempo por CFL: Δt = CFL·Δx / max(|u|+√(gh), |v|+√(gh)), CFL = 0,4.
  - Fricción semi-implícita tras el transporte (no puede invertir el sentido del flujo):
      «agua»:      Manning, S_f = n²|u|u / h^(4/3).
      «detritos»:  Voellmy (1955), τ/ρ = μ·g·h + g·|u|²/ξ  (fricción de Coulomb μ + turbulenta ξ, m/s²).
                   Parámetros de retroanálisis típicos de huaycos/flujos de detritos: μ 0,05–0,3, ξ 100–1000
                   (Rickenmann 2005; Christen et al. 2010, RAMMS). La parte de Coulomb DETIENE el flujo si el
                   impulso del paso es menor que μ·g·h·Δt (depósito).
  - Contornos: «cerrado» (pared reflectante) o «abierto» (salida libre, gradiente nulo); se contabiliza el
    volumen neto que sale.
Aproximaciones declaradas: primer orden (difusivo: suaviza frentes); fluido monofásico equivalente (sin
segregación de bloques ni presión de poros variable); pendiente del lecho fija durante el evento.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

G = 9.81
CFL = 0.4
H_DRY = 1e-4          # m: por debajo, la celda no tiene cantidad de movimiento
DT_MAX = 5.0


class SweError(ValueError):
    pass


@dataclass
class Friction:
    kind: str = "agua"                    # «agua» (Manning) | «detritos» (Voellmy)
    manning: np.ndarray | float = 0.03    # s/m^(1/3)
    mu: float = 0.15                      # Voellmy: coeficiente de Coulomb (−)
    xi: float = 500.0                     # Voellmy: coeficiente turbulento (m/s²)

    def __post_init__(self) -> None:
        if self.kind not in ("agua", "detritos"):
            raise SweError("Reología desconocida: use «agua» o «detritos».")
        if not (0.0 <= self.mu <= 1.0 and 10.0 <= self.xi <= 10_000.0):
            raise SweError("Voellmy fuera de rango: μ en 0–1 y ξ en 10–10 000 m/s².")


@dataclass
class SweState:
    h: np.ndarray
    hu: np.ndarray
    hv: np.ndarray
    volumes: dict = field(default_factory=lambda: {"salida_m3": 0.0, "fuente_m3": 0.0})
    fx: np.ndarray | None = None          # flujo de masa del último paso en las caras x (m²/s), para sedimentos
    fy: np.ndarray | None = None

    @classmethod
    def from_depth(cls, h: np.ndarray) -> SweState:
        return cls(h.astype(float).copy(), np.zeros_like(h, dtype=float), np.zeros_like(h, dtype=float))


def _pad(a: np.ndarray, neg_x: bool = False, neg_y: bool = False) -> np.ndarray:
    """Celda fantasma por copia del borde; con neg_* se invierte el signo en los bordes x o y (pared)."""
    p = np.pad(a, 1, mode="edge")
    if neg_x:
        p[:, 0] *= -1
        p[:, -1] *= -1
    if neg_y:
        p[0, :] *= -1
        p[-1, :] *= -1
    return p


def _vel(h: np.ndarray, q: np.ndarray) -> np.ndarray:
    return np.where(h > H_DRY, q / np.maximum(h, H_DRY), 0.0)


def _hll(hL, unL, utL, hR, unR, utR):
    """Flujo HLL en la dirección normal. Devuelve (masa, momento normal, momento tangencial)."""
    cL, cR = np.sqrt(G * hL), np.sqrt(G * hR)
    sL = np.minimum(unL - cL, unR - cR)
    sR = np.maximum(unL + cL, unR + cR)
    f1L, f1R = hL * unL, hR * unR
    f2L, f2R = hL * unL ** 2 + 0.5 * G * hL ** 2, hR * unR ** 2 + 0.5 * G * hR ** 2
    den = np.where(sR - sL > 1e-12, sR - sL, 1.0)
    f1s = (sR * f1L - sL * f1R + sL * sR * (hR - hL)) / den
    f2s = (sR * f2L - sL * f2R + sL * sR * (hR * unR - hL * unL)) / den
    f1 = np.where(sL >= 0, f1L, np.where(sR <= 0, f1R, f1s))
    f2 = np.where(sL >= 0, f2L, np.where(sR <= 0, f2R, f2s))
    dry = (hL <= 0) & (hR <= 0)
    f1 = np.where(dry, 0.0, f1)
    f2 = np.where(dry, 0.0, f2)
    f3 = f1 * np.where(f1 >= 0, utL, utR)           # momento tangencial por upwind del flujo de masa
    return f1, f2, f3


def _faces(hL, zL, unL, utL, hR, zR, unR, utR):
    """Reconstrucción hidrostática por subceldas (Chen y Noelle 2017) + HLL.
    z* = min(max(zL, zR), min(ηL, ηR)); h*_L = min(ηL − z*, hL); h*_R = min(ηR − z*, hR).
    Devuelve flujos (masa, normal, tangencial), h*_L, h*_R y z* para el término fuente centrado."""
    wL, wR = hL + zL, hR + zR
    zs = np.minimum(np.maximum(zL, zR), np.minimum(wL, wR))
    hLs = np.maximum(np.minimum(wL - zs, hL), 0.0)
    hRs = np.maximum(np.minimum(wR - zs, hR), 0.0)
    f1, f2, f3 = _hll(hLs, unL, utL, hRs, unR, utR)
    return f1, f2, f3, hLs, hRs, zs


def _steep(h_star, h_own, z_own, h_nb, z_nb):
    """Profundidad propia en la cara para el término fuente (ver step): mezcla continua entre h* y h_propia.
    El peso exige que el vecino tenga agua (factor h_vecino/h_propia): una orilla seca más alta (isla, ribera)
    no es un flujo que baja y debe conservar el equilibrio exacto del lago en reposo."""
    ref = np.maximum(h_own, H_DRY)
    w = np.clip((h_nb + z_nb - h_own - z_own) / ref, 0.0, 1.0) * np.clip(h_nb / ref, 0.0, 1.0)
    return h_star + (h_own - h_star) * w


def cfl_dt(s: SweState, dx: float) -> float:
    u, v = _vel(s.h, s.hu), _vel(s.h, s.hv)
    c = np.sqrt(G * s.h)
    a = max(float((np.abs(u) + c).max()), float((np.abs(v) + c).max()), 1e-9)
    return min(DT_MAX, CFL * dx / a)


def step(s: SweState, z: np.ndarray, fr: Friction, dx: float, dt: float, boundary: str = "cerrado") -> None:
    if boundary not in ("cerrado", "abierto"):
        raise SweError("Contorno desconocido: use «cerrado» o «abierto».")
    wall = boundary == "cerrado"
    thin = s.h <= H_DRY
    s.hu[thin] = 0.0
    s.hv[thin] = 0.0
    u, v = _vel(s.h, s.hu), _vel(s.h, s.hv)
    hp, zp = _pad(s.h), _pad(z)
    up, vp = _pad(u, neg_x=wall), _pad(v, neg_y=wall)

    # caras x: (n, n+1); celda izquierda = columna k−1, derecha = k (índices del arreglo con fantasmas)
    L, R = np.s_[1:-1, :-1], np.s_[1:-1, 1:]
    fx1, fx2, fx3, hxL, hxR, zx = _faces(hp[L], zp[L], up[L], vp[L], hp[R], zp[R], up[R], vp[R])
    # caras y: (n+1, n); normal = v, tangencial = u
    B, T = np.s_[:-1, 1:-1], np.s_[1:, 1:-1]
    fy1, fy2, fy3, hyB, hyT, zy = _faces(hp[B], zp[B], vp[B], up[B], hp[T], zp[T], vp[T], up[T])
    k = dt / dx
    # Término fuente del fondo, centrado (Chen y Noelle 2017): −g·h̄·Δz*/Δx con h̄ = media de las profundidades
    # de la celda en sus dos caras. Corrección para laderas empinadas: si en una cara la superficie libre del
    # vecino está MÁS ALTA que la propia (flujo que baja la ladera), la profundidad de esa cara pasa de forma
    # continua a la de la celda, h_i, con peso clip((η_vecino − η_propia)/h_i, 0, 1). Con η iguales (lago en
    # reposo) el peso es 0 y el esquema sigue siendo exactamente bien equilibrado; en lámina uniforme con
    # Δz > h el peso es 1 y la fuerza motriz es g·h·S (sin la corrección se medía la mitad: ver pruebas).
    hxL, hxR = _steep(hxL, hp[L], zp[L], hp[R], zp[R]), _steep(hxR, hp[R], zp[R], hp[L], zp[L])
    hyB, hyT = _steep(hyB, hp[B], zp[B], hp[T], zp[T]), _steep(hyT, hp[T], zp[T], hp[B], zp[B])
    srcx = G * 0.5 * (hxL[:, 1:] + hxR[:, :-1]) * (zx[:, 1:] - zx[:, :-1]) / dx
    srcy = G * 0.5 * (hyB[1:, :] + hyT[:-1, :]) * (zy[1:, :] - zy[:-1, :]) / dx

    if fr.kind == "detritos":
        # Material detenido por la fricción de Coulomb: si el impulso de este paso no supera μ·g·h·Δt en las dos
        # celdas de una cara, esa cara no transporta nada (evita que la difusión numérica de HLL «derrame»
        # depósitos en reposo).
        pu = s.hu - k * (fx2[:, 1:] - fx2[:, :-1] + fy3[1:, :] - fy3[:-1, :]) - dt * srcx
        pv = s.hv - k * (fx3[:, 1:] - fx3[:, :-1] + fy2[1:, :] - fy2[:-1, :]) - dt * srcy
        static = np.hypot(pu, pv) <= dt * fr.mu * G * s.h
        sp = np.pad(static, 1, mode="edge")
        mx = ~(sp[1:-1, :-1] & sp[1:-1, 1:])
        my = ~(sp[:-1, 1:-1] & sp[1:, 1:-1])
        fx1, fx2, fx3 = fx1 * mx, fx2 * mx, fx3 * mx
        fy1, fy2, fy3 = fy1 * my, fy2 * my, fy3 * my

    s.h -= k * (fx1[:, 1:] - fx1[:, :-1] + fy1[1:, :] - fy1[:-1, :])
    s.hu -= k * (fx2[:, 1:] - fx2[:, :-1] + fy3[1:, :] - fy3[:-1, :]) + dt * srcx
    s.hv -= k * (fx3[:, 1:] - fx3[:, :-1] + fy2[1:, :] - fy2[:-1, :]) + dt * srcy
    out = (fx1[:, -1].sum() - fx1[:, 0].sum() + fy1[-1, :].sum() - fy1[0, :].sum()) * dt * dx
    s.volumes["salida_m3"] += float(out)
    s.fx, s.fy = fx1, fy1
    # Con CFL ≤ 0,5 y la reconstrucción hidrostática h ≥ 0 salvo redondeo; se registra cualquier corrección.
    neg = s.h < 0
    if neg.any():
        s.volumes["fuente_m3"] += float(-s.h[neg].sum()) * dx * dx
        s.h[neg] = 0.0
    _friction(s, fr, dt)


def _friction(s: SweState, fr: Friction, dt: float) -> None:
    wet = s.h > H_DRY
    h = np.where(wet, s.h, 1.0)
    qmag = np.hypot(s.hu, s.hv)
    umag = qmag / h
    if fr.kind == "agua":
        den = 1.0 + dt * G * np.asarray(fr.manning) ** 2 * umag / h ** (4.0 / 3.0)
        scale = 1.0 / den
    else:
        # Coulomb: resta μ·g·h·Δt al módulo del caudal (se detiene si no alcanza); turbulenta implícita
        coul = np.maximum(qmag - dt * fr.mu * G * h, 0.0)
        coul_scale = np.where(qmag > 0, coul / np.where(qmag > 0, qmag, 1.0), 0.0)
        scale = coul_scale / (1.0 + dt * G * umag * coul_scale / (fr.xi * h))
    scale = np.where(wet, scale, 0.0)
    s.hu *= scale
    s.hv *= scale


def mass_balance(s: SweState, initial_m3: float, dx: float) -> dict:
    stored = float(s.h.sum()) * dx * dx
    v = s.volumes
    expected = initial_m3 - v["salida_m3"] + v["fuente_m3"]
    err = stored - expected
    return {"inicial_m3": initial_m3, "almacenado_m3": stored, "salida_m3": v["salida_m3"],
            "correccion_positividad_m3": v["fuente_m3"], "error_m3": err,
            "error_relativo": abs(err) / max(initial_m3, 1e-12),
            "error_relativo_con_correccion": abs(stored - (initial_m3 - v["salida_m3"])) / max(initial_m3, 1e-12)}


def speed(s: SweState) -> np.ndarray:
    return np.where(s.h > 0.01, np.hypot(s.hu, s.hv) / np.maximum(s.h, 0.01), 0.0)


def run(s: SweState, z: np.ndarray, fr: Friction, dx: float, seconds: float, boundary: str = "cerrado",
        callback=None) -> int:
    """Integra hasta `seconds`; callback(t, s) tras cada paso (para fotogramas/máximos). Devuelve los pasos."""
    t, steps = 0.0, 0
    while t < seconds - 1e-9:
        dt = min(cfl_dt(s, dx), seconds - t)
        step(s, z, fr, dx, dt, boundary)
        t += dt
        steps += 1
        if callback:
            callback(t, s)
        if not math.isfinite(float(s.h.sum())):
            raise SweError("Inestabilidad numérica (valores no finitos). Reduzca la resolución o revise parámetros.")
    return steps
