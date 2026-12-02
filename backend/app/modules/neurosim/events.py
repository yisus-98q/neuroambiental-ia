"""NEUROSIM · eventos rápidos con el solucionador completo (swe.py):

- «aluvion»: desborde instantáneo de una laguna en la cabecera del valle (rotura de presa: liberación inmediata,
  el caso más desfavorable; no modela la erosión progresiva de la morrena). Reología «agua» o «detritos».
- «huayco»: lluvia → saturación del suelo → talud infinito (stability.py) → las celdas con FS < 1 se movilizan
  con todo su espesor de suelo como flujo de detritos (Voellmy). Deja la cicatriz en el terreno.

Salidas: fotogramas de profundidad, máximos de profundidad y velocidad, tiempo de llegada, presión dinámica
máxima p = ρ·v² (indicador de impacto; ρ declarada), balance de masa. Todo «simulado», no calibrado.
"""
from __future__ import annotations

import base64
import time
from collections.abc import Callable

import numpy as np

from app.modules.neurosim import materials as mat
from app.modules.neurosim import sediment as sedm
from app.modules.neurosim import stability as stab
from app.modules.neurosim import swe
from app.modules.neurosim import world as wd

RHO = {"agua": 1000.0, "detritos": 2000.0}   # kg/m³; detritos: 1800–2300 típico (Iverson 1997, Rev. Geophys.)
ARRIVAL_H = 0.10                             # m: umbral para el tiempo de llegada
NO_ARRIVAL = 65535

LIMITATIONS = [
    "Terreno SINTÉTICO y parámetros de literatura NO calibrados: no representa ningún lugar ni evento real.",
    "Solucionador de primer orden (HLL + reconstrucción hidrostática de Chen y Noelle 2017): difunde los frentes; "
    "en la rotura de presa de Ritter el frente llega al ~81 % de la distancia analítica (perfil con error L1 < 1 %).",
    "Fluido equivalente de una sola fase (Voellmy): sin segregación de bloques ni presión de poros variable; "
    "no incorpora material del lecho durante el recorrido.",
    "Erosión (opcional, solo con reología «agua»): una clase de grano en suspensión, tasas típicas no "
    "calibradas; el sedimento no cambia el volumen ni la densidad del agua.",
    "Aluvión: liberación instantánea de toda la laguna (caso desfavorable), sin erosión progresiva de la morrena.",
    "Huayco: estabilidad por talud infinito, saturación sin flujo lateral subsuperficial; cada celda con FS < 1 "
    "se moviliza entera. No es un estudio geotécnico.",
    "La presión dinámica ρ·v² es un indicador de impacto, no una evaluación estructural.",
    "Todo resultado es «simulado»: no es una predicción ni una alerta.",
]
LIMITS = {   # el solucionador completo es más caro que el local-inercial
    "ligero": {"n_max": 64, "min_max": 20, "frames_max": 20},
    "estandar": {"n_max": 128, "min_max": 30, "frames_max": 30},
    "potente": {"n_max": 256, "min_max": 60, "frames_max": 40},
}
DEFAULTS = {"evento": "aluvion", "n": 64, "celda_m": 10.0, "semilla": 7, "duracion_min": 15.0, "fotogramas": 20,
            "contorno": "abierto", "reologia": "detritos", "mu": 0.12, "xi": 500.0,
            "volumen_laguna_m3": 200_000.0, "lluvia_mm_h": 40.0, "lluvia_h": 6.0, "saturacion": None,
            "erosion": False, "reforestacion": 0.0, "drenaje": 0.0}


class EventError(ValueError):
    pass


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.clip(np.rint(a), 0, 65535).astype("<u2").tobytes()).decode("ascii")


def validate(params: dict | None, profile: str) -> dict:
    p = {**DEFAULTS, **(params or {})}
    lim = LIMITS.get(profile, LIMITS["ligero"])
    try:
        for k in ("n", "semilla", "fotogramas"):
            p[k] = int(p[k])
        for k in ("celda_m", "duracion_min", "mu", "xi", "volumen_laguna_m3", "lluvia_mm_h", "lluvia_h",
                  "reforestacion", "drenaje"):
            p[k] = float(p[k])
        if p["saturacion"] is not None:
            p["saturacion"] = float(p["saturacion"])
    except (TypeError, ValueError) as exc:
        raise EventError(f"Parámetro no numérico: {exc}") from exc
    if p["evento"] not in ("aluvion", "huayco"):
        raise EventError("Evento desconocido: use «aluvion» o «huayco».")
    if p["reologia"] not in ("agua", "detritos"):
        raise EventError("Reología desconocida: use «agua» o «detritos».")
    if p["evento"] == "huayco":
        p["reologia"] = "detritos"
    if not (0.0 <= p["reforestacion"] <= 1.0 and 0.0 <= p["drenaje"] <= 0.9):
        raise EventError("Medidas fuera de rango: reforestación 0–1 y drenaje 0–0,9 (fracción de saturación evitada).")
    if not isinstance(p["erosion"], bool):
        raise EventError("«erosion» debe ser verdadero o falso.")
    if p["erosion"] and p["reologia"] != "agua":
        raise EventError("La erosión del lecho solo está implementada con reología «agua» (el arrastre de lecho "
                         "por flujos de detritos no está modelado).")
    if p["contorno"] not in ("cerrado", "abierto"):
        raise EventError("Contorno desconocido: use «cerrado» o «abierto».")
    if p["n"] % wd.CHUNK or not wd.CHUNK <= p["n"] <= lim["n_max"]:
        raise EventError(f"El perfil «{profile}» admite eventos de {wd.CHUNK} a {lim['n_max']} celdas por lado "
                         f"(múltiplos de {wd.CHUNK}); el solucionador completo es más costoso que el de lluvia.")
    if not 1.0 <= p["celda_m"] <= 100.0:
        raise EventError("El tamaño de celda debe estar entre 1 y 100 m.")
    if not 0.0 < p["duracion_min"] <= lim["min_max"]:
        raise EventError(f"El perfil «{profile}» admite eventos de hasta {lim['min_max']} minutos.")
    if not 2 <= p["fotogramas"] <= lim["frames_max"]:
        raise EventError(f"Los fotogramas deben estar entre 2 y {lim['frames_max']}.")
    if not (0.0 <= p["mu"] <= 0.6 and 50.0 <= p["xi"] <= 5000.0):
        raise EventError("Voellmy fuera del rango de literatura: μ en 0–0,6 y ξ en 50–5000 m/s².")
    if not 1e3 <= p["volumen_laguna_m3"] <= 5e7:
        raise EventError("El volumen de la laguna debe estar entre 1 000 y 50 000 000 m³.")
    if not (0.0 <= p["lluvia_mm_h"] <= 300.0 and 0.0 <= p["lluvia_h"] <= 72.0):
        raise EventError("Lluvia fuera de rango: 0–300 mm/h y 0–72 h.")
    if p["saturacion"] is not None and not 0.0 <= p["saturacion"] <= 1.0:
        raise EventError("La saturación debe estar entre 0 y 1.")
    if not 0 <= p["semilla"] <= 10_000:
        raise EventError("Semilla fuera de rango (0–10 000).")
    return p


def estimate_mb(n: int, frames: int) -> float:
    return (30 * 8 * n * n + frames * 2 * n * n * 1.4) / 2**20 + 30


def _lake(w: wd.World, volume: float) -> np.ndarray:
    """Laguna en la cabecera del valle: celdas a < 0,1·n del punto del cauce en la fila 0,1·n; nivel de agua
    horizontal ajustado por bisección para que el volumen sea exactamente el pedido."""
    n = w.n
    r0 = max(2, int(0.1 * n))
    cols = np.nonzero(w.material[r0] == mat.INDEX["cauce"])[0]
    j0 = int(cols.mean()) if cols.size else n // 2
    ii, jj = np.mgrid[0:n, 0:n]
    mask = np.hypot(ii - r0, jj - j0) < max(3.0, 0.1 * n)
    zmin = float(w.z[mask].min())
    lo, hi = zmin, zmin + 200.0
    area = w.cell_m ** 2
    if (np.maximum(hi - w.z, 0) * mask).sum() * area < volume:
        raise EventError("La laguna no cabe en la cabecera de este dominio: reduzca el volumen o aumente el dominio.")
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if (np.maximum(mid - w.z, 0) * mask).sum() * area < volume:
            lo = mid
        else:
            hi = mid
    h = np.maximum(hi - w.z, 0) * mask
    return h * (volume / (h.sum() * area))         # ajuste final exacto del volumen


def run_event(params: dict | None, profile: str,
              progress: Callable[[float, str], None] | None = None,
              cancel: Callable[[], None] | None = None,
              observer: Callable[[float, float, np.ndarray, np.ndarray], None] | None = None) -> dict:
    """observer(t, dt, h, v): tras cada paso, profundidad (m) y velocidad (m/s) por celda (fase 6)."""
    p = validate(params, profile)
    w = wd.build_valley(p["n"], p["celda_m"], p["semilla"])
    if p["reforestacion"]:
        wd.apply_reforestation(w, p["reforestacion"])
    dx, n = w.cell_m, w.n
    z = w.z.copy()
    extra: dict = {}
    if p["evento"] == "aluvion":
        h0 = _lake(w, p["volumen_laguna_m3"])
        extra["laguna"] = {"volumen_m3": round(float(h0.sum()) * dx * dx, 1),
                           "profundidad_max_m": round(float(h0.max()), 2), "celdas": int((h0 > 0).sum())}
    else:
        m = (np.full(z.shape, p["saturacion"]) if p["saturacion"] is not None
             else stab.saturation_from_rain(w.material, w.soil_depth, p["lluvia_mm_h"], p["lluvia_h"]))
        m = m * (1.0 - p["drenaje"])                  # medida: drenaje de laderas (fracción de saturación evitada)
        fs = stab.factor_of_safety(z, dx, w.material, w.soil_depth, w.veg, m)
        unstable = fs < 1.0
        h0 = np.where(unstable, w.soil_depth, 0.0)
        z = z - h0                                    # cicatriz: el suelo movilizado deja el terreno
        extra["estabilidad"] = {
            "modo_saturacion": "fija" if p["saturacion"] is not None else "desde la lluvia",
            "saturacion_media": round(float(np.mean(m[w.soil_depth > 0])) if (w.soil_depth > 0).any() else 0.0, 3),
            "celdas_inestables": int(unstable.sum()),
            "celdas_margen_bajo": int(((fs >= 1.0) & (fs < 1.3)).sum()),
            "volumen_movilizado_m3": round(float(h0.sum()) * dx * dx, 1),
            # FS truncado (floor): un 0,995 no puede codificarse como 1,00 y parecer estable
            "fs_x100": _b64(np.floor(fs * 100.0)), "cicatriz_cm": _b64(h0 * 100.0),
            "metodo": "Talud infinito con filtración paralela (Skempton y DeLory 1957; Hammond et al. 1992)",
        }
    manning = mat.effective_manning(w.material, w.veg)
    fr = swe.Friction(p["reologia"], manning, p["mu"], p["xi"])
    sed = sedm.SedState.new(w.soil_depth, w.material) if p["erosion"] else None
    tau_c = sedm.tau_c_map(w.material) if sed else None
    s = swe.SweState.from_depth(h0)
    v0 = float(h0.sum()) * dx * dx

    total = p["duracion_min"] * 60.0
    times = np.linspace(0.0, total, p["fotogramas"])
    frames, series = [], []
    hmax, vmax = h0.copy(), np.zeros_like(h0)
    arrival = np.where(h0 > ARRIVAL_H, 0.0, np.inf)
    t, steps, k, t0 = 0.0, 0, 0, time.perf_counter()
    while k < len(times):
        if t >= times[k] - 1e-9:
            frames.append(_b64(s.h * 100.0))
            series.append({"t_min": round(t / 60.0, 2), "volumen_m3": round(float(s.h.sum()) * dx * dx, 1),
                           "salida_m3": round(s.volumes["salida_m3"], 1),
                           "area_afectada_m2": float((s.h > ARRIVAL_H).sum()) * dx * dx,
                           "v_max_m_s": round(float(swe.speed(s).max()), 2)})
            k += 1
            if progress:
                progress(k / len(times), f"{t / 60:.1f} de {total / 60:.0f} min de evento")
            continue
        if v0 == 0.0:                                 # nada que mover (p. ej. ninguna celda inestable)
            t = times[k]
            continue
        dt = min(swe.cfl_dt(s, dx), times[k] - t)
        c_old = sedm.concentration(sed, s.h) if sed else None
        swe.step(s, z, fr, dx, dt, p["contorno"])
        if sed:
            sedm.step(sed, c_old, s.h, swe.speed(s), s.fx, s.fy, z, manning, tau_c, dt, dx)
        t += dt
        steps += 1
        spd = swe.speed(s)
        np.maximum(hmax, s.h, out=hmax)
        np.maximum(vmax, spd, out=vmax)
        if observer:
            observer(t, dt, s.h, spd)
        arrival = np.where(np.isinf(arrival) & (s.h > ARRIVAL_H), t, arrival)
        if steps % 100 == 0:
            if cancel:
                cancel()
            if not np.isfinite(s.h).all():
                raise EventError("Inestabilidad numérica: reduzca la resolución o revise los parámetros.")
    if sed:
        sb = sedm.balance(sed, dx)
        extra["erosion"] = {
            "metodo": "Exceso de esfuerzo cortante (Partheniades 1965) + depósito w_s·C + Exner; una clase de grano",
            "erosionado_m3": round(sb["erosionado_solido_m3"] / (1 - sedm.POROSITY), 1),
            "depositado_m3": round(sb["depositado_solido_m3"] / (1 - sedm.POROSITY), 1),
            "en_suspension_solido_m3": round(sb["suspension_solido_m3"], 2),
            "salida_solido_m3": round(sb["salida_solido_m3"], 2),
            "socavacion_max_m": round(float(-sed.dz.min()), 3), "deposito_max_m": round(float(sed.dz.max()), 3),
            "error_relativo_sedimento": sb["error_relativo"],
            "cambio_lecho_cm": _b64(sed.dz * 100.0 + 32768.0),
            "codificacion_cambio": "uint16 = cm + 32768 (valores < 32768 = erosión)",
        }
    rho = RHO[p["reologia"]]
    pmax_kpa = rho * vmax ** 2 / 1000.0
    bal = swe.mass_balance(s, v0, dx)
    return {
        "evento": p["evento"], "estado": wd.STATUS, "procedencia": "simulado", "limitaciones": LIMITATIONS,
        "modelo": (f"Aguas someras completas 2D (HLL + Chen y Noelle 2017), reología «{p['reologia']}» "
                   + ("(Voellmy 1955: μ = %.2f, ξ = %.0f m/s²)" % (p["mu"], p["xi"]) if p["reologia"] == "detritos"
                      else "(Manning por material y vegetación)")),
        "parametros": p, "perfil": profile, "n": n, "celda_m": dx, **extra,
        "fotogramas": {"codificacion": "uint16 little-endian, cm, fila mayor, base64",
                       "tiempos_min": [round(x / 60.0, 2) for x in times], "h_cm": frames},
        "serie": series,
        "maximos": {"h_cm": _b64(hmax * 100.0), "v_cm_s": _b64(vmax * 100.0),
                    "llegada_s": _b64(np.where(np.isinf(arrival), NO_ARRIVAL, arrival)),
                    "presion_kpa": _b64(pmax_kpa),
                    "nota": f"Máximos en cada paso. Llegada: primer instante con h > {ARRIVAL_H} m "
                            f"({NO_ARRIVAL} = no llega). Presión dinámica ρ·v² con ρ = {rho:.0f} kg/m³."},
        "resumen": {"volumen_inicial_m3": round(v0, 1), "h_max_m": round(float(hmax.max()), 2),
                    "v_max_m_s": round(float(vmax.max()), 2), "presion_max_kpa": round(float(pmax_kpa.max()), 1),
                    "area_afectada_m2": float((hmax > ARRIVAL_H).sum()) * dx * dx,
                    "alcance_filas": int(np.nonzero((hmax > ARRIVAL_H).any(axis=1))[0].max()) if (hmax > ARRIVAL_H).any() else 0},
        "balance_masa": {kk: (round(vv, 3) if isinstance(vv, float) and not kk.startswith("error") else vv)
                         for kk, vv in bal.items()},
        "calculo": {"pasos": steps, "tiempo_s": round(time.perf_counter() - t0, 2)},
    }
