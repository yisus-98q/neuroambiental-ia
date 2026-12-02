"""NEURO AGENT CORE · riesgo, medidas, informe y exportación (get_risk_assessment, get_prevention_measures,
generate_technical_report, export_simulation) sobre el ÚLTIMO resultado A/B/C real del usuario.

Si no hay resultado (o el servidor se reinició y lo olvidó), lo dicen y piden ejecutar la simulación: nada se inventa.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import User
from app.modules.neurosim import housing, report
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice import geo_tools, territorial_tools
from app.modules.neurovoice.agent import Result, Tool

NONE = ("Aún no hay una simulación A/B/C en memoria. Pídame primero «simula un huayco» (o aluvión o lluvia intensa) y luego "
        "«sí, hazlo»; el servidor olvida el último resultado al reiniciarse.")


def _last(user: User) -> dict | None:
    return territorial_tools.last_result(user.id)


def _risk(db: Session, user: User, a: dict) -> Result:
    res = _last(user)
    if res is None:
        return Result(NONE)
    m = report.risk_matrix(res, geo_tools.TERR.get(user.id))
    c = m["conceptos"]
    return Result("Matriz de riesgo de la última simulación (simulado). " + report.matrix_text(m) + ". "
                  f"Distingo: amenaza = {c['amenaza']}; exposición = {c['exposicion']}; vulnerabilidad = {c['vulnerabilidad']}; "
                  f"riesgo = {c['riesgo']}. Lo económico no se estima: no hay datos de costos y una cifra inventada podría leerse como pérdida real. "
                  f"{report.HONEST} El detalle por indicador (fuente, unidad y metodología) va en el informe técnico.", data={"matriz": m})


def _measures(db: Session, user: User, a: dict) -> Result:
    res = _last(user)
    if res is None:
        return Result(NONE)
    esc = res["escenarios"]
    A, B, C = (esc[k]["resumen"] for k in "ABC")
    sev = housing.LEVELS[3]

    def sav(r):
        return sum(x["a_salvo"] for x in r["personas"].values())

    def effect(name, r, extra=""):
        d = sav(r) - sav(A)
        verb = f"aumentó en {d} las personas a salvo" if d > 0 else ("no cambió las personas a salvo" if d == 0 else f"redujo en {-d} las personas a salvo")
        ds = A["viviendas_por_dano"].get(sev, 0) - r["viviendas_por_dano"].get(sev, 0)
        sv = f"y bajó en {ds} las viviendas con daño severo" if ds > 0 else ("y no cambió las viviendas con daño severo" if ds == 0 else f"y subió en {-ds} las viviendas con daño severo")
        return f"{name}: {verb} {sv}{extra}"
    return Result(
        "Medidas evaluadas en la última simulación (simulado): "
        + effect(f"B · alerta temprana (la evacuación empieza a los {esc['B']['inicio_evacuacion_min']:.0f} min en vez de a los {esc['A']['inicio_evacuacion_min']:.0f})", B) + "; "
        + effect(f"C · alerta más medidas físicas ({res['medidas_c']})", C) + ". "
        "Se recomienda mantener solo las que en la simulación mejoran algo; si una no mejora o empeora, no hay evidencia aquí a su favor. "
        "La magnitud de las medidas es hipotética (no es un diseño de obra) y no se evaluaron otras (reubicación, refuerzo de viviendas, obras de cauce): "
        "no puedo recomendarlas con este modelo. " + report.HONEST,
        data={"B": sav(B) - sav(A), "C": sav(C) - sav(A)})


def _file(ruta: str, nombre: str, etiqueta: str) -> dict:
    return {"ruta": ruta, "nombre": nombre, "etiqueta": etiqueta}


def _report(db: Session, user: User, a: dict) -> Result:
    res = _last(user)
    if res is None:
        return Result(NONE)
    md = report.technical_report(res, geo_tools.TERR.get(user.id), user.username)
    secs = sum(1 for ln in md.splitlines() if ln.startswith("## ") and ln[3:4].isdigit())
    return Result(
        f"Generé el informe técnico de la última simulación: {secs} secciones (identificación, objetivo, área, coordenadas, datos, metodología, modelo, "
        "parámetros, resultados, áreas afectadas, evaluaciones estructural, económica, social y ambiental, medidas, comparación, limitaciones, "
        "incertidumbre y conclusiones) más un anexo con la matriz de riesgo. Las secciones económica y ambiental figuran como NO evaluadas, con el motivo, "
        f"porque no hay datos. {report.HONEST} Pulse «Descargar informe».",
        action={"tipo": "descargar", "archivos": [_file("/api/neurosim/asistente/informe", f"informe_neurosim_{res['tipo']}.md", "Descargar informe (.md)")]},
        data={"secciones": secs})


def _export(db: Session, user: User, a: dict) -> Result:
    res = _last(user)
    if res is None:
        return Result(NONE)
    t = res["tipo"]
    return Result("Preparé la exportación de la última simulación: un CSV con cada vivienda por escenario (daño, flujo máximo, estado de evacuación) y un JSON "
                  "con parámetros, resultados y matriz de riesgo. Todo marcado como simulado y con sus parámetros para poder reproducirlo. Use los botones de descarga.",
                  action={"tipo": "descargar", "archivos": [_file("/api/neurosim/asistente/exportar?formato=csv", f"simulacion_{t}.csv", "Descargar CSV de viviendas"),
                                                            _file("/api/neurosim/asistente/exportar?formato=json", f"simulacion_{t}.json", "Descargar JSON completo")]})


TOOLS_NEW = [
    Tool("get_risk_assessment", "Matriz de riesgo multidimensional de la última simulación", [
        "evalua el riesgo de la simulacion", "dame la matriz de riesgo", "cual es el riesgo fisico social y economico", "muestrame la evaluacion de riesgo",
        "que dimensiones de riesgo evaluaste", "distingue amenaza exposicion y vulnerabilidad", "cual es el riesgo de esta zona segun la simulacion"],
        run=_risk, args=lambda text: {"texto": text}),
    Tool("get_prevention_measures", "Medidas de prevención evaluadas y por qué se recomiendan", [
        "que medidas de prevencion se evaluaron", "que medidas preventivas recomiendas", "por que recomiendas esas medidas",
        "cuales medidas sirvieron", "que prevencion funciona mejor", "que puedo hacer para reducir el riesgo"],
        run=_measures, args=lambda text: {"texto": text}),
    Tool("generate_technical_report", "Generar el informe técnico de la última simulación", [
        "genera un informe de los resultados", "genera el informe tecnico", "hazme un informe de la simulacion", "quiero el informe tecnico en documento",
        "redacta el informe del estudio", "prepara un informe con la justificacion y las limitaciones"],
        run=_report, args=lambda text: {"texto": text}),
    Tool("export_simulation", "Exportar los resultados de la última simulación", [
        "exporta la simulacion", "exporta los resultados a csv", "descarga los datos de la simulacion", "dame los resultados en json",
        "exporta las viviendas y escenarios", "guarda los resultados de la simulacion en un archivo"],
        run=_export, args=lambda text: {"texto": text}),
]
ag.TOOLS.update({t.key: t for t in TOOLS_NEW})
