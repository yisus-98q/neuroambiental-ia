"""NEUROSIM · agua: lluvia → infiltración → flujo superficial con la aproximación LOCAL-INERCIAL de aguas someras.

Método (rejilla escalonada: profundidad h en el centro de la celda, caudal unitario q en las caras, m²/s):
    q⁽ⁿ⁺¹⁾ = [θ·qⁿ + (1−θ)/2·(qⁿ_vec_izq + qⁿ_vec_der) − g·h_f·Δt·∂η/∂x] / [1 + g·Δt·n²·|qⁿ| / h_f^(7/3)]
    hⁿ⁺¹  = hⁿ + Δt/Δx·Σ(q_entra − q_sale) + (lluvia − infiltración)·Δt
  - Bates, Horritt y Fewtrell (2010), J. Hydrology 387: ecuación local-inercial con fricción semi-implícita.
  - de Almeida, Bates, Freer y Souvignet (2012), Water Resources Research 48: ponderación θ (aquí θ = 0,8).
  - h_f = max(η_i, η_i+1) − max(z_i, z_i+1): profundidad de flujo en la cara (η = z + h).
  - Paso de tiempo por CFL: Δt = α·Δx/√(g·h_max), α = 0,7 (Bates et al. 2010).
Aproximaciones declaradas:
  - Se desprecia el término convectivo de la cantidad de movimiento: válido para flujos subcríticos y graduales
    (inundaciones, escorrentía). En frentes rápidos (rotura de presa) el error es mayor y se mide en las pruebas.
  - Infiltración a tasa constante igual a Ks hasta llenar el almacenamiento del suelo (espesor × porosidad
    efectiva); después la celda está saturada y no infiltra. Es un límite inferior de Green-Ampt (sin succión).
  - Limitador de positividad conservativo: si una celda fuera a enviar más agua de la que tiene, sus caudales
    salientes se escalan. La masa se conserva exactamente (salvo redondeo).
  - Contornos: «cerrado» (paredes) o «abierto» (salida libre con caudal crítico q = h·√(g·h) hacia fuera).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

G = 9.81
THETA = 0.8
ALPHA = 0.7
H_MIN = 1e-4          # m: por debajo, la cara se considera seca
H_VEL = 0.01          # m: profundidad mínima para informar velocidad (no afecta al cálculo del flujo)
DT_MAX = 10.0         # s


class HydroError(ValueError):
    pass


@dataclass
class WaterState:
    h: np.ndarray                         # m, (n, m)
    qx: np.ndarray                        # m²/s, (n, m+1)
    qy: np.ndarray                        # m²/s, (n+1, m)
    infiltrated: np.ndarray               # m acumulados por celda
    volumes: dict = field(default_factory=lambda: {"lluvia_m3": 0.0, "infiltracion_m3": 0.0, "salida_m3": 0.0})
    ux: np.ndarray | None = None          # m/s en las caras x: q / h_f (solo para informar; no entra en el cálculo)
    uy: np.ndarray | None = None          # m/s en las caras y

    def __post_init__(self) -> None:
        if self.ux is None:
            self.ux = np.zeros_like(self.qx)
        if self.uy is None:
            self.uy = np.zeros_like(self.qy)

    @classmethod
    def dry(cls, shape: tuple[int, int]) -> WaterState:
        n, m = shape
        return cls(np.zeros(shape), np.zeros((n, m + 1)), np.zeros((n + 1, m)), np.zeros(shape))


def cfl_dt(h: np.ndarray, dx: float) -> float:
    hmax = float(h.max()) if h.size else 0.0
    return DT_MAX if hmax < H_MIN else min(DT_MAX, ALPHA * dx / math.sqrt(G * hmax))


def _face_flux(q, q_prev, q_next, eta_a, eta_b, z_a, z_b, n_face, dx, dt):
    hf = np.maximum(eta_a, eta_b) - np.maximum(z_a, z_b)
    wet = hf > H_MIN
    hf_safe = np.where(wet, hf, 1.0)
    q_s = THETA * q + (1 - THETA) * 0.5 * (q_prev + q_next)
    num = q_s - G * hf_safe * dt * (eta_b - eta_a) / dx
    den = 1.0 + G * dt * n_face ** 2 * np.abs(q) / hf_safe ** (7.0 / 3.0)
    return np.where(wet, num / den, 0.0), np.where(wet, hf, 0.0)


def step(s: WaterState, z: np.ndarray, manning: np.ndarray, dx: float, dt: float, rain_m_s: float,
         ks: np.ndarray, storage_cap: np.ndarray, boundary: str = "cerrado") -> None:
    """Avanza Δt in situ. Orden: lluvia e infiltración → caudales → limitador → continuidad."""
    area = dx * dx
    # 1) lluvia e infiltración (fuente/sumidero locales)
    if rain_m_s > 0:
        s.h += rain_m_s * dt
        s.volumes["lluvia_m3"] += rain_m_s * dt * area * s.h.size
    room = np.maximum(storage_cap - s.infiltrated, 0.0)
    inf = np.minimum(np.minimum(ks * dt, s.h), room)
    s.h -= inf
    s.infiltrated += inf
    s.volumes["infiltracion_m3"] += float(inf.sum()) * area

    eta = z + s.h
    # 2) caudales en caras interiores
    qx, qy = s.qx, s.qy
    nx_face = 0.5 * (manning[:, :-1] + manning[:, 1:])
    ny_face = 0.5 * (manning[:-1, :] + manning[1:, :])
    new_qx = np.zeros_like(qx)
    new_qy = np.zeros_like(qy)
    hfx = np.zeros_like(qx)
    hfy = np.zeros_like(qy)
    # cara interior k (entre celdas k−1 y k): vecinas k−1 y k+1 → qx[:, :-2] y qx[:, 2:]
    new_qx[:, 1:-1], hfx[:, 1:-1] = _face_flux(qx[:, 1:-1], qx[:, :-2], qx[:, 2:], eta[:, :-1], eta[:, 1:],
                                               z[:, :-1], z[:, 1:], nx_face, dx, dt)
    new_qy[1:-1, :], hfy[1:-1, :] = _face_flux(qy[1:-1, :], qy[:-2, :], qy[2:, :], eta[:-1, :], eta[1:, :],
                                               z[:-1, :], z[1:, :], ny_face, dx, dt)
    # 3) contornos
    if boundary == "abierto":
        crit = lambda h: np.where(h > H_MIN, h * np.sqrt(G * np.maximum(h, 0.0)), 0.0)  # noqa: E731
        new_qx[:, 0] = -crit(s.h[:, 0])
        new_qx[:, -1] = crit(s.h[:, -1])
        new_qy[0, :] = -crit(s.h[0, :])
        new_qy[-1, :] = crit(s.h[-1, :])
        hfx[:, 0], hfx[:, -1], hfy[0, :], hfy[-1, :] = s.h[:, 0], s.h[:, -1], s.h[0, :], s.h[-1, :]
    elif boundary != "cerrado":
        raise HydroError("Contorno desconocido: use «cerrado» o «abierto».")

    # 4) limitador conservativo de positividad
    out = (np.maximum(new_qx[:, 1:], 0) + np.maximum(-new_qx[:, :-1], 0)
           + np.maximum(new_qy[1:, :], 0) + np.maximum(-new_qy[:-1, :], 0)) * dt / dx
    factor = np.where(out > s.h, s.h / np.where(out > 0, out, 1.0), 1.0)
    fpad_x = np.pad(factor, ((0, 0), (1, 1)), constant_values=1.0)   # índice de cara k ↔ celdas k-1 (izq) y k (der)
    new_qx = np.where(new_qx > 0, new_qx * fpad_x[:, :-1], new_qx * fpad_x[:, 1:])
    fpad_y = np.pad(factor, ((1, 1), (0, 0)), constant_values=1.0)
    new_qy = np.where(new_qy > 0, new_qy * fpad_y[:-1, :], new_qy * fpad_y[1:, :])

    # 5) continuidad
    s.h += dt / dx * (new_qx[:, :-1] - new_qx[:, 1:] + new_qy[:-1, :] - new_qy[1:, :])
    outflow = (np.maximum(-new_qx[:, 0], 0).sum() + np.maximum(new_qx[:, -1], 0).sum()
               + np.maximum(-new_qy[0, :], 0).sum() + np.maximum(new_qy[-1, :], 0).sum()) * dt * dx
    s.volumes["salida_m3"] += float(outflow)
    np.maximum(s.h, 0.0, out=s.h)       # elimina negativos de redondeo (~1e-17)
    s.qx, s.qy = new_qx, new_qy
    # velocidad en las caras con la profundidad de flujo h_f de la ecuación de cantidad de movimiento
    s.ux = np.where(hfx >= H_VEL, new_qx / np.maximum(hfx, H_VEL), 0.0)
    s.uy = np.where(hfy >= H_VEL, new_qy / np.maximum(hfy, H_VEL), 0.0)


def cell_velocity(s: WaterState) -> np.ndarray:
    """Velocidad media en el centro de la celda (m/s): promedio de las velocidades de sus caras (u = q / h_f).
    Se usa h_f de la cara (la del cálculo del caudal) y no la h que queda en la celda: en una celda que se
    vacía, q/h con h → 0 daba cientos de m/s sin sentido físico. Caras con h_f < 1 cm: velocidad 0."""
    uxc = 0.5 * (s.ux[:, :-1] + s.ux[:, 1:])
    uyc = 0.5 * (s.uy[:-1, :] + s.uy[1:, :])
    return np.where(s.h >= H_VEL, np.hypot(uxc, uyc), 0.0)


def mass_balance(s: WaterState, h0_volume_m3: float, dx: float) -> dict:
    stored = float(s.h.sum()) * dx * dx
    v = s.volumes
    expected = h0_volume_m3 + v["lluvia_m3"] - v["infiltracion_m3"] - v["salida_m3"]
    err = stored - expected
    scale = max(h0_volume_m3 + v["lluvia_m3"], 1e-12)
    return {"almacenado_m3": stored, **v, "error_m3": err, "error_relativo": abs(err) / scale}


def hyetograph(kind: str, intensity_mm_h: float, rain_s: float):
    """Devuelve f(t) → lluvia en m/s. «constante» o «triangular» (pico en el centro, mismo volumen que la constante)."""
    if intensity_mm_h < 0 or rain_s < 0:
        raise HydroError("La intensidad y la duración de la lluvia deben ser ≥ 0.")
    i = intensity_mm_h / 1000.0 / 3600.0
    if kind == "constante":
        return lambda t: i if t < rain_s else 0.0
    if kind == "triangular":
        return lambda t: (2 * i * (1 - abs(2 * t / rain_s - 1))) if 0 <= t < rain_s else 0.0
    raise HydroError("Hietograma desconocido: use «constante» o «triangular».")
