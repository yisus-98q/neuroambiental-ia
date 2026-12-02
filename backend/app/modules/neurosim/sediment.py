"""NEUROSIM · erosión, transporte en suspensión y depósito de sedimentos acoplados al flujo de agua (swe.py).

  Esfuerzo cortante en el fondo (Manning):   τ = ρ_w·g·n²·|u|² / h^(1/3)                     (Pa)
  Erosión por exceso de esfuerzo:            E = M·(τ/τ_c − 1) si τ > τ_c                    (kg/m²/s)
                                             (Partheniades 1965, J. Hydraul. Div. 91; tasa M declarada)
  Depósito por sedimentación:                D = w_s·C                                         (m/s de sólido)
  Transporte: el volumen sólido en suspensión c·h se transporta con los MISMOS flujos de masa del paso de
  agua (upwind de la concentración), de modo que el sedimento se conserva exactamente.
  Lecho (Exner): Δz = (D − E/ρ_s)·Δt / (1 − p).

Parámetros típicos (no calibrados): τ_c arena 0,3 Pa (umbral de Shields para arena media), tierra 2 Pa,
arcilla 5 Pa, cauce 1 Pa (rangos de Julian y Torres 2006, Geomorphology 76); roca y construcciones no se
erosionan. ρ_s = 2650 kg/m³, porosidad del lecho p = 0,4, w_s = 0,01 m/s (arena fina; Ferguson y Church 2004).
Límites declarados: una sola clase granulométrica; concentración máxima 0,4 (por encima sería un flujo de
detritos); solo se erosiona el espesor de suelo disponible; el volumen de sedimento no altera el del agua.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.modules.neurosim import materials as mat

RHO_W = 1000.0
RHO_S = 2650.0
POROSITY = 0.4
WS = 0.01                  # m/s
C_MAX = 0.4
M_DEFAULT = 5e-4           # kg/m²/s
H_SED = 0.01               # m: por debajo no hay erosión ni concentración
TAU_C = {"tierra": 2.0, "arena": 0.3, "arcilla": 5.0, "cauce": 1.0}   # Pa; el resto: no erosionable


@dataclass
class SedState:
    ch: np.ndarray                 # volumen sólido en suspensión por unidad de área (m)
    erodible: np.ndarray           # espesor de lecho erosionable restante (m, aparente con poros)
    dz: np.ndarray                 # cambio acumulado del lecho (m; + depósito, − erosión)
    volumes: dict = field(default_factory=lambda: {"erosionado_solido_m3": 0.0, "depositado_solido_m3": 0.0,
                                                   "salida_solido_m3": 0.0})

    @classmethod
    def new(cls, soil_depth: np.ndarray, material: np.ndarray) -> SedState:
        erodible = np.where(np.isin(material, [mat.INDEX[k] for k in TAU_C]), soil_depth, 0.0)
        # el cauce no tiene «suelo» pero sí lecho aluvial erosionable (espesor declarado: 1 m)
        erodible = np.where(material == mat.INDEX["cauce"], 1.0, erodible)
        return cls(np.zeros(material.shape), erodible.astype(float), np.zeros(material.shape))


def tau_c_map(material: np.ndarray) -> np.ndarray:
    vals = np.array([TAU_C.get(m.key, np.inf) for m in mat.MATERIALS])
    return vals[material]


def concentration(sed: SedState, h: np.ndarray) -> np.ndarray:
    return np.where(h > H_SED, sed.ch / np.maximum(h, H_SED), 0.0)


def step(sed: SedState, c_old: np.ndarray, h: np.ndarray, speed: np.ndarray, fx: np.ndarray, fy: np.ndarray,
         z: np.ndarray, manning: np.ndarray, tau_c: np.ndarray, dt: float, dx: float, m_rate: float = M_DEFAULT) -> None:
    """Un paso tras swe.step: transporte con los flujos de masa del paso (c_old = concentración ANTES del paso),
    luego erosión y depósito con el flujo nuevo. Modifica z (lecho) in situ."""
    cp = np.pad(c_old, 1, mode="edge")
    cx = np.where(fx > 0, cp[1:-1, :-1], cp[1:-1, 1:])
    cy = np.where(fy > 0, cp[:-1, 1:-1], cp[1:, 1:-1])
    gx, gy = fx * cx, fy * cy
    sed.ch -= dt / dx * (gx[:, 1:] - gx[:, :-1] + gy[1:, :] - gy[:-1, :])
    sed.volumes["salida_solido_m3"] += float(gx[:, -1].sum() - gx[:, 0].sum() + gy[-1, :].sum() - gy[0, :].sum()) * dt * dx
    np.maximum(sed.ch, 0.0, out=sed.ch)           # solo redondeo: el upwind con h ≥ 0 no saca más de lo que hay

    wet = h > H_SED
    hs = np.maximum(h, H_SED)
    tau = RHO_W * 9.81 * manning ** 2 * speed ** 2 / hs ** (1.0 / 3.0)
    ero = np.where(wet & np.isfinite(tau_c), m_rate / RHO_S * np.maximum(tau / np.where(np.isfinite(tau_c), tau_c, 1.0) - 1.0, 0.0), 0.0)
    ero_solid = np.minimum(ero * dt, sed.erodible * (1.0 - POROSITY))           # no más que el lecho disponible
    ero_solid = np.minimum(ero_solid, np.maximum(C_MAX * h - sed.ch, 0.0))       # concentración máxima
    dep_solid = np.minimum(np.where(wet, WS * sed.ch / hs, sed.ch / max(dt, 1e-9)) * dt, sed.ch)
    sed.ch += ero_solid - dep_solid
    dz = (dep_solid - ero_solid) / (1.0 - POROSITY)
    z += dz
    sed.dz += dz
    sed.erodible = np.maximum(sed.erodible + dz, 0.0)
    sed.volumes["erosionado_solido_m3"] += float(ero_solid.sum()) * dx * dx
    sed.volumes["depositado_solido_m3"] += float(dep_solid.sum()) * dx * dx


def balance(sed: SedState, dx: float) -> dict:
    v = sed.volumes
    susp = float(sed.ch.sum()) * dx * dx
    err = v["erosionado_solido_m3"] - v["depositado_solido_m3"] - susp - v["salida_solido_m3"]
    return {**v, "suspension_solido_m3": susp, "error_m3": err,
            "error_relativo": abs(err) / max(v["erosionado_solido_m3"], 1e-12),
            "cambio_lecho_neto_m3": float(sed.dz.sum()) * dx * dx}
