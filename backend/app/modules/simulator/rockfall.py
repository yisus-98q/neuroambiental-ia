"""NEURO_ROCKFALL_ENGINE · modelo de MASA CONCENTRADA (lumped mass) en unidades SI.

NO es un modelo de cuerpo rígido (no hay rotación ni forma en el contacto) ni de fragmentación.

Modos del bloque:
- VUELO: solo gravedad (sin rozamiento del aire). Integración EXACTA para aceleración constante:
  p(t+Δt) = p + v·Δt + ½·g·Δt², v(t+Δt) = v + g·Δt.
- IMPACTO: si el paso de vuelo atraviesa la superficie, el instante de contacto se busca por BISECCIÓN
  (sin penetración más allá de la tolerancia). Con la normal n de la superficie bilineal:
    v'n = −Rn·vn                      (restitución normal)
    |v't| = max(0, |vt| − μi·(1+Rn)·|vn|)   (impulso de fricción de Coulomb, limitado a detener el deslizamiento)
  Si v'n < velocidad_min_rebote, el bloque pasa a RODAR/DESLIZAR.
- CONTACTO (rodar/deslizar, sin rotación): a = g_t − μr·|g_n|·v̂ sobre el plano tangente; el bloque sigue la
  superficie. Si la superficie «cae» más rápido que una caída libre (cambio convexo), el bloque DESPEGA.
  Al pasar a una celda con otra inclinación se elimina la componente normal de la velocidad (pérdida, nunca
  ganancia, de energía).
- PARADA: velocidad < velocidad_parada y la fricción retiene el bloque (|g_t| ≤ μr·|g_n|); también al salir de la
  ventana, al alcanzar una celda sin dato o el tiempo máximo.

Se registran posición, velocidad, energía cinética E = ½·m·v², impactos, distancia recorrida y el balance de
energía mecánica (que nunca debe crecer más que la tolerancia numérica).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.modules.simulator.terrain import Surface

PENETRATION_TOL_M = 1e-6
ENERGY_TOL_REL = 1e-6
BISECTION_ITERS = 40
MAX_IMPACTS_PER_INSTANT = 50
# Criterio de ESTANCAMIENTO (numérico, declarado en el informe): en el fondo de una depresión en V del DEM con paredes
# más inclinadas que el ángulo de fricción, la masa puntual oscila con amplitud cada vez menor sin cumplir nunca la
# condición de parada (físicamente quedaría apoyada en ambas paredes). Si en STAGNATION_WINDOW_S el bloque, rodando,
# no se aleja más de STAGNATION_DIST_M ni supera STAGNATION_VMAX_M_S, se detiene con motivo «detenido_en_depresion».
STAGNATION_WINDOW_S = 2.0
STAGNATION_DIST_M = 0.5
STAGNATION_VMAX_M_S = 2.0


@dataclass(frozen=True)
class EngineConfig:
    mass_kg: float
    g: float
    restitution_n: float
    mu_impact: float
    mu_roll: float
    dt: float
    t_max: float
    v_stop: float
    v_min_bounce: float
    sample_dt: float


@dataclass
class Trajectory:
    t: list[float] = field(default_factory=list)
    x: list[float] = field(default_factory=list)
    y: list[float] = field(default_factory=list)
    z: list[float] = field(default_factory=list)
    speed: list[float] = field(default_factory=list)
    mode: list[str] = field(default_factory=list)
    impacts: list[dict] = field(default_factory=list)
    end_reason: str = ""
    path_length_m: float = 0.0
    steps: int = 0
    energy_gain_max_j: float = 0.0
    penetration_max_m: float = 0.0
    mass_kg: float = 0.0
    dissipative_corrections: int = 0

    def energy(self, i: int) -> float:
        return 0.5 * self.mass_kg * self.speed[i] ** 2

    def summary(self) -> dict:
        drop = self.z[0] - self.z[-1]
        reach = math.hypot(self.x[-1] - self.x[0], self.y[-1] - self.y[0])
        vmax = max(self.speed)
        return {
            "motivo_fin": self.end_reason, "duracion_s": round(self.t[-1], 3), "pasos": self.steps,
            "alcance_horizontal_m": round(reach, 2), "longitud_recorrido_m": round(self.path_length_m, 2),
            "caida_vertical_m": round(drop, 2),
            "angulo_alcance_deg": round(math.degrees(math.atan2(drop, reach)), 2) if reach > 0 else None,
            "velocidad_max_m_s": round(vmax, 3), "energia_max_kj": round(0.5 * self.mass_kg * vmax ** 2 / 1000, 3),
            "impactos": len(self.impacts), "ganancia_energia_max_j": round(self.energy_gain_max_j, 6),
            "penetracion_max_m": round(self.penetration_max_m, 9),
            "correcciones_disipativas": self.dissipative_corrections,
        }


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _normal(surf: Surface, x: float, y: float) -> tuple[float, float, float]:
    gx, gy = surf.gradient(x, y)
    k = 1.0 / math.sqrt(gx * gx + gy * gy + 1.0)
    return -gx * k, -gy * k, k


def initial_velocity(surf: Surface, x: float, y: float, speed: float, direction) -> tuple[float, float, float]:
    """Velocidad inicial: módulo `speed` (m/s) hacia `direction` («pendiente» = máxima pendiente, o azimut en °),
    tangente al terreno en el punto (el bloque parte sobre la ladera)."""
    if speed == 0:
        return 0.0, 0.0, 0.0
    gx, gy = surf.gradient(x, y)
    if direction == "pendiente":
        h = math.hypot(gx, gy)
        if h < 1e-9:
            raise ValueError("Terreno plano en el punto de inicio: no hay dirección de máxima pendiente.")
        ux, uy = -gx / h, -gy / h
    else:
        a = math.radians(float(direction))
        ux, uy = math.sin(a), math.cos(a)
    uz = gx * ux + gy * uy                     # tangente: dz = ∇z·u
    k = speed / math.sqrt(ux * ux + uy * uy + uz * uz)
    return ux * k, uy * k, uz * k


def simulate(surf: Surface, x0: float, y0: float, cfg: EngineConfig, v0=(0.0, 0.0, 0.0), h0: float = 0.0,
             check_cancel=None) -> Trajectory:
    if not surf.inside(x0, y0):
        raise ValueError("El punto de inicio está fuera de la superficie.")
    z_s = surf.height(x0, y0)
    if not math.isfinite(z_s):
        raise ValueError("El punto de inicio no tiene elevación válida.")
    g = cfg.g
    m = cfg.mass_kg
    tr = Trajectory(mass_kg=m)
    px, py, pz = x0, y0, z_s + h0
    vx, vy, vz = v0
    t = 0.0
    if h0 > 0:
        mode = "vuelo"
    else:
        n = _normal(surf, px, py)
        vn = vx * n[0] + vy * n[1] + vz * n[2]
        if vn > 0:
            mode = "vuelo"
        else:
            vx, vy, vz = vx - vn * n[0], vy - vn * n[1], vz - vn * n[2]
            mode = "contacto"
    e0 = 0.5 * m * (vx * vx + vy * vy + vz * vz) + m * g * pz
    next_sample = 0.0

    def record(force: bool = False) -> None:
        nonlocal next_sample
        if force or t >= next_sample - 1e-12:
            tr.t.append(t); tr.x.append(px); tr.y.append(py); tr.z.append(pz)
            tr.speed.append(math.sqrt(vx * vx + vy * vy + vz * vz)); tr.mode.append(mode)
            while next_sample <= t + 1e-12:
                next_sample += cfg.sample_dt

    record(True)
    same_instant = 0
    reason = "tiempo_maximo"
    dt = cfg.dt
    chk_t, chk_x, chk_y, chk_z, win_v, win_d = 0.0, px, py, pz, 0.0, 0.0
    while t < cfg.t_max:
        if t - chk_t >= STAGNATION_WINDOW_S:
            if mode == "contacto" and win_d < STAGNATION_DIST_M and win_v < STAGNATION_VMAX_M_S:
                vx = vy = vz = 0.0
                reason = "detenido_en_depresion"
                break
            chk_t, chk_x, chk_y, chk_z, win_v, win_d = t, px, py, pz, 0.0, 0.0
        sp_now = math.sqrt(vx * vx + vy * vy + vz * vz)
        win_v = max(win_v, sp_now)
        win_d = max(win_d, math.sqrt((px - chk_x) ** 2 + (py - chk_y) ** 2 + (pz - chk_z) ** 2))
        tr.steps += 1
        if check_cancel and tr.steps % 2000 == 0:
            check_cancel()
        ox, oy, oz = px, py, pz
        if mode == "vuelo":
            nx_, ny_, nz_ = px + vx * dt, py + vy * dt, pz + vz * dt - 0.5 * g * dt * dt
            if not surf.inside(nx_, ny_):
                px, py, pz, vz = nx_, ny_, nz_, vz - g * dt
                t += dt
                reason = "sale_del_area"
                break
            s = surf.height(nx_, ny_)
            if not math.isfinite(s):
                reason = "sin_dato"
                break
            if nz_ >= s:
                px, py, pz, vz = nx_, ny_, nz_, vz - g * dt
                t += dt
                same_instant = 0
            else:
                lo, hi = 0.0, dt          # f(lo) ≥ 0 > f(hi)
                for _ in range(BISECTION_ITERS):
                    mid = 0.5 * (lo + hi)
                    zm = pz + vz * mid - 0.5 * g * mid * mid
                    if zm - surf.height(px + vx * mid, py + vy * mid) >= 0:
                        lo = mid
                    else:
                        hi = mid
                tau = lo
                px, py = px + vx * tau, py + vy * tau
                pz_free = pz + vz * tau - 0.5 * g * tau * tau
                vz = vz - g * tau
                s = surf.height(px, py)
                tr.penetration_max_m = max(tr.penetration_max_m, s - pz_free)
                pz = s
                t += tau
                n = _normal(surf, px, py)
                vn = vx * n[0] + vy * n[1] + vz * n[2]
                same_instant = same_instant + 1 if tau < 1e-9 else 0
                if vn < 0:
                    sp_before = math.sqrt(vx * vx + vy * vy + vz * vz)
                    tx, ty, tz = vx - vn * n[0], vy - vn * n[1], vz - vn * n[2]
                    vt = math.sqrt(tx * tx + ty * ty + tz * tz)
                    vn_out = -cfg.restitution_n * vn
                    vt_new = max(0.0, vt - cfg.mu_impact * (1 + cfg.restitution_n) * (-vn))
                    k = vt_new / vt if vt > 0 else 0.0
                    if vn_out < cfg.v_min_bounce or same_instant > MAX_IMPACTS_PER_INSTANT:
                        vx, vy, vz = tx * k, ty * k, tz * k
                        mode = "contacto"
                    else:
                        vx, vy, vz = vn_out * n[0] + tx * k, vn_out * n[1] + ty * k, vn_out * n[2] + tz * k
                    sp_after = math.sqrt(vx * vx + vy * vy + vz * vz)
                    tr.impacts.append({"t": round(t, 6), "x": px, "y": py, "z": pz,
                                       "vn_m_s": round(-vn, 6), "v_antes_m_s": round(sp_before, 6),
                                       "v_despues_m_s": round(sp_after, 6),
                                       "e_antes_kj": round(0.5 * m * sp_before ** 2 / 1000, 6),
                                       "e_despues_kj": round(0.5 * m * sp_after ** 2 / 1000, 6),
                                       "pasa_a": mode})
        else:  # contacto: rodar/deslizar sobre la superficie
            n = _normal(surf, px, py)
            gn = -g * n[2]                                   # componente normal de la gravedad (< 0)
            gtx, gty, gtz = -gn * n[0], -gn * n[1], -g - gn * n[2]
            gt = math.sqrt(gtx * gtx + gty * gty + gtz * gtz)
            fr = cfg.mu_roll * abs(gn)
            sp = math.sqrt(vx * vx + vy * vy + vz * vz)
            if sp < cfg.v_stop and gt <= fr:
                vx = vy = vz = 0.0
                reason = "detenido"
                break
            if sp > 1e-12:
                ux, uy, uz = vx / sp, vy / sp, vz / sp
            else:
                ux, uy, uz = gtx / gt, gty / gt, gtz / gt
            ax, ay, az = gtx - fr * ux, gty - fr * uy, gtz - fr * uz
            nvx, nvy, nvz = vx + ax * dt, vy + ay * dt, vz + az * dt
            if sp > 1e-12 and nvx * vx + nvy * vy + nvz * vz < 0:   # la fricción no invierte el movimiento
                nvx = nvy = nvz = 0.0
            # ¿despega? la superficie cae por debajo de la trayectoria balística desde aquí
            fx, fy, fz = px + vx * dt, py + vy * dt, pz + vz * dt - 0.5 * g * dt * dt
            if surf.inside(fx, fy):
                sf = surf.height(fx, fy)
                if math.isfinite(sf) and sf < fz - PENETRATION_TOL_M:
                    px, py, pz, vz = fx, fy, fz, vz - g * dt
                    mode = "vuelo"
                    t += dt
                    tr.path_length_m += math.sqrt((px - ox) ** 2 + (py - oy) ** 2 + (pz - oz) ** 2)
                    _audit(tr, m, g, e0, px, py, pz, vx, vy, vz, surf)
                    record()
                    continue
            qx, qy = px + nvx * dt, py + nvy * dt
            if not surf.inside(qx, qy):
                px, py = qx, qy
                vx, vy, vz = nvx, nvy, nvz
                t += dt
                reason = "sale_del_area"
                break
            s = surf.height(qx, qy)
            if not math.isfinite(s):
                reason = "sin_dato"
                break
            e_prev = 0.5 * m * (vx * vx + vy * vy + vz * vz) + m * g * pz
            px, py, pz = qx, qy, s
            n2 = _normal(surf, px, py)
            vn2 = nvx * n2[0] + nvy * n2[1] + nvz * n2[2]
            vx, vy, vz = nvx - vn2 * n2[0], nvy - vn2 * n2[1], nvz - vn2 * n2[2]
            # Al ajustar la posición a una celda de otra inclinación (cambio cóncavo) la energía potencial puede
            # subir unos milímetros: se compensa reduciendo la cinética, de modo que la energía NUNCA aumenta.
            ke = 0.5 * m * (vx * vx + vy * vy + vz * vz)
            excess = ke + m * g * pz - e_prev
            if excess > 0:
                tr.dissipative_corrections += 1
                k = math.sqrt(max(0.0, ke - excess) / ke) if ke > 0 else 0.0
                vx, vy, vz = vx * k, vy * k, vz * k
            t += dt
        tr.path_length_m += math.sqrt((px - ox) ** 2 + (py - oy) ** 2 + (pz - oz) ** 2)
        _audit(tr, m, g, e0, px, py, pz, vx, vy, vz, surf)
        record()
    tr.end_reason = reason
    record(True)
    return tr


def _audit(tr: Trajectory, m, g, e0, px, py, pz, vx, vy, vz, surf: Surface) -> None:
    e = 0.5 * m * (vx * vx + vy * vy + vz * vz) + m * g * pz
    gain = e - e0
    if gain > tr.energy_gain_max_j:
        tr.energy_gain_max_j = gain


def energy_gain_ok(tr: Trajectory, g: float) -> bool:
    """La energía mecánica no puede crecer más que la tolerancia (relativa a m·g·1 m)."""
    return tr.energy_gain_max_j <= max(ENERGY_TOL_REL * tr.mass_kg * g * 1000, 1e-6 * tr.mass_kg * g)
