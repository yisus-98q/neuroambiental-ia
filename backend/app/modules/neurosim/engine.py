"""NEUROSIM · escenario de lluvia sobre el mundo por capas: orquesta world + hydro, aplica los límites del perfil
de hardware y produce fotogramas para el visor y métricas verificables (balance de masa incluido).

Fotogramas: profundidad de agua en cm como uint16 (máx. 655 m) por celda, en base64 (fila mayor). El visor puede
interpolar entre fotogramas SOLO visualmente; los valores de tablas y métricas son los calculados aquí.
"""
from __future__ import annotations

import base64
import time
from collections.abc import Callable

import numpy as np

from app.modules.neurosim import hydro as hy
from app.modules.neurosim import materials as mat
from app.modules.neurosim import world as wd

MODEL = ("Lluvia (hietograma declarado) → infiltración a tasa Ks hasta saturar el suelo → flujo superficial "
         "local-inercial (Bates et al. 2010; de Almeida et al. 2012) con Manning por material y vegetación.")
LIMITATIONS = [
    "Terreno SINTÉTICO: no representa ningún lugar real.",
    "Parámetros de materiales típicos de literatura (Chow 1959; Engman 1986; Rawls et al. 1982), no calibrados.",
    "La aproximación local-inercial desprecia la advección: es adecuada para escorrentía e inundación graduales, "
    "pero RETRASA los frentes rápidos (rotura de presa: el frente avanza ~1/3 de la solución de Ritter). "
    "Para huaycos y aluviones use los eventos (solucionador completo de aguas someras, /api/neurosim/evento).",
    "Infiltración a tasa constante (límite inferior de Green-Ampt, sin succión); sin evaporación ni flujo subsuperficial.",
    "Todo resultado es «simulado»: no es una predicción ni una alerta.",
]
LIMITS = {  # por perfil de hardware: lado máximo del dominio (celdas), minutos simulados, fotogramas
    "ligero": {"n_max": 128, "min_max": 120, "frames_max": 30},
    "estandar": {"n_max": 256, "min_max": 360, "frames_max": 40},
    "potente": {"n_max": 512, "min_max": 720, "frames_max": 60},
}
DEFAULTS = {"n": 128, "celda_m": 10.0, "semilla": 7, "intensidad_mm_h": 40.0, "duracion_lluvia_min": 60.0,
            "duracion_total_min": 120.0, "hietograma": "constante", "contorno": "abierto", "fotogramas": 30,
            "reforestacion": 0.0}


class EngineError(ValueError):
    pass


def _b64_u16(a: np.ndarray) -> str:
    return base64.b64encode(np.clip(np.rint(a), 0, 65535).astype("<u2").tobytes()).decode("ascii")


def validate(params: dict | None, profile: str) -> dict:
    p = {**DEFAULTS, **(params or {})}
    lim = LIMITS.get(profile, LIMITS["ligero"])
    try:
        p["n"] = int(p["n"])
        p["semilla"] = int(p["semilla"])
        p["fotogramas"] = int(p["fotogramas"])
        for k in ("celda_m", "intensidad_mm_h", "duracion_lluvia_min", "duracion_total_min", "reforestacion"):
            p[k] = float(p[k])
    except (TypeError, ValueError) as exc:
        raise EngineError(f"Parámetro no numérico: {exc}") from exc
    if p["n"] % wd.CHUNK or not wd.CHUNK <= p["n"] <= lim["n_max"]:
        raise EngineError(f"El perfil «{profile}» admite dominios de {wd.CHUNK} a {lim['n_max']} celdas por lado, "
                          f"en múltiplos de {wd.CHUNK}.")
    if not 1.0 <= p["celda_m"] <= 100.0:
        raise EngineError("El tamaño de celda debe estar entre 1 y 100 m.")
    if not 0.0 <= p["intensidad_mm_h"] <= 300.0:
        raise EngineError("La intensidad de lluvia debe estar entre 0 y 300 mm/h.")
    if not 0.0 < p["duracion_total_min"] <= lim["min_max"]:
        raise EngineError(f"El perfil «{profile}» admite hasta {lim['min_max']} minutos simulados.")
    if not 0.0 <= p["duracion_lluvia_min"] <= p["duracion_total_min"]:
        raise EngineError("La lluvia no puede durar más que la simulación.")
    if not 2 <= p["fotogramas"] <= lim["frames_max"]:
        raise EngineError(f"Los fotogramas deben estar entre 2 y {lim['frames_max']}.")
    if not 0 <= p["semilla"] <= 10_000:
        raise EngineError("Semilla fuera de rango (0–10 000).")
    if not 0.0 <= p["reforestacion"] <= 1.0:
        raise EngineError("La reforestación debe estar entre 0 y 1.")
    if p["contorno"] not in ("cerrado", "abierto"):
        raise EngineError("Contorno desconocido: use «cerrado» o «abierto».")
    if p["hietograma"] not in ("constante", "triangular"):
        raise EngineError("Hietograma desconocido: use «constante» o «triangular».")
    return p


def estimate_mb(n: int, frames: int) -> float:
    """Memoria aproximada: ~14 capas float64 de trabajo + fotogramas uint16 (con base64)."""
    return (14 * 8 * n * n + 2 * frames * 2 * n * n * 1.4) / 2**20 + 20


def run_rain(params: dict | None, profile: str,
             progress: Callable[[float, str], None] | None = None,
             cancel: Callable[[], None] | None = None,
             observer: Callable[[float, float, np.ndarray, np.ndarray], None] | None = None) -> dict:
    """observer(t, dt, h, v): se llama tras cada paso con la profundidad (m) y la velocidad (m/s) por celda
    (lo usan las viviendas y la evacuación de la fase 6)."""
    p = validate(params, profile)
    w = wd.build_valley(p["n"], p["celda_m"], p["semilla"])
    if p["reforestacion"]:
        wd.apply_reforestation(w, p["reforestacion"])
    dx = w.cell_m
    manning = mat.effective_manning(w.material, w.veg)
    ks = np.array([m.ks_m_s for m in mat.MATERIALS])[w.material]
    porosity = np.array([m.porosidad_efectiva for m in mat.MATERIALS])[w.material]
    storage_cap = w.soil_depth * porosity
    rain = hy.hyetograph(p["hietograma"], p["intensidad_mm_h"], p["duracion_lluvia_min"] * 60.0)
    s = hy.WaterState.dry(w.z.shape)

    total_s = p["duracion_total_min"] * 60.0
    frame_times = np.linspace(0.0, total_s, p["fotogramas"])
    frames, series = [], []
    h_max = np.zeros_like(s.h)
    v_max = np.zeros_like(s.h)
    t, steps, k = 0.0, 0, 0
    t0 = time.perf_counter()
    while k < len(frame_times):
        if t >= frame_times[k] - 1e-9:
            frames.append(_b64_u16(s.h * 100.0))
            series.append({"t_min": round(t / 60.0, 2), "agua_m3": round(float(s.h.sum()) * dx * dx, 1),
                           "salida_m3": round(s.volumes["salida_m3"], 1),
                           "area_mojada_m2": float((s.h > 0.05).sum()) * dx * dx,
                           "h_max_m": round(float(s.h.max()), 3)})
            k += 1
            if progress:
                progress(k / len(frame_times), f"{t / 60:.0f} de {total_s / 60:.0f} min simulados")
            continue
        dt = min(hy.cfl_dt(s.h, dx), frame_times[k] - t)
        hy.step(s, w.z, manning, dx, dt, rain(t), ks, storage_cap, p["contorno"])
        t += dt
        if observer:
            observer(t, dt, s.h, hy.cell_velocity(s))
        steps += 1
        if steps % 50 == 0:
            np.maximum(h_max, s.h, out=h_max)
            np.maximum(v_max, hy.cell_velocity(s), out=v_max)
            if cancel:
                cancel()
    np.maximum(h_max, s.h, out=h_max)
    np.maximum(v_max, hy.cell_velocity(s), out=v_max)
    balance = hy.mass_balance(s, 0.0, dx)
    saturated = float((s.infiltrated >= storage_cap - 1e-9)[storage_cap > 0].mean()) if (storage_cap > 0).any() else 0.0
    return {
        "modelo": MODEL, "estado": wd.STATUS, "procedencia": "simulado", "limitaciones": LIMITATIONS,
        "parametros": p, "perfil": profile, "n": w.n, "celda_m": dx,
        "fotogramas": {"codificacion": "uint16 little-endian, cm, fila mayor, base64", "tiempos_min":
                       [round(x / 60.0, 2) for x in frame_times], "h_cm": frames},
        "serie": series,
        "maximos": {"h_cm": _b64_u16(h_max * 100.0), "v_cm_s": _b64_u16(v_max * 100.0),
                    "nota": "Máximos muestreados cada 50 pasos y al final (pueden subestimar picos breves)."},
        "resumen": {"h_max_m": round(float(h_max.max()), 3), "v_max_m_s": round(float(v_max.max()), 3),
                    "area_inundada_10cm_m2": float((h_max > 0.10).sum()) * dx * dx,
                    "fraccion_suelo_saturado": round(saturated, 4)},
        "balance_masa": {k2: (round(v, 3) if isinstance(v, float) and k2 != "error_relativo" else v)
                         for k2, v in balance.items()},
        "calculo": {"pasos": steps, "dt_medio_s": round(total_s / max(steps, 1), 3),
                    "tiempo_s": round(time.perf_counter() - t0, 2)},
    }
