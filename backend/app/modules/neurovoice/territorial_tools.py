"""NEURO AGENT CORE · herramientas territoriales sobre NEUROSIM (simulación de huayco, aluvión y lluvia con escenarios A/B/C).

Cada herramienta llama al motor REAL (`modules/neurosim`); ninguna inventa cifras. El agente conserva un CONTEXTO por
conversación (`_ctx`: fenómeno, parámetros, última simulación) para completar lo que falta, ejecutar y explicar después.

Honestidad (se dice siempre en las respuestas): el «territorio» de NEUROSIM es un valle SINTÉTICO; el resultado es
simulado, de un prototipo no calibrado, y el daño de viviendas es potencial e ilustrativo (no una evaluación estructural).
"""
from __future__ import annotations

import re
from collections import Counter

from sqlalchemy.orm import Session

from app.core import hardware, jobs
from app.models import User
from app.modules.neurosim import engine, events, housing, scenarios
from app.modules.neurosim import world as wd
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice.agent import Result, Tool, norm

SIM_DEFAULTS = {"n": 64, "viviendas": 30, "retraso_min": 10.0, "alerta_min": 0.0}
NAMES = {"huayco": "huayco (flujo de detritos)", "aluvion": "aluvión (rotura de laguna)", "lluvia": "lluvia intensa y escorrentía"}
HONEST = ("Es un prototipo sobre un valle SINTÉTICO (no su territorio real), no calibrado: sirve para comparar medidas, no para "
          "decidir sobre un lugar. El daño a viviendas es potencial e ilustrativo, no una evaluación estructural.")

_PHENOMENA = (("aluvion", ("aluvion", "rotura de laguna", "desborde de laguna")),
              ("huayco", ("huayco", "huaico", "deslizamiento", "flujo de detritos", "flujo de lodo")),
              ("lluvia", ("lluvia", "lluvias", "inundacion", "precipitacion", "nino")))
LAST: dict[str, dict] = {}      # último resultado COMPLETO por usuario (para verlo en 3D); solo el último, en memoria


def last_result(user_id: str) -> dict | None:
    return LAST.get(user_id)


def parse(text: str) -> dict:
    """Extrae del texto lo que dijo la persona (nada se inventa: lo que no dijo queda sin tocar)."""
    t = norm(text)
    out: dict = {}
    for key, words in _PHENOMENA:
        if any(f" {w} " in f" {t} " for w in words):
            out["tipo"] = key
            if "nino" in t.split():
                out["nota_nino"] = True
            if "deslizamiento" in t:
                out["nota_deslizamiento"] = True
            break
    if m := re.search(r"(\d{1,3})\s*(?:viviendas|casas|hogares)", t):
        out["viviendas"] = int(m.group(1))
    if m := re.search(r"alerta\D{0,12}(\d{1,3})\s*min", t):
        out["alerta_min"] = float(m.group(1))
    if m := re.search(r"(?:retraso|reaccion|reaccionan|evacuan)\D{0,20}(\d{1,3})\s*min", t):
        out["retraso_min"] = float(m.group(1))
    return out


def _sim_ctx(a: dict) -> dict:
    return a.setdefault("_ctx", {}).setdefault("sim", {})


def _preparar(db: Session, user: User, a: dict) -> Result:
    sim = _sim_ctx(a)
    got = parse(a.get("texto", ""))
    for k in ("tipo", "viviendas", "alerta_min", "retraso_min"):
        if k in got:
            sim[k] = got[k]
    if "tipo" not in sim:
        return Result("¿Qué fenómeno quiere simular: un huayco, un aluvión (rotura de laguna) o una lluvia intensa? "
                      "Con eso preparo el escenario.")
    for k, v in SIM_DEFAULTS.items():
        sim.setdefault(k, v)
    sim["listo"] = True
    notes = []
    if got.get("nota_nino"):
        notes.append("No tengo un modelo del Fenómeno El Niño: lo represento como lluvia intensa y prolongada.")
    if got.get("nota_deslizamiento"):
        notes.append("No tengo un simulador de deslizamiento aparte: el huayco incluye el análisis de estabilidad de talud.")
    return Result(
        f"Preparé el escenario: {NAMES[sim['tipo']]}. Parámetros: {sim['viviendas']} viviendas, retraso de reacción "
        f"{sim['retraso_min']:.0f} min, alerta temprana a los {sim['alerta_min']:.0f} min, dominio de {sim['n']}×{sim['n']} celdas. "
        + " ".join(notes) + f" {HONEST} ¿Comparo sin medidas (A), con alerta temprana (B) y con alerta más medidas físicas (C)? "
        "Diga «sí, hazlo» o cambie algo («con 20 viviendas», «alerta a los 5 min»).",
        data={"ctx": "sim"})


def _scen_line(key: str, e: dict) -> str:
    r = e["resumen"]
    p = r["personas"]
    sev = r["viviendas_por_dano"].get(housing.LEVELS[3], 0)
    return (f"{key} ({e['nombre'].split('·')[1].strip().lower()}): {r['hogares_atrapados']} hogares atrapados, "
            f"{p['ninos']['a_salvo']} de {p['ninos']['total']} niños y {p['adultos']['a_salvo']} de {p['adultos']['total']} adultos a salvo, "
            f"daño severo potencial en {sev} viviendas")


def _ejecutar(db: Session, user: User, a: dict) -> Result:
    sim = _sim_ctx(a)
    if not sim.get("listo") or "tipo" not in sim:
        return Result("Todavía no hay un escenario preparado. Dígame qué fenómeno quiere simular (huayco, aluvión o lluvia intensa).")
    prof = hardware.detect_profile().name
    try:
        p = scenarios.validate({"tipo": sim["tipo"], "n": sim["n"], "viviendas": sim["viviendas"],
                                "retraso_min": sim["retraso_min"], "alerta_min": sim["alerta_min"]})
        mb = 2 * (events.estimate_mb(p["n"], 30) if p["tipo"] != "lluvia" else engine.estimate_mb(p["n"], 30))
        with jobs.exclusive("NEUROSIM · escenarios A/B/C (asistente)", mb):
            out = scenarios.run(p, prof, progress=jobs.set_progress, cancel=jobs.check_cancel)
    except jobs.Busy as exc:
        return Result(f"No pude ejecutar ahora: {exc}")
    except (scenarios.ScenarioError, events.EventError, engine.EngineError, wd.WorldError) as exc:
        return Result(f"No pude ejecutar el escenario: {exc}")
    LAST[user.id] = out
    es = out["escenarios"]
    worst = sorted((v for v in es["A"]["viviendas"] if v["nivel"] >= 2), key=lambda v: (-v["nivel"], -v["h_max_m"]))[:5]
    sim["ultimo"] = {"tipo": p["tipo"], "medidas_c": out["medidas_c"], "viviendas": p["viviendas"],
                     "resumen": {k: es[k]["resumen"] for k in "ABC"}, "peores": [
                         {k: v[k] for k in ("id", "tipo", "pisos", "nivel", "dano_potencial", "h_max_m", "v_max_m_s", "presion_kpa")}
                         for v in worst]}
    return Result(
        f"Terminé las simulaciones ({NAMES[p['tipo']]}, simulado). Resultado por escenario: "
        + "; ".join(_scen_line(k, es[k]) for k in "ABC") + f". Medidas de C: {out['medidas_c']}. {HONEST} "
        "Puede pedirme «explícame los resultados» o «por qué esa zona es vulnerable».",
        action={"tipo": "navegar", "ruta": "/neurosim"}, data={"ctx": "sim", "escenarios": {k: es[k]["resumen"] for k in "ABC"}})


def _resultados(db: Session, user: User, a: dict) -> Result:
    u = _sim_ctx(a).get("ultimo")
    if not u:
        return Result("Aún no hay resultados en esta conversación. Pídame primero una simulación (por ejemplo «simula un huayco»).")
    A, B, C = (u["resumen"][k] for k in "ABC")

    def sav(r):
        return r["personas"]["ninos"]["a_salvo"] + r["personas"]["adultos"]["a_salvo"]
    tot = A["personas"]["ninos"]["total"] + A["personas"]["adultos"]["total"]
    sev = lambda r: r["viviendas_por_dano"].get(housing.LEVELS[3], 0)  # noqa: E731
    return Result(
        f"Resultados de {NAMES[u['tipo']]} con {u['viviendas']} viviendas (simulado). Personas a salvo de {tot}: "
        f"A {sav(A)}, B {sav(B)} (alerta temprana: {sav(B) - sav(A):+d} frente a A), C {sav(C)} ({sav(C) - sav(A):+d} frente a A). "
        f"Viviendas con daño severo potencial: A {sev(A)}, B {sev(B)}, C {sev(C)}. "
        f"A y B comparten la misma física: solo cambia cuándo empieza la evacuación; C recalcula la física con {u['medidas_c']}. "
        "Límites: las medidas tienen magnitud hipotética, la evacuación es un modelo simplificado y una visualización favorable "
        f"no demuestra que un lugar sea seguro. {HONEST}")


def _vulnerabilidad(db: Session, user: User, a: dict) -> Result:
    u = _sim_ctx(a).get("ultimo")
    if not u:
        return Result("Aún no hay una simulación en esta conversación para explicar. Pídame primero «simula un huayco» o «simula una lluvia intensa».")
    if not u["peores"]:
        return Result("En esta simulación ninguna vivienda llegó a daño moderado o severo en el escenario A (sin medidas). "
                      f"Eso no significa que sean seguras. {HONEST}")
    types = {t["key"]: t for t in housing.types_table()}
    cnt = Counter(v["tipo"] for v in u["peores"])
    lines = []
    for v in u["peores"]:
        t = types.get(v["tipo"], {})
        lines.append(f"vivienda {v['id']} ({t.get('nombre', v['tipo'])}, {v['pisos']} piso(s)): {v['dano_potencial']}, "
                     f"agua máxima {v['h_max_m']} m, velocidad {v['v_max_m_s']} m/s, presión {v['presion_kpa']} kPa")
    top = types.get(cnt.most_common(1)[0][0], {})
    return Result(
        "Las viviendas más afectadas en el escenario A (sin medidas) son: " + "; ".join(lines) + ". "
        f"Pesan tres cosas: la profundidad y velocidad del flujo en su celda (amenaza), su ubicación respecto al cauce (exposición) y "
        f"su tipología constructiva (vulnerabilidad); la más frecuente entre las afectadas es {top.get('nombre', '—')}. "
        f"Los umbrales por tipología son supuestos del modelo, no mediciones. {HONEST}")


TOOLS_NEW = [
    Tool("simulacion_preparar", "Preparar una simulación territorial (huayco, aluvión o lluvia) y pedir lo que falte", [
        "quiero simular un huaico en esta zona", "simula un huayco", "simula una inundacion", "simula una lluvia intensa en esta zona",
        "simula un aluvion", "simula un deslizamiento", "simula el efecto del fenomeno el nino", "prepara una simulacion de huayco con viviendas",
        "quiero ver que pasa con un aluvion", "simula lluvias intensas y evacuacion", "muestrame como se produce un huaico",
        "simula un huayco con 20 viviendas", "simula un escenario de lluvias intensas", "simula la rotura de una laguna"],
        run=_preparar, args=lambda text: {"texto": text}),
    Tool("simulacion_ejecutar", "Ejecutar la simulación preparada y comparar escenarios A/B/C", [
        "si hazlo", "hazlo", "ejecuta la simulacion territorial", "corre la simulacion", "dale compara los escenarios",
        "compara el escenario con prevencion y sin prevencion", "ejecuta ambos escenarios", "compara sin prevencion y con medidas preventivas",
        "compara que pasaria si se construyen drenajes", "si compara los escenarios", "ejecutalo ahora", "lanza las simulaciones"],
        min_role="analista", run=_ejecutar, args=lambda text: {"texto": text}),
    Tool("simulacion_resultados", "Explicar los resultados de la comparación de escenarios", [
        "explicame los resultados de la simulacion territorial", "que resulto de la comparacion de escenarios",
        "cual escenario salvo mas personas", "resume los resultados de los escenarios a b y c",
        "que diferencia hay entre sin prevencion y con medidas", "como salieron los escenarios", "que paso con la alerta temprana"],
        run=_resultados, args=lambda text: {"texto": text}),
    Tool("explicar_vulnerabilidad", "Explicar por qué una zona o vivienda es vulnerable según la simulación", [
        "explicame por que esa zona es vulnerable", "que viviendas son mas vulnerables", "que factores hacen vulnerable esta vivienda",
        "por que se danaron esas casas", "que viviendas quedaron mas afectadas", "por que es vulnerable el caserio",
        "que hace vulnerable a esa vivienda"],
        run=_vulnerabilidad, args=lambda text: {"texto": text}),
]
for _t in TOOLS_NEW:
    _t.needs_ctx = True
ag.TOOLS.update({t.key: t for t in TOOLS_NEW})
