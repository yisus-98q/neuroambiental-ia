"""Explicaciones del asistente: salen del registro de NEUROCORE y de la documentación reales, citando fuentes."""
from __future__ import annotations

from app.modules.neurovoice import agent as ag
from app.modules.neurovoice import knowledge_tools as kt
from app.neurocore.registry import registry

AGENT = "/api/neurovoice/agent"


def test_intents_route_to_explanations_without_stealing_the_old_ones():
    for text, want in [("explícame qué es esta plataforma", "explain_platform"),
                       ("explícame el proyecto", "explain_platform"),
                       ("cómo funciona el módulo de predicción ambiental", "explain_module"),
                       ("explícame el módulo neurodisaster", "explain_module"),
                       ("qué módulos funcionan ahora", "estado_modulos"),
                       ("hola, buenos días", "saludo"),
                       ("prepárame una simulación de rocas", "preparar_simulacion")]:
        assert ag.NET.predict(text)[0] == want, text


def test_find_module_by_name_codename_or_keyword():
    assert kt.find_module("explícame el módulo neurodisaster").key == "disasters"
    assert kt.find_module("qué hace neurodata").key == "neurodata"
    assert kt.find_module("cuéntame del tiempo que hará mañana") is None


def test_platform_explanation_uses_real_counts_and_cites_sources(client, reader_h):
    r = client.post(AGENT, headers=reader_h, json={"message": "explícame qué es esta plataforma"}).json()["reply"]
    reg = registry.all()
    by = {s: sum(d.status.value == s for d in reg) for s in ("operativo", "parcial", "en_desarrollo")}
    assert f"{len(reg)} módulos registrados" in r and f"{by['operativo']} operativos" in r and f"{by['en_desarrollo']} en desarrollo" in r
    assert "no son alertas oficiales" in r and "Fuentes:" in r and "AGENTS.md" in r
    assert "*" not in r and "`" not in r                    # se lee en voz alta: sin marcas de Markdown


def test_module_explanation_comes_from_the_descriptor(client, reader_h):
    r = client.post(AGENT, headers=reader_h, json={"message": "explícame el módulo neurodisaster"}).json()["reply"]
    d = registry.get("disasters")
    done = sum(c.implemented for c in d.capabilities)
    assert (d.codename or d.name) in r and f"{done} de {len(d.capabilities)} capacidades implementadas" in r
    assert "Entradas:" in r and "Limitación principal:" in r and "Fuentes:" in r and d.limitations[0][:40] in r
    assert "*" not in r and "`" not in r


def test_unknown_module_is_asked_not_invented(client, reader_h):
    r = client.post(AGENT, headers=reader_h, json={"message": "explícame el módulo de teletransportación"}).json()["reply"]
    assert "¿De qué módulo" in r or "módulo" in r
    assert "teletransportación" not in r.replace("explícame el módulo de teletransportación", "")
