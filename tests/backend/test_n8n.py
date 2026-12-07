"""NEURO AUTOMATION (n8n): opcional, solo workflows registrados, permisos, firma e idempotencia. Sin red real."""
from __future__ import annotations

import json

import pytest

from app.integrations.n8n import client as n8n
from app.integrations.n8n import engine

SECRET = "secreto-de-prueba-123"


@pytest.fixture
def no_n8n(monkeypatch):
    for k in ("N8N_URL", "N8N_API_KEY", "N8N_WEBHOOK_SECRET"):
        monkeypatch.setenv(k, "")


class FakeN8n:
    calls: list = []

    def __init__(self, *_):
        pass

    def ping(self):
        return {"ok": True, "workflows_visibles": 1}

    def trigger(self, path, payload):
        FakeN8n.calls.append((path, payload))
        return {"http": 200, "respuesta": {"eco": payload["parametros"]}}


@pytest.fixture
def fake_active(monkeypatch):
    FakeN8n.calls = []
    monkeypatch.setattr(n8n, "get_client", lambda: FakeN8n())
    base = engine.registry()
    monkeypatch.setattr(engine, "registry", lambda: [engine.Workflow(**{**w.__dict__, "activo": True}) for w in base])
    return FakeN8n


def test_unconfigured_is_reported_without_blocking(client, analyst_h, no_n8n):
    st = client.get("/api/automation/status", headers=analyst_h).json()
    assert st["configurado"] is False and st["conectado"] is False and st["workflows_registrados"] >= 1
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "NEURO, revisa si n8n está conectado"}).json()
    assert r["pasos"][0]["herramienta"] == "n8n_estado" and "no está configurado" in r["reply"]


def test_registry_listing_and_permissions(client, analyst_h, reader_h):
    wfs = client.get("/api/automation/workflows", headers=analyst_h).json()
    assert any(w["id"] == "neuro-prueba" for w in wfs) and all("webhook_path" not in w for w in wfs)
    assert client.get("/api/automation/workflows", headers=reader_h).status_code == 403
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "muéstrame las automatizaciones disponibles"}).json()
    assert r["pasos"][0]["herramienta"] == "n8n_listar" and "neuro-prueba" in r["reply"]


def test_unknown_and_inactive_workflows_are_never_run(client, analyst_h, no_n8n, monkeypatch):
    base = engine.registry()  # el registro real puede tener workflows activos: se fuerza inactivo
    monkeypatch.setattr(engine, "registry", lambda: [engine.Workflow(**{**w.__dict__, "activo": False}) for w in base])
    assert client.post("/api/automation/execute", headers=analyst_h, json={"workflow_id": "borrar-todo"}).status_code == 404
    r = client.post("/api/automation/execute", headers=analyst_h, json={"workflow_id": "neuro-prueba", "parametros": {"mensaje": "x"}})
    assert r.status_code == 409 and "no activo" in r.json()["detail"]


def test_param_validation_and_execution_with_fake(client, analyst_h, fake_active):
    bad = client.post("/api/automation/execute", headers=analyst_h, json={"workflow_id": "neuro-prueba", "parametros": {"otro": 1}})
    assert bad.status_code == 409 and "no admitidos" in bad.json()["detail"]
    ok = client.post("/api/automation/execute", headers=analyst_h,
                     json={"workflow_id": "neuro-prueba", "parametros": {"mensaje": "hola"}}).json()
    assert ok["http"] == 200 and fake_active.calls[-1][0] == "neuro-prueba"


def test_agent_runs_workflow_only_after_confirmation(client, analyst_h, fake_active):
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "NEURO, ejecuta el workflow de prueba"}).json()
    assert r["estado"] == "WAITING_CONFIRMATION" and r["pendiente"]["args"]["workflow_id"] == "neuro-prueba"
    assert fake_active.calls == []                                   # nada se ejecutó antes de confirmar
    ok = client.post("/api/neurovoice/agent/confirm", headers=analyst_h, json={"id": r["pendiente"]["id"]}).json()
    assert ok["estado"] == "COMPLETED" and len(fake_active.calls) == 1


def test_events_require_signature_and_are_idempotent(client, analyst_h, monkeypatch):
    body = json.dumps({"event_id": "evt-001", "type": "procesamiento_completado", "workflow": "neuro-prueba",
                       "payload": {"ok": True}}).encode()
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", "")
    assert client.post("/api/automation/events", content=body).status_code == 401          # sin secreto: cerrado
    monkeypatch.setenv("N8N_WEBHOOK_SECRET", SECRET)
    assert client.post("/api/automation/events", content=body, headers={"X-Neuro-Signature": "sha256=malo"}).status_code == 401
    sig = {"X-Neuro-Signature": n8n.sign(SECRET, body)}
    assert client.post("/api/automation/events", content=body, headers=sig).json()["estado"] == "recibido"
    assert client.post("/api/automation/events", content=body, headers=sig).json()["estado"] == "duplicado"
    evs = client.get("/api/automation/events", headers=analyst_h).json()
    assert sum(e["event_id"] == "evt-001" for e in evs) == 1


def test_client_never_leaks_key():
    c = n8n.N8nClient(n8n.N8nConfig("https://n8n.example.org", "clave-api-secreta", SECRET, 10))
    assert "clave-api-secreta" not in repr(c) and "clave-api-secreta" not in c._clean("error clave-api-secreta")


def test_status_without_api_key_is_not_reported_as_down(monkeypatch):
    from app.modules.neurovoice import agent
    monkeypatch.setattr(engine, "status", lambda: {"configurado": True, "conectado": False, "clave_api": False,
                                                   "workflows_registrados": 2, "workflows_activos": 2, "error": "Falta N8N_API_KEY"})
    msg = agent._n8n_estado(None, None, {}).reply
    assert "puedo ejecutar sus 2 workflows" in msg and "no responde" not in msg
