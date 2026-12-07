"""NEUROVOICE agente: red neuronal local de intenciones, permisos en servidor y confirmación de acciones."""
from __future__ import annotations

from app.modules.neurovoice import agent as ag

# Frases que NO están en los ejemplos de entrenamiento (prueba de generalización real).
HELD_OUT = [
    ("por favor llévame al mapa", "navegar"),
    ("necesito ver las alertas", "navegar"),
    ("abre la parte de configuración", "navegar"),
    ("enséñame el simulador 3d", "navegar"),
    ("hazme un resumen general", "resumen_sistema"),
    ("¿cómo va todo en el sistema?", "resumen_sistema"),
    ("¿hay alertas nuevas hoy?", "listar_alertas"),
    ("¿cuánta ram libre hay?", "estado_recursos"),
    ("¿qué modelos tenemos entrenados?", "listar_modelos"),
    ("sincroniza todo con supabase", "sincronizar_supabase"),
    ("anota que el río subió de nivel", "crear_nota"),
    ("activa el modo de investigación", "modo_investigacion"),
    ("¿qué cosas sabes hacer?", "ayuda"),
    ("hola, buenos días", "saludo"),
    ("¿qué es neurogeo?", "consulta_general"),
    ("¿cómo funciona el modelo de caída de rocas?", "consulta_general"),
    ("¿qué módulos funcionan ahora?", "estado_modulos"),
    ("busca datos sobre deslizamientos", "buscar_datasets"),
    ("prepárame una simulación de rocas", "preparar_simulacion"),
    ("explica cómo salió la simulación", "explicar_simulacion"),
    ("¿cómo van los experimentos de la campaña?", "estado_campanas"),
    ("recuerda que trabajo en la cuenca del Santa", "recordar"),
    ("¿qué tienes guardado de mi proyecto?", "consultar_memoria"),
]


def test_intent_net_generalizes_to_unseen_phrases():
    hits = [ag.NET.predict(text)[0] == want for text, want in HELD_OUT]
    acc = sum(hits) / len(hits)
    fails = [t for (t, _), ok in zip(HELD_OUT, hits, strict=True) if not ok]
    print(f"\nPrecisión en frases no vistas: {acc:.0%} ({sum(hits)}/{len(hits)}); fallos: {fails}")
    assert acc >= 0.8, fails


def test_section_slots():
    assert ag.find_section("llévame al mapa")[0] == "/mapa"
    assert ag.find_section("abre neuro lab")[0] == "/lab"
    assert ag.find_section("ve a configuración")[0] == "/configuracion"
    assert ag.find_section("algo sin sección") is None


def test_navigation_executes_directly(client, reader_h):
    r = client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "por favor llévame al mapa"}).json()
    assert r["intencion"] == "navegar" and r["accion"] == {"tipo": "navegar", "ruta": "/mapa"}
    assert "pendiente" not in r


def test_reader_cannot_sync(client, reader_h):
    r = client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "sincroniza con supabase"}).json()
    assert r.get("denegado") is True and "pendiente" not in r


def test_note_requires_confirmation_and_is_user_bound(client, analyst_h, reader_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "anota que la quebrada trae más agua"}).json()
    assert r["intencion"] == "crear_nota" and r["pendiente"]["args"]["texto"]
    pid = r["pendiente"]["id"]
    before = len(client.get("/api/voice-notes", headers=analyst_h).json())
    # otro usuario no puede confirmar la acción
    assert client.post("/api/neurovoice/agent/confirm", headers=reader_h, json={"id": pid}).json()["ok"] is False
    ok = client.post("/api/neurovoice/agent/confirm", headers=analyst_h, json={"id": pid}).json()
    assert ok["ok"] is True and ok["herramienta"] == "crear_nota"
    assert len(client.get("/api/voice-notes", headers=analyst_h).json()) == before + 1
    # una confirmación no se puede reutilizar
    assert client.post("/api/neurovoice/agent/confirm", headers=analyst_h, json={"id": pid}).json()["ok"] is False


def test_unclear_message_is_delegated_not_executed(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h, json={"message": "xqzv plom trrr"}).json()
    assert r.get("delegado") is True and r.get("accion") is None and "pendiente" not in r


def test_tools_listing_marks_permissions(client, reader_h):
    t = {x["clave"]: x for x in client.get("/api/neurovoice/agent/tools", headers=reader_h).json()["herramientas"]}
    assert t["navegar"]["permitida"] is True
    assert t["sincronizar_supabase"]["permitida"] is False and t["sincronizar_supabase"]["requiere_confirmacion"] is True


# ───────────── NEURO AGENT CORE: criterios de éxito del prompt ─────────────
from app.modules.neurovoice import orchestrator as orch  # noqa: E402


def test_split_multi_step_orders():
    assert orch.split_tasks("NEURO, abre el mapa y luego dame un resumen") == ["abre el mapa", "dame un resumen"]
    assert len(orch.split_tasks("a; b; c; d; e; f")) == orch.MAX_STEPS        # límite de pasos


def test_criterion_1_system_and_modules(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "NEURO, revisa el estado del sistema y dime qué módulos están disponibles"}).json()
    tools = [s["herramienta"] for s in r["pasos"]]
    assert "estado_modulos" in tools and r["estado"] == "COMPLETED"
    assert "módulos registrados en NEUROCORE" in r["reply"]


def test_criterion_2_datasets_for_rockfall(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "NEURO, revisa los datasets disponibles para caída de rocas"}).json()
    assert r["pasos"][0]["herramienta"] == "buscar_datasets" and r["estado"] == "COMPLETED"
    assert "caida de rocas" in r["reply"] or "No encontré" in r["reply"]      # resultado real, sea cual sea


def test_criterion_3_prepare_simulation_never_runs_it(client, analyst_h, reader_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "NEURO, prepara una simulación de caída de rocas"}).json()
    assert r["pasos"][0]["herramienta"] == "preparar_simulacion" and "pendiente" not in r
    assert "DEM" in r["reply"]
    lector = client.post("/api/neurovoice/agent", headers=reader_h,
                         json={"message": "prepara una simulación de caída de rocas"}).json()
    assert lector.get("denegado") is True


def test_criterion_4_explain_simulation(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "NEURO, explícame los resultados de esta simulación"}).json()
    assert r["pasos"][0]["herramienta"] == "explicar_simulacion" and r["reply"]


def test_multi_step_waits_then_continues_after_confirmation(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "anota que revisar la quebrada y luego dame un resumen"}).json()
    assert r["estado"] == "WAITING_CONFIRMATION"
    assert [s["estado"] for s in r["pasos"]] == ["WAITING_CONFIRMATION", "WAITING"]
    ok = client.post("/api/neurovoice/agent/confirm", headers=analyst_h, json={"id": r["pendiente"]["id"]}).json()
    assert ok["estado"] == "COMPLETED" and [s["estado"] for s in ok["pasos"]] == ["COMPLETED", "COMPLETED"]
    assert "Resumen del sistema" in ok["reply"]


def test_cancel_stops_the_plan(client, analyst_h):
    r = client.post("/api/neurovoice/agent", headers=analyst_h,
                    json={"message": "anota que esto no debe guardarse y luego dame un resumen"}).json()
    c = client.post("/api/neurovoice/agent/confirm", headers=analyst_h,
                    json={"id": r["pendiente"]["id"], "aceptar": False}).json()
    assert c["estado"] == "CANCELLED" and all(s["estado"] == "CANCELLED" for s in c["pasos"])
    notes = client.get("/api/voice-notes", headers=analyst_h).json()
    assert not any("no debe guardarse" in n["body"] for n in notes)


def test_executions_are_traced_per_user(client, analyst_h, reader_h, admin_h):
    client.post("/api/neurovoice/agent", headers=reader_h, json={"message": "abre el mapa"})
    mine = client.get("/api/neurovoice/agent/executions", headers=reader_h).json()
    assert mine and all(e["usuario"] == mine[0]["usuario"] for e in mine)
    assert mine[0]["pasos"][0]["herramienta"] == "navegar" and mine[0]["estado"] == "COMPLETED"
    assert len(client.get("/api/neurovoice/agent/executions", headers=admin_h).json()) >= len(mine)


def test_provider_is_local_and_external_not_used(client, reader_h):
    p = client.get("/api/neurovoice/agent/provider", headers=reader_h).json()
    assert p["activo"] == "local"
    ext = [x for x in p["proveedores"] if x["kind"] == "externo"]
    assert ext and not any(x["active"] for x in ext)


def test_presentarse_intent_and_reply():
    from app.modules.neurovoice import agent
    for frase in ("preséntate", "NEURO, preséntate ante el jurado", "¿quién eres?"):
        assert agent.NET.predict(frase)[0] == "presentarse"
    assert agent.NET.predict("hola")[0] == "saludo"
    assert "Jesús Ramírez Valverde" in agent._presentarse(None, None, {}).reply
