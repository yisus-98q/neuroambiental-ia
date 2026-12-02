"""NEUROSIM · viviendas tradicionales peruanas y DAÑO POTENCIAL ILUSTRATIVO frente a agua y detritos.

⚠ NO es una evaluación estructural ni una curva de fragilidad calibrada. Los niveles indican, de forma
ilustrativa y comparativa entre escenarios, qué combinación de profundidad, velocidad, duración y presión
dinámica suele asociarse a daños en cada tipología. Deben revisarse con SENCICO / CENEPRED antes de cualquier uso.

Bases de los umbrales (adaptados y simplificados; supuesto declarado donde no hay fuente específica):
- Agua sobre mampostería: colapso con h·v > 7 m²/s y v > 2 m/s (Clausen y Clark 1990, «The development of
  criteria for predicting dambreak flood damages using modelling of historical dam failures»); daños por
  profundidad (Kelman y Spence 2004, Nat. Hazards Earth Syst. Sci. 4).
- Adobe y tapial: pierden resistencia al humedecerse; la duración del agua en la base es determinante
  (Blondet et al. 2011, «Earthquake-resistant construction of adobe buildings», EERI; supuesto declarado
  para los valores numéricos: no hay curvas de inundación publicadas para adobe peruano).
- Detritos: presión dinámica ρ·v²; daños graves en mampostería desde decenas de kPa (Zanchetta et al. 2004,
  Nat. Hazards Earth Syst. Sci. 4; Jakob, Stein y Ulmi 2012, Nat. Hazards 60).
Mezcla de tipologías: ILUSTRATIVA para un valle andino (no proviene de un censo).
Simplificación: las viviendas NO desvían el flujo (no son obstáculos en el cálculo hidráulico).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from app.modules.neurosim import materials as mat
from app.modules.neurosim import world as wd

LEVELS = ["sin daño aparente", "daño leve", "daño moderado", "daño severo / colapso potencial"]
DISCLAIMER = ("Daño potencial ILUSTRATIVO para comparar escenarios; no es una evaluación estructural ni una "
              "certificación. Umbrales por revisar con SENCICO / CENEPRED.")


@dataclass(frozen=True)
class HouseType:
    key: str
    nombre: str
    descripcion: str
    # agua: (h leve, h moderado, h severo) en m; h·v severo (m²/s); duración (h) con h > 0,3 m que agrava a moderado
    agua_h: tuple[float, float, float]
    agua_hv_severo: float
    agua_duracion_moderado_h: float | None
    # detritos: presión dinámica (kPa) para moderado y severo; h (m) para leve
    detritos_kpa: tuple[float, float]
    proporcion: float           # en la mezcla ilustrativa


HOUSE_TYPES: tuple[HouseType, ...] = (
    HouseType("adobe", "Adobe", "Muros de bloques de barro secados al sol; muy sensible al humedecimiento de la base.",
              (0.3, 0.8, 1.5), 1.0, 1.0, (5.0, 15.0), 0.45),
    HouseType("tapial", "Tapial", "Muros de tierra apisonada en encofrado; sensible al agua prolongada.",
              (0.3, 0.9, 1.6), 1.2, 1.5, (6.0, 18.0), 0.15),
    HouseType("quincha", "Quincha", "Entramado de caña o madera revestido de barro; liviana, flexible.",
              (0.3, 1.0, 2.0), 1.5, None, (5.0, 20.0), 0.10),
    HouseType("piedra", "Piedra con barro", "Muros de piedra asentada con mortero de barro (pirca).",
              (0.3, 1.0, 1.8), 2.0, 2.0, (10.0, 30.0), 0.10),
    HouseType("confinada", "Albañilería confinada", "Ladrillo con columnas y vigas de concreto armado (referencia).",
              (0.3, 1.5, 2.5), 7.0, None, (15.0, 35.0), 0.20),
)
TYPE_INDEX = {t.key: i for i, t in enumerate(HOUSE_TYPES)}


def damage_level(t: HouseType, fluid: str, h: float, v: float, dur_h: float, p_kpa: float) -> int:
    if fluid == "detritos":
        if h < 0.1:
            return 0
        if p_kpa >= t.detritos_kpa[1] or h >= 1.5:
            return 3
        if p_kpa >= t.detritos_kpa[0] or h >= 0.5:
            return 2
        return 1
    hl, hm, hs = t.agua_h
    hv = h * v
    if h >= hs or (hv >= t.agua_hv_severo and v >= (2.0 if t.key == "confinada" else 0.0)):
        return 3
    if h >= hm or (t.agua_duracion_moderado_h is not None and h >= hl and dur_h >= t.agua_duracion_moderado_h):
        return 2
    if h >= hl:
        return 1
    return 0


def place_houses(w: wd.World, count: int, seed: int) -> list[dict]:
    """Caserío SINTÉTICO: viviendas en celdas de tierra/arena/arcilla con pendiente < 12°, cerca del fondo del
    valle (donde suele asentarse la población), una por celda, reproducible por semilla."""
    rng = np.random.default_rng(seed + 1000)
    gy, gx = np.gradient(w.z, w.cell_m)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    ok = np.isin(w.material, [mat.INDEX[k] for k in ("tierra", "arena", "arcilla")]) & (slope < 12.0)
    # fondo del valle: distancia horizontal al cauce
    bed = np.argwhere(w.material == mat.INDEX["cauce"])
    cand = np.argwhere(ok)
    if not len(cand) or not len(bed):
        return []
    d = np.min(np.abs(cand[:, None, 1] - bed[None, :, 1]) + 1000 * (cand[:, None, 0] != bed[None, :, 0]), axis=1)
    cand = cand[d <= max(3, w.n // 6)]
    cand = cand[(cand[:, 0] > 2) & (cand[:, 0] < w.n - 2) & (cand[:, 1] > 1) & (cand[:, 1] < w.n - 2)]
    if not len(cand):
        return []
    pick = rng.choice(len(cand), size=min(count, len(cand)), replace=False)
    probs = np.array([t.proporcion for t in HOUSE_TYPES])
    types = rng.choice(len(HOUSE_TYPES), size=len(pick), p=probs / probs.sum())
    houses = []
    for k, (idx, ti) in enumerate(zip(pick, types, strict=True)):
        i, j = (int(x) for x in cand[idx])
        houses.append({"id": k + 1, "i": i, "j": j, "tipo": HOUSE_TYPES[ti].key, "pisos": int(rng.choice([1, 1, 2])),
                       "adultos": int(rng.integers(1, 5)), "ninos": int(rng.integers(0, 4))})
    return houses


def assess(houses: list[dict], fluid: str, hmax: np.ndarray, vmax: np.ndarray, hvmax: np.ndarray, dur_s: np.ndarray,
           rho: float) -> list[dict]:
    """Máximos en el tiempo por celda (h, v y h·v se toman como máximos independientes; h·v es el máximo del
    producto instantáneo, no el producto de máximos)."""
    out = []
    for hs in houses:
        i, j = hs["i"], hs["j"]
        t = HOUSE_TYPES[TYPE_INDEX[hs["tipo"]]]
        h, v, dur_h = float(hmax[i, j]), float(vmax[i, j]), float(dur_s[i, j]) / 3600.0
        hv = float(hvmax[i, j])
        p = rho * v ** 2 / 1000.0
        lvl = damage_level(t, fluid, h, hv / h if h > 0 else 0.0, dur_h, p)
        out.append({**hs, "h_max_m": round(h, 2), "v_max_m_s": round(v, 2), "hv_max_m2_s": round(hv, 2),
                    "horas_con_agua_30cm": round(dur_h, 2), "presion_kpa": round(p, 1),
                    "nivel": lvl, "dano_potencial": LEVELS[lvl]})
    return out


def types_table() -> list[dict]:
    return [asdict(t) for t in HOUSE_TYPES]
