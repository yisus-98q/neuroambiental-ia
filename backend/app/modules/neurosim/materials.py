"""NEUROSIM · materiales del terreno con parámetros TÍPICOS de literatura (no calibrados para ningún sitio).

Fuentes de los valores:
- Manning n de superficie: Chow (1959) «Open-Channel Hydraulics», tabla 5-6; Engman (1986) «Roughness coefficients
  for routing surface runoff», J. Irrig. Drain. Eng. 112(1) (flujo laminar sobre suelos y pastos).
- Conductividad hidráulica saturada Ks y porosidad efectiva por textura: Rawls, Brakensiek y Saxton (1982),
  «Estimation of soil water properties», Trans. ASAE 25(5), tabla 2 (valores medios).
Unidades SI: n en s/m^(1/3), Ks en m/s, porosidad efectiva adimensional.

Supuestos declarados:
- La vegetación mezcla linealmente la rugosidad del suelo con la de pasto denso (n = 0,24, Engman 1986):
  n = n_suelo·(1 − veg) + 0,24·veg. Es una regla de mezcla SIMPLIFICADA, no una ley física.
- Roca, piedra y construcciones no infiltran (Ks = 0) a la escala del escenario.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

CM_H_TO_M_S = 0.01 / 3600.0
N_PASTO_DENSO = 0.24


@dataclass(frozen=True)
class Material:
    key: str
    nombre: str
    manning_n: float          # s/m^(1/3)
    ks_m_s: float             # conductividad hidráulica saturada (m/s)
    porosidad_efectiva: float  # fracción de volumen que el suelo puede almacenar (–)
    erosionable: bool         # se usará en la fase 5 (erosión)
    densidad_kg_m3: float     # densidad aparente seca típica
    fuente: str
    # Geotecnia (fase 5, estabilidad de laderas). Solo se evalúa donde hay suelo (espesor > 0).
    cohesion_kpa: float = 0.0          # cohesión efectiva c'
    friccion_deg: float = 35.0         # ángulo de fricción interna efectivo φ'
    peso_unitario_kn_m3: float = 18.0  # peso unitario total del suelo γ
    fuente_geotecnia: str = "no aplica (sin suelo movilizable)"


GEO_SRC = ("valores típicos por textura: Lambe y Whitman (1969) «Soil Mechanics»; Hammond et al. (1992) "
           "«Level I stability analysis (LISA)», USDA INT-GTR-285")

MATERIALS: tuple[Material, ...] = (
    Material("roca", "Roca / piedra", 0.035, 0.0, 0.0, False, 2650.0,
             "n: Chow 1959 (cauce rocoso); Ks = 0 supuesto declarado"),
    Material("tierra", "Tierra (suelo franco)", 0.030, 1.32 * CM_H_TO_M_S, 0.434, True, 1450.0,
             "n: Engman 1986 (suelo desnudo 0,01–0,16); Ks y porosidad: Rawls et al. 1982 (franco)",
             5.0, 30.0, 18.0, GEO_SRC),
    Material("arena", "Arena", 0.025, 21.0 * CM_H_TO_M_S, 0.417, True, 1600.0,
             "n: Chow 1959 (lecho arenoso); Ks y porosidad: Rawls et al. 1982 (arena)",
             0.0, 33.0, 19.0, GEO_SRC),
    Material("arcilla", "Arcilla / barro compacto", 0.030, 0.06 * CM_H_TO_M_S, 0.385, True, 1350.0,
             "n: Engman 1986; Ks y porosidad: Rawls et al. 1982 (arcilla)",
             10.0, 22.0, 18.0, GEO_SRC),
    Material("cauce", "Cauce natural", 0.035, 0.0, 0.0, True, 1600.0,
             "n: Chow 1959 (cauce natural limpio); Ks = 0 supuesto (lecho saturado)"),
    Material("construccion", "Construcción / pavimento", 0.013, 0.0, 0.0, False, 2300.0,
             "n: Chow 1959 (concreto); impermeable"),
)
INDEX = {m.key: i for i, m in enumerate(MATERIALS)}


def effective_manning(material_idx, veg):
    """Rugosidad efectiva por celda (array). veg en [0, 1]. Regla de mezcla declarada en el docstring del módulo."""
    import numpy as np
    base = np.array([m.manning_n for m in MATERIALS])[material_idx]
    return base * (1.0 - veg) + N_PASTO_DENSO * veg


def column(attr: str, material_idx):
    """Propiedad de material por celda (array) a partir de la capa de índices."""
    import numpy as np
    return np.array([getattr(m, attr) for m in MATERIALS], dtype=float)[material_idx]


def table() -> list[dict]:
    return [asdict(m) | {"indice": i} for i, m in enumerate(MATERIALS)]
