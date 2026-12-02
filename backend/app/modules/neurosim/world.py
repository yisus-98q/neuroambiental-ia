"""NEUROSIM · mundo 2,5D por capas, dividido en sectores (chunks) de 32×32 celdas.

La física opera sobre COLUMNAS continuas (una altura por celda); los bloques del visor 3D son solo apariencia.
Capas (float64 en el cálculo, cuantizadas al enviarlas): z (m, superficie del terreno), material (índice en
materials.MATERIALS), veg (cobertura vegetal 0–1), espesor_suelo (m), h (lámina de agua, m).

El terreno de este prototipo es SINTÉTICO (valle con quebrada, reproducible por semilla): procedencia «simulado».
La carga de un DEM real se conectará en la fase 7 (reutilizando modules/neuro3d/dem.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.modules.neurosim import materials as mat

CHUNK = 32
STATUS = "PROTOTIPO · ESCENARIO ILUSTRATIVO · NO CALIBRADO"


class WorldError(ValueError):
    pass


@dataclass
class World:
    n: int                      # celdas por lado (múltiplo de CHUNK)
    cell_m: float               # tamaño de celda (m)
    z: np.ndarray               # superficie del terreno (m)
    material: np.ndarray        # índice de material (int8)
    veg: np.ndarray             # cobertura vegetal (0–1)
    soil_depth: np.ndarray      # espesor de suelo (m); 0 en roca y construcciones
    seed: int
    origin: str = "SINTÉTICO (valle generado por semilla)"
    h: np.ndarray = field(init=False)

    def __post_init__(self) -> None:
        if self.n % CHUNK:
            raise WorldError(f"El lado del dominio debe ser múltiplo de {CHUNK}.")
        self.h = np.zeros((self.n, self.n))

    @property
    def chunks(self) -> int:
        return self.n // CHUNK


def _smooth_noise(rng: np.random.Generator, n: int, scale: int) -> np.ndarray:
    """Ruido de valores interpolado bilinealmente (0–1)."""
    m = n // scale + 2
    coarse = rng.random((m, m))
    y = np.linspace(0, m - 1.001, n)
    yi = np.floor(y).astype(int)
    f = y - yi
    a = coarse[yi][:, yi] * (1 - f)[None, :] + coarse[yi][:, yi + 1] * f[None, :]
    b = coarse[yi + 1][:, yi] * (1 - f)[None, :] + coarse[yi + 1][:, yi + 1] * f[None, :]
    return a * (1 - f)[:, None] + b * f[:, None]


def build_valley(n: int = 128, cell_m: float = 10.0, seed: int = 7) -> World:
    """Valle que desciende hacia el sur (filas crecientes), con terraza aluvial en el fondo, una quebrada lateral,
    afloramientos de roca en las laderas empinadas, arena en el lecho y suelo con vegetación. Geometría declarada,
    no un lugar real."""
    if n < CHUNK or n > 512:
        raise WorldError("El dominio debe tener entre 32 y 512 celdas por lado.")
    rng = np.random.default_rng(seed)
    i = np.arange(n)[:, None] * np.ones((1, n))          # fila (norte → sur)
    j = np.ones((n, 1)) * np.arange(n)[None, :]          # columna (oeste → este)
    L = n * cell_m
    xc = n / 2 + 0.08 * n * np.sin(i / n * 2.6 + rng.uniform(0, 3))   # eje sinuoso del río
    dist = np.abs(j - xc) * cell_m
    z = (1.0 - i / n) * 0.06 * L          # pendiente longitudinal 6 %
    floor = 0.06 * L                      # semiancho de la terraza aluvial (fondo de valle, donde se asienta la gente)
    z += 0.03 * np.minimum(dist, floor) + 0.35 * np.maximum(dist - floor, 0.0)   # terraza 3 % + laderas ~19°
    # quebrada lateral desde el este hacia el río, en el primer tercio
    qi = n * 0.35 + 0.15 * (j - xc)
    z -= 6.0 * np.exp(-((i - qi) * cell_m / 25.0) ** 2) * (j > xc)
    z += 8.0 * _smooth_noise(rng, n, 16) + 1.5 * _smooth_noise(rng, n, 4)
    # Lecho del río siempre descendente hacia el sur: el ruido no debe crear pozas cerradas en el cauce
    # (se midió una poza artificial de 5 m). Cota del lecho por fila = mínimo acumulado − caída mínima del 0,5 %.
    bed = np.abs(j - xc) * cell_m < 1.6 * cell_m
    row_bed = np.where(bed, z, np.inf).min(axis=1)
    for r in range(1, n):
        row_bed[r] = min(row_bed[r], row_bed[r - 1] - 0.005 * cell_m)
    z = np.where(bed, np.minimum(z, row_bed[:, None]), z)
    z -= z.min()

    gy, gx = np.gradient(z, cell_m)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))
    material = np.full((n, n), mat.INDEX["tierra"], dtype=np.int8)
    # roca: laderas empinadas y afloramientos en la parte alta de las laderas (lejos del eje del valle)
    upper = dist > 0.30 * n * cell_m
    material[(slope > 30) | (upper & (_smooth_noise(rng, n, 8) > 0.45))] = mat.INDEX["roca"]
    material[(dist < 1.6 * cell_m)] = mat.INDEX["cauce"]
    material[(dist >= 1.6 * cell_m) & (dist < 4 * cell_m)] = mat.INDEX["arena"]
    clay = _smooth_noise(rng, n, 8) > 0.72
    material[clay & (material == mat.INDEX["tierra"])] = mat.INDEX["arcilla"]

    veg = np.clip(_smooth_noise(rng, n, 8) * 1.2 - 0.1, 0, 1)
    veg[np.isin(material, [mat.INDEX["roca"], mat.INDEX["cauce"], mat.INDEX["construccion"]])] = 0.0
    soil = np.clip(2.5 - slope / 20.0 + _smooth_noise(rng, n, 8), 0.2, 3.0)
    soil[np.isin(material, [mat.INDEX["roca"], mat.INDEX["cauce"], mat.INDEX["construccion"]])] = 0.0
    return World(n=n, cell_m=cell_m, z=z, material=material, veg=veg, soil_depth=soil, seed=seed)


def apply_reforestation(w: World, amount: float) -> None:
    """Medida de prevención: aumenta la cobertura vegetal en `amount` (0–1) donde hay suelo. Efectos físicos que
    produce en los modelos: mayor rugosidad (materials.effective_manning) y mayor cohesión de raíces
    (stability.ROOT_KPA_MAX × veg). No cambia el terreno."""
    if not 0.0 <= amount <= 1.0:
        raise WorldError("La reforestación debe estar entre 0 y 1.")
    w.veg = np.where(w.soil_depth > 0, np.clip(w.veg + amount, 0.0, 1.0), w.veg)


def world_payload(w: World) -> dict:
    """Datos del mundo para el visor, por sectores. Alturas en dm (enteros) para reducir el tamaño."""
    sectores = []
    for ci in range(w.chunks):
        for cj in range(w.chunks):
            sl = np.s_[ci * CHUNK:(ci + 1) * CHUNK, cj * CHUNK:(cj + 1) * CHUNK]
            sectores.append({"ci": ci, "cj": cj,
                             "z_dm": np.rint(w.z[sl] * 10).astype(int).tolist(),
                             "material": w.material[sl].astype(int).tolist(),
                             "veg_pct": np.rint(w.veg[sl] * 100).astype(int).tolist()})
    return {"n": w.n, "celda_m": w.cell_m, "sector": CHUNK, "semilla": w.seed, "procedencia": "simulado",
            "origen": w.origin, "estado": STATUS, "materiales": mat.table(), "sectores": sectores}
