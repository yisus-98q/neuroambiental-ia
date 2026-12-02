"""NEUROSIM · escenarios de prevención A/B/C sobre el MISMO terreno, caserío y evento:

  A · Sin medidas: la evacuación empieza tras un retraso de reacción (la población se entera tarde).
  B · Alerta temprana: misma física que A; la evacuación empieza al recibir la alerta (antes).
  C · Alerta temprana + medidas físicas: se RECALCULA la física con medidas que cambian los parámetros del modelo:
      lluvia  → reforestación de laderas (más rugosidad: escorrentía más lenta);
      aluvión → desagüe preventivo de la laguna (menos volumen; p. ej. sifonamiento o túneles de desagüe);
      huayco  → reforestación (cohesión de raíces) + drenaje de laderas (menos saturación).
Las medidas actúan sobre parámetros físicos declarados; su magnitud es hipotética, no un diseño de obra.
Una visualización favorable NO demuestra que un lugar sea seguro.
"""
from __future__ import annotations

import base64
from collections.abc import Callable

import numpy as np

from app.modules.neurosim import engine, events
from app.modules.neurosim import evacuation as evac
from app.modules.neurosim import housing
from app.modules.neurosim import world as wd

DEFAULTS = {"tipo": "aluvion", "n": 64, "semilla": 7, "viviendas": 30, "retraso_min": 10.0, "alerta_min": 0.0,
            "reforestacion_c": 0.5, "desague_c": 0.5, "drenaje_c": 0.5, "simulacion": {}}
NOTE = ("Escenarios comparables: mismo terreno, caserío y evento. Las medidas tienen magnitudes hipotéticas; el daño "
        "es potencial e ilustrativo y la evacuación es un modelo simplificado (sin congestión, sin búsqueda de "
        "rutas por la población). Una visualización favorable no demuestra que un lugar sea seguro.")


class ScenarioError(ValueError):
    pass


def _b64_mask(a: np.ndarray) -> str:
    return base64.b64encode(a.astype("<u2").tobytes()).decode("ascii")


def validate(params: dict | None) -> dict:
    p = {**DEFAULTS, **(params or {})}
    if p["tipo"] not in ("lluvia", "aluvion", "huayco"):
        raise ScenarioError("Tipo desconocido: use «lluvia», «aluvion» o «huayco».")
    try:
        p["n"], p["semilla"], p["viviendas"] = int(p["n"]), int(p["semilla"]), int(p["viviendas"])
        for k in ("retraso_min", "alerta_min", "reforestacion_c", "desague_c", "drenaje_c"):
            p[k] = float(p[k])
    except (TypeError, ValueError) as exc:
        raise ScenarioError(f"Parámetro no numérico: {exc}") from exc
    if not isinstance(p["simulacion"], dict):
        raise ScenarioError("«simulacion» debe ser un objeto con los parámetros del evento.")
    clash = {"n", "semilla", "evento", "reforestacion", "drenaje"} & set(p["simulacion"])
    if clash:
        raise ScenarioError(f"Defina {sorted(clash)} a nivel del escenario (n, semilla, tipo) o como medidas de C, "
                            "no dentro de «simulacion».")
    if not 1 <= p["viviendas"] <= 60:
        raise ScenarioError("El caserío admite de 1 a 60 viviendas.")
    if not 0.0 <= p["alerta_min"] <= p["retraso_min"] <= 120.0:
        raise ScenarioError("Tiempos: 0 ≤ alerta ≤ retraso de reacción ≤ 120 min.")
    if not (0.0 <= p["reforestacion_c"] <= 1.0 and 0.0 <= p["desague_c"] <= 0.9 and 0.0 <= p["drenaje_c"] <= 0.9):
        raise ScenarioError("Medidas de C fuera de rango: reforestación 0–1, desagüe 0–0,9, drenaje 0–0,9.")
    return p


def _measures(p: dict) -> tuple[dict, str]:
    if p["tipo"] == "lluvia":
        return {"reforestacion": p["reforestacion_c"]}, f"reforestación +{p['reforestacion_c']:.0%} de cobertura"
    if p["tipo"] == "aluvion":
        return {"desague": p["desague_c"]}, f"desagüe preventivo del {p['desague_c']:.0%} del volumen de la laguna"
    return ({"reforestacion": p["reforestacion_c"], "drenaje": p["drenaje_c"]},
            f"reforestación +{p['reforestacion_c']:.0%} y drenaje que evita el {p['drenaje_c']:.0%} de la saturación")


def _simulate(p: dict, profile: str, extra: dict, progress, cancel) -> tuple[dict, evac.HazardTracker]:
    sim = {**p["simulacion"], "n": p["n"], "semilla": p["semilla"]}
    if p["tipo"] == "lluvia":
        sim.update({k: v for k, v in extra.items() if k == "reforestacion"})
        q = engine.validate(sim, profile)
        tr = evac.HazardTracker((q["n"], q["n"]), "agua")
        return engine.run_rain(q, profile, progress, cancel, observer=tr), tr
    sim["evento"] = p["tipo"]
    q = events.validate(sim, profile)
    if "desague" in extra:
        q["volumen_laguna_m3"] = max(1e3, q["volumen_laguna_m3"] * (1.0 - extra["desague"]))
    for k in ("reforestacion", "drenaje"):
        if k in extra:
            q[k] = extra[k]
    tr = evac.HazardTracker((q["n"], q["n"]), q["reologia"])
    return events.run_event(q, profile, progress, cancel, observer=tr), tr


def _summary(assess: list[dict], routes: list[dict], houses: list[dict]) -> dict:
    lv = [0] * len(housing.LEVELS)
    for a in assess:
        lv[a["nivel"]] += 1
    by_id = {h["id"]: h for h in houses}
    ppl = {"adultos": {"total": 0, "a_salvo": 0}, "ninos": {"total": 0, "a_salvo": 0}}
    times = []
    for r in routes:
        h = by_id[r["id"]]
        ok = r["estado"] == "llega"
        for g, k in (("adultos", "adultos"), ("ninos", "ninos")):
            ppl[g]["total"] += h[k]
            ppl[g]["a_salvo"] += h[k] if ok else 0
        if ok:
            times.append(r["tiempo_min"])
    return {"viviendas_por_dano": dict(zip(housing.LEVELS, lv, strict=True)), "personas": ppl,
            "hogares_que_llegan": sum(r["estado"] == "llega" for r in routes),
            "hogares_atrapados": sum(r["estado"] == "atrapado" for r in routes),
            "hogares_sin_ruta_a_tiempo": sum(r["estado"] == "no llega" for r in routes),
            "tiempo_evacuacion_mediana_min": float(np.median(times)) if times else None,
            "tiempo_evacuacion_max_min": float(max(times)) if times else None}


def run(params: dict | None, profile: str, progress: Callable[[float, str], None] | None = None,
        cancel: Callable[[], None] | None = None) -> dict:
    p = validate(params)
    w = wd.build_valley(p["n"], float(p["simulacion"].get("celda_m", 10.0)), p["semilla"])
    houses = housing.place_houses(w, p["viviendas"], p["semilla"])
    if not houses:
        raise ScenarioError("No hay terreno apto para ubicar viviendas en este dominio.")
    extra_c, measures_txt = _measures(p)

    def prog(lo, hi):
        return (lambda f, d: progress(lo + (hi - lo) * f, d)) if progress else None
    base, tr_a = _simulate(p, profile, {}, prog(0.0, 0.5), cancel)
    meas, tr_c = _simulate(p, profile, extra_c, prog(0.5, 1.0), cancel)
    fluid = tr_a.fluid
    rho = events.RHO.get(fluid, 1000.0)
    z = w.z                                              # terreno para caminar (sin la cicatriz del huayco)

    out_s = {}
    defs = (("A", "A · Sin medidas", tr_a, p["retraso_min"], "base",
             f"Evacuación espontánea {p['retraso_min']:.0f} min después del inicio del evento; sin obras."),
            ("B", "B · Alerta temprana", tr_a, p["alerta_min"], "base",
             f"Alerta temprana: la evacuación empieza a los {p['alerta_min']:.0f} min; misma física que A."),
            ("C", "C · Alerta + medidas físicas", tr_c, p["alerta_min"], "medidas",
             f"Alerta temprana (a los {p['alerta_min']:.0f} min) y {measures_txt}."))
    safe_masks = {}
    for key, name, tr, t_start_min, sim_key, desc in defs:
        ass = housing.assess(houses, fluid, tr.hmax, tr.vmax, tr.hvmax, tr.dur_s, rho)
        routes, safe = evac.evacuate(houses, z, w.material, w.cell_m, tr, t_start_min * 60.0)
        safe_masks[sim_key] = safe
        out_s[key] = {"nombre": name, "descripcion": desc, "simulacion": sim_key, "inicio_evacuacion_min": t_start_min,
                      "viviendas": ass, "rutas": routes, "resumen": _summary(ass, routes, houses)}
    return {
        "tipo": p["tipo"], "estado": wd.STATUS, "procedencia": "simulado", "nota": NOTE,
        "aviso_viviendas": housing.DISCLAIMER, "fuentes_evacuacion": evac.SOURCES,
        "umbrales_personas": {"ninos": {"h_m": evac.THRESH["ninos"][0], "hv_m2_s": evac.THRESH["ninos"][1]},
                              "adultos": {"h_m": evac.THRESH["adultos"][0], "hv_m2_s": evac.THRESH["adultos"][1]},
                              "detritos_h_m": evac.DEBRIS_H, "velocidad_ninos": evac.CHILD_SPEED},
        "parametros": p, "medidas_c": measures_txt, "tipologias": housing.types_table(),
        "caserio": houses,
        "zonas_seguras": {k: _b64_mask(v) for k, v in safe_masks.items()},
        "simulaciones": {"base": base, "medidas": meas},
        "escenarios": out_s,
    }
