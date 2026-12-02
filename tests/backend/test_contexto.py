"""Contexto multi-turno del asistente de voz y memoria de proyecto más larga."""
from __future__ import annotations

from app.modules.neurovoice import orchestrator as orch

AGENT = "/api/neurovoice/agent"


def test_repeat_reruns_the_last_real_order_and_ignores_earlier_repeats():
    hist = [{"role": "usuario", "content": "¿hay alertas nuevas hoy?"}, {"role": "asistente", "content": "..."},
            {"role": "usuario", "content": "repite"}, {"role": "asistente", "content": "..."}]
    assert orch.resolve_followup("otra vez", hist)[0] == "¿hay alertas nuevas hoy?"
    assert orch.resolve_followup("NEURO, repítelo", hist)[0] == "¿hay alertas nuevas hoy?"
    text, prev = orch.resolve_followup("¿cuánta ram libre hay?", hist)
    assert text == "¿cuánta ram libre hay?" and prev == "¿hay alertas nuevas hoy?"
    assert orch.resolve_followup("repite", [])[0] == "repite"            # sin historial no inventa nada


def test_only_the_last_turns_are_used():
    old = [{"role": "usuario", "content": "orden antigua"}] + [
        {"role": "asistente", "content": "x"} for _ in range(orch.CONTEXT_TURNS)]
    assert orch.resolve_followup("repite", old)[0] == "repite"            # la orden quedó fuera de la ventana


def test_conversation_is_kept_and_repeat_gives_the_same_answer(client, analyst_h):
    a = client.post(AGENT, headers=analyst_h, json={"message": "¿hay alertas nuevas hoy?"}).json()
    cid = a["conversation_id"]
    b = client.post(AGENT, headers=analyst_h, json={"message": "repite", "conversation_id": cid}).json()
    assert b["conversation_id"] == cid and b["reply"] == a["reply"]
    msgs = client.get(f"/api/neurovoice/conversations/{cid}", headers=analyst_h).json()["messages"]
    assert [m["role"] for m in msgs] == ["usuario", "asistente", "usuario", "asistente"]
    assert msgs[1]["meta"]["herramientas"] == msgs[3]["meta"]["herramientas"]


def test_conversations_of_the_agent_are_private(client, analyst_h, admin_h):
    cid = client.post(AGENT, headers=analyst_h, json={"message": "hola, buenos días"}).json()["conversation_id"]
    r = client.post(AGENT, headers=admin_h, json={"message": "repite", "conversation_id": cid})
    assert r.status_code == 404


def test_repeat_does_not_skip_confirmation(client, analyst_h):
    first = client.post(AGENT, headers=analyst_h, json={"message": "olvida todo"}).json()
    assert first["estado"] == "WAITING_CONFIRMATION"
    again = client.post(AGENT, headers=analyst_h, json={"message": "repite", "conversation_id": first["conversation_id"]}).json()
    assert again["estado"] == "WAITING_CONFIRMATION"      # repetir vuelve a pedir confirmación


def test_memory_keeps_and_recalls_longer_notes(client, analyst_h):
    nota = ("la cuenca del Santa tiene tres quebradas críticas, el inventario de INGEMMET se usa como verdad de campo, "
            "el DEM base es GLO30 de 30 metros, la división espacial es obligatoria para cualquier modelo y las métricas "
            "aleatorias solo sirven como referencia")          # ≈ 280 caracteres (antes se cortaba a 100-120)
    client.post(AGENT, headers=analyst_h, json={"message": "recuerda que " + nota})
    r = client.post(AGENT, headers=analyst_h, json={"message": "¿qué recuerdas?"}).json()["reply"]
    assert nota in r
