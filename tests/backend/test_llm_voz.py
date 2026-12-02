"""Modelo de lenguaje libre local (adaptador llama.cpp) y voz Piper: modo alternativo, integración y errores."""
from __future__ import annotations

import os

import pytest

from app.modules.neurovoice import local_llm, piper_tts


@pytest.fixture
def llm_on(monkeypatch):
    monkeypatch.setenv("NEURO_LLM_ENABLED", "1")
    calls = []

    def fake(path, body=None, timeout=60):
        calls.append((path, body))
        if path == "/v1/models":
            return {"data": [{"id": "qwen-prueba"}]}
        return {"model": "qwen-prueba", "choices": [{"message": {"content": "**Hola**. Puedo orientarle; no tengo datos de esa quebrada."}}]}
    monkeypatch.setattr(local_llm, "_req", fake)
    return calls


def test_llm_disabled_is_reported_and_unused(client, reader_h, monkeypatch):
    monkeypatch.setenv("NEURO_LLM_ENABLED", "0")
    st = client.get("/api/neurovoice/agent/provider", headers=reader_h).json()["llm_local"]
    assert st["habilitado"] is False and "red local" in st["nota"]
    r = client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "zxqv blorf wint"}).json()
    assert all(p["herramienta"] != "conversacion_llm_local" for p in r["pasos"])


def test_llm_converses_only_when_no_tool_fits(client, reader_h, llm_on):
    assert local_llm.status()["disponible"] is True
    r = client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "zxqv blorf wint"}).json()
    paso = r["pasos"][0]
    assert paso["herramienta"] == "conversacion_llm_local" and "**" not in paso["respuesta"]
    assert local_llm.NOTE in paso["respuesta"]                       # siempre marcada como generada
    sent = [b for p, b in llm_on if p == "/v1/chat/completions"][0]
    assert "CONTEXTO DEL SISTEMA" in sent["messages"][0]["content"] and "Módulos:" in sent["messages"][0]["content"]
    # Una orden que sí tiene herramienta no pasa por el modelo.
    n = len(llm_on)
    client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "muéstrame las alertas"})
    assert not [b for p, b in llm_on[n:] if p == "/v1/chat/completions"]


def test_llm_down_falls_back(client, reader_h, monkeypatch):
    monkeypatch.setenv("NEURO_LLM_ENABLED", "1")
    monkeypatch.setattr(local_llm, "url", lambda: "http://127.0.0.1:9")     # puerto cerrado
    assert local_llm.status()["disponible"] is False
    r = client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "zxqv blorf wint"}).json()
    assert r["pasos"][0]["herramienta"] == "consulta_general" and "llm_error" in r["pasos"][0]


def test_piper_unconfigured_returns_503(client, reader_h, monkeypatch):
    monkeypatch.setenv("NEURO_PIPER_EXE", "")
    st = client.get("/api/neurovoice/tts/estado", headers=reader_h).json()
    assert st["disponible"] is False and st["problemas"] and st["otras_lenguas"]["qu"].startswith("pendiente")
    r = client.post("/api/neurovoice/tts", headers=reader_h, json={"texto": "hola"})
    assert r.status_code == 503 and "Piper" in r.json()["detail"]
    assert piper_tts.clean_rate(9) == 1.5 and piper_tts.clean_rate(0.1) == 0.5


@pytest.mark.skipif(not os.path.isfile(os.environ.get("NEURO_PIPER_EXE", "") or "x"), reason="Piper no instalado aquí")
def test_piper_real_synthesis(client, reader_h):
    r = client.post("/api/neurovoice/tts", headers=reader_h, json={"texto": "Prueba de voz.", "velocidad": 1.0})
    assert r.status_code == 200 and r.content[:4] == b"RIFF" and len(r.content) > 10_000
