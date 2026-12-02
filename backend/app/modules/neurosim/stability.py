"""NEUROSIM · estabilidad de laderas por TALUD INFINITO con filtración paralela a la pendiente.

    FS = [c' + c_r + (γ − m·γ_w)·z·cos²β·tan φ'] / [γ·z·sin β·cos β]

  z: espesor de suelo (m); β: pendiente; m: fracción saturada del espesor (0–1); γ_w = 9,81 kN/m³;
  c_r: cohesión de raíces = cobertura vegetal × 5 kPa (supuesto declarado; Schmidt et al. 2001 miden de pocos
  a decenas de kPa según especie y densidad; aquí se usa un valor bajo y uniforme).
  Referencias: Skempton y DeLory (1957); Hammond et al. (1992) LISA, USDA INT-GTR-285; Montgomery y Dietrich
  (1994) SHALSTAB, Water Resour. Res. 30(4).
Saturación m (modo «desde la lluvia»): el agua infiltrada se acumula sobre el sustrato impermeable y forma un
nivel freático colgado: m = min(infiltración, capacidad)/capacidad, con infiltración = min(Ks·T, lluvia total)
celda a celda. Supuestos: sin aporte lateral subsuperficial (subestima m en las hondonadas) y sin drenaje.
Interpretación: FS < 1 = inestable en el modelo; FS 1–1,3 = margen bajo. NO es un estudio geotécnico.
"""
from __future__ import annotations

import numpy as np

from app.modules.neurosim import materials as mat

GAMMA_W = 9.81          # kN/m³
ROOT_KPA_MAX = 5.0      # kPa con cobertura vegetal completa
FS_CAP = 10.0           # valor que se informa donde no aplica (sin suelo o terreno llano)


def slope_rad(z: np.ndarray, dx: float) -> np.ndarray:
    gy, gx = np.gradient(z, dx)
    return np.arctan(np.hypot(gx, gy))


def saturation_from_rain(material: np.ndarray, soil_depth: np.ndarray, rain_mm_h: float, rain_h: float) -> np.ndarray:
    ks = mat.column("ks_m_s", material)
    cap = soil_depth * mat.column("porosidad_efectiva", material)
    infil = np.minimum(np.minimum(ks * rain_h * 3600.0, rain_mm_h * rain_h / 1000.0), cap)
    return np.where(cap > 0, infil / np.where(cap > 0, cap, 1.0), 0.0)


def factor_of_safety(z: np.ndarray, dx: float, material: np.ndarray, soil_depth: np.ndarray, veg: np.ndarray,
                     m: np.ndarray | float) -> np.ndarray:
    beta = slope_rad(z, dx)
    c = (mat.column("cohesion_kpa", material) + ROOT_KPA_MAX * veg)
    phi = np.radians(mat.column("friccion_deg", material))
    gamma = mat.column("peso_unitario_kn_m3", material)
    m = np.clip(np.broadcast_to(m, z.shape), 0.0, 1.0)
    num = c + (gamma - m * GAMMA_W) * soil_depth * np.cos(beta) ** 2 * np.tan(phi)
    den = gamma * soil_depth * np.sin(beta) * np.cos(beta)
    applies = (soil_depth > 0) & (den > 1e-9)
    fs = np.where(applies, num / np.where(applies, den, 1.0), FS_CAP)
    return np.minimum(fs, FS_CAP)
