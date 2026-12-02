"""Herramientas territoriales del agente: completar lo que falta, ejecutar NEUROSIM de verdad y explicar con datos reales."""
from __future__ import annotations

import pytest

from app.modules.neurovoice import territorial_tools as tt

AGENT = "/api/neurovoice/agent"


@pytest.fixture(autouse=True)
def _small(monkeypatch):
    monkeypatch.setitem(tt.SIM_DEFAULTS, "n", 32)          # dominio mínimo: la prueba ejecuta el motor real, pero rápido
    monkeypatch.setitem(tt.SIM_DEFAULTS, "viviendas", 6)


def test_parse_only_extracts_what_the_user_said():
    assert tt.parse("simula un huaico con 20 viviendas y alerta a los 5 min") == {"tipo": "huayco", "viviendas": 20, "alerta_min": 5.0}
    assert tt.parse("simula una rotura de laguna")["tipo"] == "aluvion"
    assert tt.parse("simula el efecto del Fenómeno El Niño") == {"tipo": "lluvia", "nota_nino": True}
    assert tt.parse("hola") == {}


def test_intents_route_to_the_territorial_tools():
    from app.modules.neurovoice import agent as ag
    for text, want in [("quiero simular un huaico en esta zona", "simulacion_preparar"),
                       ("simula una lluvia intensa", "simulacion_preparar"),
                       ("compara el escenario con prevención y sin prevención", "simulacion_ejecutar"),
                       ("explícame por qué esa zona es vulnerable", "explicar_vulnerabilidad"),
                       ("prepárame una simulación de rocas", "preparar_simulacion")]:   # lo anterior no se pisa
        assert ag.NET.predict(text)[0] == want, text


def test_full_conversation_asks_runs_and_explains(client, analyst_h):
    r1 = client.post(AGENT, headers=analyst_h, json={"message": "simula un huayco"}).json()
    cid = r1["conversation_id"]
    assert "Preparé el escenario" in r1["reply"] and "SINTÉTICO" in r1["reply"] and r1["contexto"]["sim"]["listo"] is True

    r2 = client.post(AGENT, headers=analyst_h, json={"message": "sí, compara los escenarios", "conversation_id": cid}).json()
    assert "Terminé las simulaciones" in r2["reply"] and r2["estado"] == "COMPLETED", r2["reply"]
    ult = r2["contexto"]["sim"]["ultimo"]
    assert set(ult["resumen"]) == {"A", "B", "C"} and ult["viviendas"] == 6
    assert "A (sin medidas)" in r2["reply"] and "simulado" in r2["reply"]
    assert tt.last_result(next(iter(tt.LAST))) is not None            # el resultado completo queda para verlo en 3D

    r3 = client.post(AGENT, headers=analyst_h, json={"message": "explícame los resultados de la simulación territorial", "conversation_id": cid}).json()
    assert "Personas a salvo" in r3["reply"] and "hipotética" in r3["reply"]
    r4 = client.post(AGENT, headers=analyst_h, json={"message": "explícame por qué esa zona es vulnerable", "conversation_id": cid}).json()
    assert "ninguna vivienda" in r4["reply"] or "vivienda " in r4["reply"]


def test_missing_phenomenon_and_missing_context_are_asked_not_invented(client, analyst_h):
    r = client.post(AGENT, headers=analyst_h, json={"message": "ejecuta la simulación territorial"}).json()
    assert "Todavía no hay un escenario" in r["reply"]
    c = client.post(AGENT, headers=analyst_h, json={"message": "explícame los resultados de la simulación territorial"}).json()
    assert "Aún no hay resultados" in c["reply"]


def test_reader_can_prepare_but_not_run(client, reader_h):
    r1 = client.post(AGENT, headers=reader_h, json={"message": "simula un aluvión"}).json()
    r2 = client.post(AGENT, headers=reader_h, json={"message": "sí, compara los escenarios", "conversation_id": r1["conversation_id"]}).json()
    assert r2["pasos"][0]["estado"] == "DENIED" and "analista" in r2["reply"]


def test_context_is_per_conversation(client, analyst_h):
    client.post(AGENT, headers=analyst_h, json={"message": "simula un huayco"})
    other = client.post(AGENT, headers=analyst_h, json={"message": "ejecuta la simulación territorial"}).json()   # conversación nueva
    assert "Todavía no hay un escenario" in other["reply"]


def test_last_result_is_served_to_its_owner_only(client, analyst_h, reader_h):
    cid = client.post(AGENT, headers=analyst_h, json={"message": "simula un huayco"}).json()["conversation_id"]
    client.post(AGENT, headers=analyst_h, json={"message": "sí, compara los escenarios", "conversation_id": cid})
    mine = client.get("/api/neurosim/asistente/ultimo", headers=analyst_h)
    assert mine.status_code == 200 and mine.json()["tipo"] == "huayco" and set(mine.json()["escenarios"]) == {"A", "B", "C"}
    assert mine.json()["parametros"]["n"] == 32 and mine.json()["procedencia"] == "simulado"
    assert client.get("/api/neurosim/asistente/ultimo", headers=reader_h).status_code == 404     # otro usuario: nada
