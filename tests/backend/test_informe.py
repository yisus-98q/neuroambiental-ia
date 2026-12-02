"""Matriz de riesgo, informe técnico y exportación: salen del resultado real y marcan lo que no se calcula."""
from __future__ import annotations

import csv
import io
import json
import re

import pytest

from app.modules.neurosim import report, scenarios
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice import territorial_tools as tt

AGENT = "/api/neurovoice/agent"


@pytest.fixture(scope="module")
def res():
    return scenarios.run(scenarios.validate({"tipo": "huayco", "n": 32, "viviendas": 6}), "estandar")


@pytest.fixture(autouse=True)
def _small(monkeypatch):
    monkeypatch.setitem(tt.SIM_DEFAULTS, "n", 32)
    monkeypatch.setitem(tt.SIM_DEFAULTS, "viviendas", 6)


def test_risk_matrix_has_five_dimensions_and_never_invents_costs(res):
    m = report.risk_matrix(res)
    assert list(m["dimensiones"]) == ["A · Físico y estructural", "B · Económico", "C · Social", "D · Ambiental", "E · Territorial"]
    assert {"amenaza", "exposicion", "vulnerabilidad", "riesgo"} == set(m["conceptos"])
    eco = m["dimensiones"]["B · Económico"]
    assert all(i["estado"] == report.ND and i["valor"] == report.ND for i in eco)          # sin datos de costos: no hay cifra
    for items in m["dimensiones"].values():
        for i in items:
            assert {"indicador", "valor", "unidad", "fuente", "metodologia", "estado"} <= set(i)


def test_risk_matrix_numbers_match_the_simulation(res):
    A = res["escenarios"]["A"]["resumen"]
    phys = report.risk_matrix(res)["dimensiones"]["A · Físico y estructural"][0]["valor"]
    assert phys.startswith(str(A["viviendas_por_dano"][report.housing.LEVELS[3]]))
    soc = report.risk_matrix(res)["dimensiones"]["C · Social"][1]["valor"]
    assert soc.split(" / ")[0] == str(sum(x["a_salvo"] for x in A["personas"].values()))


def test_report_has_the_20_sections_and_the_honesty_labels(res):
    md = report.technical_report(res, {"lat": -9.55, "lon": -77.55, "altitud_m": 3500, "pendiente_deg": 5.0}, "analista")
    assert [int(n) for n in re.findall(r"^## (\d+)\. ", md, flags=re.M)] == list(range(1, 21))
    assert "SINTÉTICO" in md and "No evaluada" in md and "NO está vinculado" in md and "latitud -9.55" in md
    assert "no certifica" in md and "Matriz de riesgo" in md and re.search(r"`[0-9a-f]{12}`", md)
    assert "No evaluada.** **No calculado" not in md                                       # sin texto duplicado


def test_report_without_coordinates_says_so(res):
    assert "No hay coordenadas" in report.technical_report(res)


def test_exports_are_traceable_and_light(res):
    rows = list(csv.reader(io.StringIO(report.export_csv(res))))
    assert rows[0][0] == "escenario" and len(rows) == 1 + 3 * 6 and {r[-1] for r in rows[1:]} == {"simulado"}
    js = json.dumps(report.export_json(res))
    assert "matriz_riesgo" in json.loads(js) and len(js) < 300_000                          # sin las mallas pesadas


def test_agent_tools_route_and_answer_from_the_real_result(client, analyst_h):
    for text, want in [("genera un informe de los resultados", "generate_technical_report"), ("exporta la simulación", "export_simulation"),
                       ("evalúa el riesgo de la simulación", "get_risk_assessment"), ("qué medidas de prevención se evaluaron", "get_prevention_measures"),
                       ("simula un huayco", "simulacion_preparar"), ("explícame el proyecto", "explain_platform")]:
        assert ag.NET.predict(text)[0] == want, text
    cid = client.post(AGENT, headers=analyst_h, json={"message": "simula un huayco"}).json()["conversation_id"]
    client.post(AGENT, headers=analyst_h, json={"message": "sí, compara los escenarios", "conversation_id": cid})

    rep = client.post(AGENT, headers=analyst_h, json={"message": "genera un informe de los resultados", "conversation_id": cid}).json()
    assert "20 secciones" in rep["reply"] or "secciones" in rep["reply"]
    assert rep["accion"]["tipo"] == "descargar" and rep["accion"]["archivos"][0]["ruta"] == "/api/neurosim/asistente/informe"
    risk = client.post(AGENT, headers=analyst_h, json={"message": "evalúa el riesgo de la simulación", "conversation_id": cid}).json()["reply"]
    assert "Matriz de riesgo" in risk and "no se estima" in risk and "amenaza" in risk
    meas = client.post(AGENT, headers=analyst_h, json={"message": "qué medidas de prevención se evaluaron", "conversation_id": cid}).json()["reply"]
    assert "alerta temprana" in meas and "hipotética" in meas
    exp = client.post(AGENT, headers=analyst_h, json={"message": "exporta la simulación", "conversation_id": cid}).json()
    assert len(exp["accion"]["archivos"]) == 2


def test_download_endpoints_serve_the_owner_only(client, analyst_h, reader_h):
    cid = client.post(AGENT, headers=analyst_h, json={"message": "simula un aluvión"}).json()["conversation_id"]
    client.post(AGENT, headers=analyst_h, json={"message": "sí, compara los escenarios", "conversation_id": cid})
    md = client.get("/api/neurosim/asistente/informe", headers=analyst_h)
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown") and "attachment" in md.headers["content-disposition"]
    assert "## 20. Conclusiones" in md.text
    csv_r = client.get("/api/neurosim/asistente/exportar?formato=csv", headers=analyst_h)
    assert csv_r.status_code == 200 and csv_r.text.startswith("escenario,")
    assert client.get("/api/neurosim/asistente/exportar?formato=xml", headers=analyst_h).status_code == 422
    assert client.get("/api/neurosim/asistente/informe", headers=reader_h).status_code == 404


def test_tools_say_so_when_there_is_nothing(client, reader_h):
    r = client.post(AGENT, headers=reader_h, json={"message": "genera un informe de los resultados"}).json()["reply"]
    assert "Aún no hay una simulación" in r
