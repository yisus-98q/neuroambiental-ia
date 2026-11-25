"""NEUROVOICE · respuestas sobre NEURO 3D SIMULATOR (misión 2.2, fase 9).

Todas las cifras salen del archivo de resultados de la ejecución ACTIVA (la que el usuario está viendo, o la
última terminada). Si no hay ejecución, se dice. Nunca se calcula daño ni riesgo.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Run

TOPICS: dict[str, set[str]] = {
    "conceptos": {"riesgo", "vulnerabilidad", "vulnerable", "exposicion", "diferencia", "peligro", "amenaza"},
    "que_veo": {"viendo", "veo", "pantalla", "mostrando", "muestra"},
    "inicio": {"comienza", "inicio", "empieza", "parte", "origen", "arranca", "desprende"},
    "trayectoria": {"trayectoria", "trayectorias", "recorrido", "camino", "alcance", "llega", "detiene", "acumula"},
    "velocidad": {"velocidad", "velocidades", "rapido", "rapidez"},
    "energia": {"energia", "energias", "kj", "julios", "impacto", "impactos"},
    "viviendas": {"vivienda", "viviendas", "casa", "casas", "edificacion", "edificaciones", "expuesta", "expuestas",
                  "expuestos", "carretera", "carreteras", "infraestructura", "alcanzada"},
    "barrera": {"barrera", "barreras", "muro", "muros", "proteccion", "proteger", "agrego", "agregar"},
    "datos": {"datos", "dato", "fuente", "fuentes", "procedencia", "utilizaron", "usaron", "dem"},
    "limitaciones": {"limitacion", "limitaciones", "confiable", "fiable", "incertidumbre", "valido", "validado"},
}

DEFINITIONS = [
    "Exposición: elementos (personas, viviendas, vías) situados donde un bloque simulado podría llegar. Es lo único "
    "que este simulador mide sobre los elementos.",
    "Impacto: el contacto físico del bloque con el terreno o con un elemento, descrito por su velocidad y su energía "
    "en ese punto.",
    "Vulnerabilidad: el daño que sufriría un elemento ante un impacto de cierta energía. Exige modelos y datos "
    "estructurales que el sistema no tiene, así que no se estima.",
    "Riesgo: combina la probabilidad del desprendimiento y del alcance, la exposición y la vulnerabilidad. El simulador "
    "no lo calcula: parte de un desprendimiento SUPUESTO y no conoce su frecuencia.",
]


def topics(words: set[str]) -> list[str]:
    return [t for t, kw in TOPICS.items() if words & kw]


def _active(db: Session, run_id: str | None) -> dict | None:
    from app.modules.simulator import service
    if run_id:
        try:
            res = service.load_result(db, run_id)
            return res if "analisis" in res else None
        except service.NotFound:
            return None
    r = db.scalar(select(Run).where(Run.run_type == service.RUN_TYPE, Run.status == "ok")
                  .order_by(Run.started_at.desc()).limit(1))
    return service.load_result(db, r.id) if r else None


def _s(st: dict | None, unit: str) -> str:
    return "sin dato" if not st else f"P50 {st['p50']} {unit}, P95 {st['p95']} {unit}, máximo {st['max']} {unit}"


def answer(db: Session, words: set[str], run_id: str | None) -> list[str]:
    tps = topics(words) or ["que_veo"]
    if tps == ["conceptos"]:
        return DEFINITIONS
    R = _active(db, run_id)
    if R is None:
        return ["No hay ninguna simulación de caída de rocas terminada que pueda consultar. Cree y ejecute un escenario "
                "en NEURO 3D SIMULATOR; no respondo con valores inventados."] + (DEFINITIONS if "conceptos" in tps else [])
    e, c, a = R["escenario"], R["cientifico"], R["analisis"]
    r = a["resumen"]
    lines = [f"Escenario activo: «{e['nombre']}» (versión {e['version']}), ejecución {R['run_id'][:8]}. "
             f"Estado científico: {c['estado_cientifico']} · {' · '.join(c['etiquetas'])}."]
    for t in tps[:4]:
        if t == "que_veo":
            lines.append(f"Ves {a['n_trayectorias']} trayectorias simuladas de un bloque de masa nominal "
                         f"{R['masa_kg_nominal']} kg sobre el DEM real ({R['datos']['dem']['titulo']}), con la zona "
                         f"alcanzada a la resolución del DEM ({a['resolucion_celda_m'][0]} m). {c['aviso']}")
        elif t == "inicio":
            s = e["inicio"]
            lines.append(f"La caída comienza en lon {s['lon']}, lat {s['lat']} (punto elegido por el usuario; dispersión "
                         f"de {s.get('radio_m', 0)} m de radio). Es un desprendimiento SUPUESTO, no un pronóstico.")
        elif t == "trayectoria":
            lines.append(f"Alcance horizontal: {_s(r['alcance_horizontal_m'], 'm')}. Ángulo de alcance: "
                         f"{_s(r['angulo_alcance_deg'], '°')}. Fin de las trayectorias: {r['motivos_fin']}. "
                         f"Zonas de acumulación: {len(a['acumulacion'])} celdas.")
        elif t == "velocidad":
            lines.append(f"Velocidad máxima por trayectoria: {_s(r['velocidad_max_m_s'], 'm/s')}.")
        elif t == "energia":
            lines.append(f"Energía cinética máxima (E = ½·m·v²): {_s(r['energia_max_kj'], 'kJ')}; impactos por "
                         f"trayectoria: {_s(r['impactos'], '')}.")
        elif t == "viviendas":
            ex = R["exposicion"]
            el = [x for x in ex["elementos"] if x["tipo"] in ("vivienda", "edificacion", "carretera", "camino", "muro")]
            if not R["datos"]["obstaculos"] and not e["objetos_simulados"]:
                lines.append("Este escenario no incorpora capas de viviendas ni de vías: no puedo decir qué elementos "
                             "están en la zona alcanzada.")
            elif not el:
                lines.append("Ninguna vivienda, edificación o vía de las capas incorporadas está dentro de la zona "
                             "alcanzada por las trayectorias simuladas.")
            else:
                names = ", ".join(f"{x['tipo']} {x['nombre'] or x['id']}" + (" (SIMULADO)" if x["simulado"] else "")
                                  for x in el[:8])
                lines.append(f"Elementos dentro de la zona alcanzada ({len(el)}): {names}. {ex['nota']}")
        elif t == "barrera":
            bs = R.get("barreras_hipoteticas") or []
            if bs:
                for b in bs:
                    lines.append(f"{b['etiqueta']}: «{b['nombre']}» ({b['altura_m']} m). La cruzan "
                                 f"{b['trayectorias_que_cruzan']} trayectorias, {b['cruzan_por_debajo_de_la_altura']} "
                                 f"por debajo de su altura; energía en el cruce {b['energia_en_cruce_kj']}. {b['nota']}")
            else:
                lines.append("Este escenario no tiene barreras. Si agregas una (escenario D), el motor NO la usa en la "
                             "física: solo cuenta qué trayectorias cruzan su traza y con qué energía, y se etiqueta "
                             "ESCENARIO DE DISEÑO NO VALIDADO. No demuestra que la barrera proteja.")
        elif t == "datos":
            d = R["datos"]["dem"]
            obs = "; ".join(f"{o['titulo']} ({o['licencia']})" for o in R["datos"]["obstaculos"]) or "ninguna"
            lines.append(f"Datos: DEM {d['titulo']} (SHA-256 {(d['sha256'] or '')[:12]}…, {d['fuente']}, CRS "
                         f"{d['crs']}). Capas de obstáculos: {obs}. Motor {R['motor']}, semilla {R['semilla']}.")
        elif t == "limitaciones":
            lines += [f"Limitación: {x}" for x in R["limitaciones"][:4]]
            lines += [f"Incertidumbre: {x}" for x in R["incertidumbre"][:2]]
            lines.append("Motivos del estado científico: " + " ".join(c["motivos"]))
        elif t == "conceptos":
            lines += DEFINITIONS
    return lines
