"""NEUROSIM · matriz de riesgo, informe técnico y exportación de un resultado A/B/C (funciones puras).

Todo sale del resultado REAL que devolvió `scenarios.run` (nada se inventa). Lo que el motor no calcula figura como
«no disponible» con el motivo, no como un número. Se distinguen amenaza (el flujo), exposición (quién está en su camino),
vulnerabilidad (cómo responde cada tipología) y riesgo (daño potencial). Los resultados son simulados, de un prototipo no
calibrado sobre un terreno SINTÉTICO: no son pérdidas reales, no certifican seguridad estructural y no sustituyen una inspección.
"""
from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
from collections import Counter
from datetime import UTC, datetime

import numpy as np

from app.modules.neurosim import housing

ND = "no disponible"
LABELS = {"amenaza": "Amenaza", "exposicion": "Exposición", "vulnerabilidad": "Vulnerabilidad", "riesgo": "Riesgo"}
HONEST = ("Prototipo sobre un terreno SINTÉTICO, no calibrado: sirve para comparar medidas, no para decidir sobre un lugar. "
          "El daño es potencial e ilustrativo; no es una evaluación estructural ni una pérdida real.")


def _u16(b64: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(b64), dtype="<u2")


def flooded_ha(res: dict, h_min_m: float = 0.30) -> float | None:
    """Área (ha) con profundidad máxima ≥ h_min_m en la simulación base: celdas contadas × área de celda."""
    try:
        cells = int((_u16(res["simulaciones"]["base"]["maximos"]["h_cm"]) >= h_min_m * 100).sum())
        return round(cells * float(res["simulaciones"]["base"]["celda_m"]) ** 2 / 1e4, 1)
    except (KeyError, ValueError, TypeError):
        return None


def _ind(name, value, unit, source, method, state="calculado"):
    return {"indicador": name, "valor": value, "unidad": unit, "fuente": source, "metodologia": method, "estado": state}


def _nd(name, why, needs):
    return _ind(name, ND, "", "—", f"No calculado: {why}. Haría falta: {needs}.", state=ND)


def risk_matrix(res: dict, territorio: dict | None = None) -> dict:
    esc = res["escenarios"]
    A, B, C = (esc[k]["resumen"] for k in "ABC")
    houses = esc["A"]["viviendas"]
    sev = housing.LEVELS[3]
    types = {t["key"]: t["nombre"] for t in housing.types_table()}
    by_type = Counter(types.get(h["tipo"], h["tipo"]) for h in houses)
    p = A["personas"]
    sim = "simulación NEUROSIM (simulado)"
    ha = flooded_ha(res)
    base_p = res["simulaciones"]["base"]
    dims = {
        "A · Físico y estructural": [
            _ind("Viviendas con daño severo potencial (A / B / C)", f"{A['viviendas_por_dano'].get(sev, 0)} / {B['viviendas_por_dano'].get(sev, 0)} / {C['viviendas_por_dano'].get(sev, 0)}",
                 "viviendas", sim, "umbrales de daño por tipología y por flujo (agua o detritos) aplicados a h, v y h·v máximos en la celda de cada vivienda"),
            _ind("Presión máxima del flujo sobre una vivienda", max((h["presion_kpa"] for h in houses), default=0), "kPa", sim, "ρ·v² con v máxima en la celda"),
            _ind("Profundidad máxima del flujo en una vivienda", max((h["h_max_m"] for h in houses), default=0), "m", sim, "máximo en el tiempo por celda"),
            _ind("Tipologías del caserío", ", ".join(f"{k}: {v}" for k, v in by_type.items()), "viviendas", "generación sintética del caserío", "reparto por proporciones declaradas"),
            _nd("Estado de construcción, cimientos y techos", "el caserío es sintético y no hay datos de estado constructivo", "inventario de campo por vivienda"),
            _nd("Infraestructura crítica", "no hay capa de infraestructura cargada", "ubicación de escuelas, centros de salud, puentes, redes"),
        ],
        "B · Económico": [
            _nd("Daños a viviendas, pérdidas agrícolas, interrupción de servicios, costos de prevención y recuperación",
                "el proyecto no tiene datos de costos; cualquier cifra sería inventada y podría leerse como pérdida real",
                "costos unitarios por tipología, uso del suelo agrícola y tarifas de servicios (escenario hipotético, nunca pérdida real)"),
        ],
        "C · Social": [
            _ind("Personas en el caserío (adultos / niños)", f"{p['adultos']['total']} / {p['ninos']['total']}", "personas", "generación sintética", "habitantes asignados por vivienda"),
            _ind("Personas a salvo A / B / C", f"{sum(x['a_salvo'] for x in A['personas'].values())} / {sum(x['a_salvo'] for x in B['personas'].values())} / {sum(x['a_salvo'] for x in C['personas'].values())}",
                 "personas", sim, "evacuación con umbrales de peligrosidad para niños y adultos (Cox et al. 2010) y ruta de menor tiempo"),
            _ind("Hogares atrapados al iniciar (A / B / C)", f"{A['hogares_atrapados']} / {B['hogares_atrapados']} / {C['hogares_atrapados']}", "hogares", sim, "el flujo llega antes de iniciar la evacuación"),
            _ind("Tiempo de evacuación (mediana, A)", A["tiempo_evacuacion_mediana_min"] if A["tiempo_evacuacion_mediana_min"] is not None else ND, "min", sim, "ruta a pie (Tobler) hasta zona segura"),
            _nd("Acceso a servicios y grupos que requieren asistencia (adultos mayores, personas con discapacidad)", "el modelo solo distingue adultos y niños", "padrón o encuesta de hogares"),
        ],
        "D · Ambiental": [
            _nd("Erosión, pérdida de vegetación, contaminación, ecosistemas y recursos hídricos",
                "esta simulación no activó el módulo de erosión y el proyecto no tiene capas ecológicas ni de calidad de agua",
                "ejecutar con erosión activada, cobertura vegetal real y datos de calidad de agua"),
        ],
        "E · Territorial": [
            _ind("Dominio simulado", f"{res['parametros']['n']}×{res['parametros']['n']} celdas de {base_p['celda_m']} m", "celdas", "terreno sintético por semilla", "valle por capas y sectores"),
            _ind("Área con profundidad máxima ≥ 0,30 m", ha if ha is not None else ND, "ha", sim, "celdas con h máx. ≥ 30 cm × área de celda"),
            _ind("Ubicación de las viviendas", "terraza aluvial del fondo del valle, pendiente < 12°", "—", "regla de generación del caserío sintético", "no es un asentamiento real"),
            _nd("Distancia a ríos y quebradas, zonas inundables oficiales y uso del suelo", "no hay capas hidrográficas ni de uso del suelo cargadas", "capas oficiales (ANA, CENEPRED) y cobertura del suelo"),
        ] + ([_ind("Punto analizado por el usuario", f"lat {territorio['lat']}, lon {territorio['lon']}", "°", "dato indicado por la persona", "NO está vinculado a este terreno sintético")]
             if territorio else []),
    }
    return {"conceptos": {
        "amenaza": "el flujo simulado (profundidad, velocidad, presión) en cada celda", "exposicion": "viviendas y personas cuyo emplazamiento recibe flujo",
        "vulnerabilidad": "cómo responde cada tipología constructiva a ese flujo (umbrales del modelo, supuestos declarados)",
        "riesgo": "daño potencial ilustrativo que resulta de combinar las tres cosas; no es una pérdida real"},
        "dimensiones": dims, "aviso": HONEST}


def matrix_text(m: dict) -> str:
    lines = []
    for dim, items in m["dimensiones"].items():
        ok = [i for i in items if i["estado"] != ND]
        miss = [i for i in items if i["estado"] == ND]
        lines.append(f"{dim}: " + ("; ".join(f"{i['indicador']} = {i['valor']} {i['unidad']}".strip() for i in ok[:3]) or "sin indicadores calculados")
                     + (f" (no disponible: {'; '.join(i['indicador'] for i in miss)})" if miss else ""))
    return " | ".join(lines)


def _table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in rows]
    return "\n".join(out)


def technical_report(res: dict, territorio: dict | None = None, usuario: str = "—") -> str:
    p = res["parametros"]
    base = res["simulaciones"]["base"]
    esc = res["escenarios"]
    A, B, C = (esc[k]["resumen"] for k in "ABC")
    sev = housing.LEVELS[3]
    m = risk_matrix(res, territorio)
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    pid = hashlib.sha256(json.dumps(p, sort_keys=True, default=str).encode()).hexdigest()[:12]
    ha = flooded_ha(res)

    def sav(r):
        return sum(x["a_salvo"] for x in r["personas"].values())
    tot = sum(x["total"] for x in A["personas"].values())
    types = Counter(h["tipo"] for h in esc["A"]["viviendas"])
    dmg_rows = []
    for t in sorted(types):
        row = [t]
        for k in "ABC":
            hs = [h for h in esc[k]["viviendas"] if h["tipo"] == t]
            row.append(f"{sum(h['nivel'] >= 3 for h in hs)}/{len(hs)}")
        dmg_rows.append(row)
    sec = []
    add = lambda n, title, body: sec.append(f"## {n}. {title}\n\n{body.strip()}\n")  # noqa: E731
    add(1, "Identificación del estudio", f"- Informe automático de NEURO AGENT CORE · {now}\n- Solicitado por: {usuario}\n- Estado: **{res['estado']}** · procedencia: **{res['procedencia']}**\n"
        f"- Identificador de parámetros (SHA-256 abreviado): `{pid}` · semilla del terreno: {p['semilla']}\n- Modelo: {base['modelo']}")
    add(2, "Objetivo", f"Comparar, sobre el mismo terreno, caserío y evento ({p['tipo']}), tres escenarios: A sin medidas, B con alerta temprana y C con alerta más medidas físicas. "
        "El objetivo lo definió la persona al pedir la simulación; no hay un objetivo adicional registrado.")
    add(3, "Área de evaluación", f"Dominio sintético de {p['n']}×{p['n']} celdas de {base['celda_m']} m (≈ {p['n'] * base['celda_m'] / 1000:.2f} km por lado). **No es un lugar real.**")
    add(4, "Coordenadas geográficas", (f"Punto indicado: latitud {territorio['lat']}, longitud {territorio['lon']} (WGS84). **No está vinculado al terreno sintético**: es solo contexto."
         + (f" Altitud del DEM en ese punto: {territorio.get('altitud_m')} m; pendiente {territorio.get('pendiente_deg')}°." if territorio.get("altitud_m") is not None else ""))
        if territorio else "No hay coordenadas: el terreno es sintético y no se ha indicado un punto real.")
    add(5, "Descripción del territorio", "Valle generado por capas y sectores con un cauce que desciende al fondo del dominio, materiales (roca, tierra, arena, arcilla…) y una terraza aluvial "
        "donde se ubica el caserío. Es una representación genérica, no una zona concreta.")
    add(6, "Datos utilizados", f"- Terreno y caserío **sintéticos** generados por semilla ({p['semilla']}).\n- Parámetros físicos de la literatura, **no calibrados** con eventos reales.\n- Evacuación: {res['fuentes_evacuacion']}\n"
        "- No se usó ningún DEM real, inventario de eventos ni dato de campo en esta simulación.")
    add(7, "Metodología", "1) Se construye el terreno y el caserío por semilla. 2) Se simula el evento (aguas someras por volúmenes finitos HLL con fricción de Manning/Voellmy y estabilidad de talud en huaycos; "
        "lluvia con aproximación local-inercial). 3) Se evalúa el daño potencial por vivienda con umbrales por tipología. 4) Se calcula la evacuación (rutas de menor tiempo, umbrales de peligro para niños y adultos). "
        "5) Se repite con las medidas de C y se comparan A, B y C. Misma entrada → mismo resultado.")
    add(8, "Modelo de simulación", f"{base['modelo']}\n\nLimitaciones declaradas por el modelo:\n" + "\n".join(f"- {x}" for x in base.get("limitaciones", [])))
    add(9, "Parámetros", _table(["Parámetro", "Valor"], [[k, v] for k, v in p.items() if k != "simulacion"]) + f"\n\nMedidas de C: {res['medidas_c']}")
    add(10, "Resultados", f"Personas a salvo de {tot}: A {sav(A)}, B {sav(B)}, C {sav(C)}. Viviendas con daño severo potencial: A {A['viviendas_por_dano'].get(sev, 0)}, "
        f"B {B['viviendas_por_dano'].get(sev, 0)}, C {C['viviendas_por_dano'].get(sev, 0)}. Hogares atrapados: A {A['hogares_atrapados']}, B {B['hogares_atrapados']}, C {C['hogares_atrapados']}.")
    add(11, "Áreas afectadas potencialmente", (f"Área con profundidad máxima ≥ 0,30 m: **{ha} ha** (simulado). " if ha is not None else "")
        + f"Viviendas alcanzadas por flujo (h máx. > 0): {sum(h['h_max_m'] > 0 for h in esc['A']['viviendas'])} de {len(esc['A']['viviendas'])} en el escenario A.")
    add(12, "Evaluación estructural", "Viviendas con daño severo / total, por tipología (A · B · C). " + housing.DISCLAIMER + "\n\n" + _table(["Tipología", "A", "B", "C"], dmg_rows))
    add(13, "Evaluación económica", "**No evaluada.** " + m["dimensiones"]["B · Económico"][0]["metodologia"])
    add(14, "Evaluación social", "\n".join(f"- {i['indicador']}: {i['valor']} {i['unidad']}".rstrip() for i in m["dimensiones"]["C · Social"]))
    add(15, "Evaluación ambiental", "**No evaluada.** " + m["dimensiones"]["D · Ambiental"][0]["metodologia"])
    add(16, "Medidas preventivas", f"- B · Alerta temprana: la evacuación empieza a los {esc['B']['inicio_evacuacion_min']:.0f} min (en A, a los {esc['A']['inicio_evacuacion_min']:.0f} min).\n- C · {res['medidas_c']}\n"
        "Las medidas actúan sobre parámetros físicos declarados y su magnitud es **hipotética**; no son un diseño de obra. No se evaluaron otras medidas.")
    add(17, "Comparación de escenarios", _table(["Indicador", "A · Sin medidas", "B · Alerta temprana", "C · Alerta + medidas"], [
        ["Personas a salvo", sav(A), sav(B), sav(C)], ["Niños a salvo", A["personas"]["ninos"]["a_salvo"], B["personas"]["ninos"]["a_salvo"], C["personas"]["ninos"]["a_salvo"]],
        ["Hogares atrapados", A["hogares_atrapados"], B["hogares_atrapados"], C["hogares_atrapados"]],
        ["Viviendas con daño severo", A["viviendas_por_dano"].get(sev, 0), B["viviendas_por_dano"].get(sev, 0), C["viviendas_por_dano"].get(sev, 0)],
        ["Tiempo de evacuación (mediana, min)", *(x["tiempo_evacuacion_mediana_min"] if x["tiempo_evacuacion_mediana_min"] is not None else "—" for x in (A, B, C))]]))
    add(18, "Limitaciones", f"{res['nota']}\n\n{res['aviso_viviendas']}\n\n{HONEST}")
    add(19, "Incertidumbre", "**No cuantificada.** Se usó un solo terreno (una semilla), parámetros de literatura sin calibrar y un modelo de evacuación simplificado (sin congestión). "
        "No se hizo análisis de sensibilidad. Para estimar la incertidumbre habría que repetir con otras semillas y rangos de parámetros, y calibrar con eventos reales.")
    def chg(d: int) -> str:
        return "no cambió el número de personas a salvo" if d == 0 else f"{'aumentó' if d > 0 else 'redujo'} en {abs(d)} el número de personas a salvo"
    weak = " (con tan pocas viviendas o un evento tan débil es normal que no haya diferencias)" if sav(A) == sav(B) == sav(C) else ""
    add(20, "Conclusiones y recomendaciones", f"- En este escenario sintético, la alerta temprana (B) {chg(sav(B) - sav(A))} frente a A, y las medidas de C {chg(sav(C) - sav(A))}{weak}.\n"
        "- Estos resultados **no son aplicables a un lugar real**. Antes de usarlos en un territorio: cargar un DEM real, calibrar con eventos observados, validar espacialmente y obtener una inspección profesional.\n"
        "- Este informe no certifica la seguridad de ninguna vivienda ni sustituye a INDECI/CENEPRED.")
    appendix = ("## Anexo · Matriz de riesgo (amenaza, exposición, vulnerabilidad y riesgo se distinguen)\n\n"
                + "\n".join(f"- **{LABELS.get(k, k.capitalize())}**: {v}" for k, v in m["conceptos"].items()) + "\n\n"
                + "\n\n".join(f"### {dim}\n\n" + _table(["Indicador", "Valor", "Unidad", "Fuente", "Metodología"], [[i["indicador"], i["valor"], i["unidad"], i["fuente"], i["metodologia"]] for i in items])
                              for dim, items in m["dimensiones"].items()))
    head = f"# Informe técnico · simulación territorial NEUROSIM ({p['tipo']})\n\n> {HONEST}\n\n"
    return head + "\n".join(sec) + "\n" + appendix + "\n"


def export_json(res: dict, territorio: dict | None = None) -> dict:
    """Resumen trazable (sin las mallas pesadas): parámetros, resultados por escenario, viviendas, matriz de riesgo."""
    return {"estado": res["estado"], "procedencia": res["procedencia"], "tipo": res["tipo"], "parametros": res["parametros"], "medidas_c": res["medidas_c"],
            "nota": res["nota"], "aviso_viviendas": res["aviso_viviendas"], "fuentes_evacuacion": res["fuentes_evacuacion"],
            "escenarios": {k: {"nombre": v["nombre"], "descripcion": v["descripcion"], "resumen": v["resumen"], "viviendas": v["viviendas"], "rutas": [{kk: r[kk] for kk in ("id", "estado", "tiempo_min", "grupo")} for r in v["rutas"]]}
                           for k, v in res["escenarios"].items()},
            "matriz_riesgo": risk_matrix(res, territorio)}


def export_csv(res: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["escenario", "vivienda", "tipologia", "pisos", "nivel_dano", "dano_potencial", "h_max_m", "v_max_m_s", "presion_kpa", "ruta_estado", "tiempo_evacuacion_min", "procedencia"])
    for k, e in res["escenarios"].items():
        routes = {r["id"]: r for r in e["rutas"]}
        for h in e["viviendas"]:
            r = routes.get(h["id"], {})
            w.writerow([k, h["id"], h["tipo"], h["pisos"], h["nivel"], h["dano_potencial"], h["h_max_m"], h["v_max_m_s"], h["presion_kpa"], r.get("estado", ""), r.get("tiempo_min", ""), "simulado"])
    return buf.getvalue()
