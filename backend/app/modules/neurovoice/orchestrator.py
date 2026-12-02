"""NEURO AGENT CORE · Orquestador: ciclo del agente con plan de varios pasos, estados reales, límites y trazabilidad.

Ciclo: recibir → interpretar (red neuronal local) → planificar (dividir en pasos) → verificar permisos →
confirmar si el paso modifica algo → ejecutar herramienta registrada → observar resultado → continuar o detenerse
→ informar. Límites: MAX_STEPS pasos por orden, sin reintentos automáticos de acciones que modifican, y una
confirmación caduca a los PENDING_TTL_S segundos. El agente nunca se autoriza a sí mismo.
"""
from __future__ import annotations

import copy
import re
import secrets
import threading
import time
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import User
from app.models.agent import AgentExecution
from app.modules.neurovoice import agent as ag
from app.modules.neurovoice import local_llm
from app.modules.neurovoice.providers import active_provider

MAX_STEPS = 4
PENDING_TTL_S = 120
CONTEXT_TURNS = 20          # mensajes anteriores de la conversación que el agente tiene en cuenta
SHORT_FOLLOWUP_WORDS = 8    # una frase corta que no se entiende sola se interpreta con la orden anterior
STATES = ("IDLE", "LISTENING", "INTERPRETING", "PLANNING", "WAITING_CONFIRMATION", "EXECUTING", "OBSERVING",
          "RETRYING", "COMPLETED", "FAILED", "CANCELLED")

_SPLIT = re.compile(r"\s*(?:;|\.\s+(?:luego|despues|después|tambien|también)\s*,?|,?\s+y\s+(?:luego|despues|después|tambien|también|ademas|además)\s*,?|,\s*(?:luego|despues|después)\s*,?)\s*", re.I)
_WAKE = re.compile(r"^\s*(?:neuro(?:voice)?|oye neuro|hey neuro)\s*[,:]?\s*", re.I)

_REPEAT = re.compile(r"^(?:y\s+)?(?:repite(?:lo)?|repítelo|otra vez|de nuevo|lo mismo|vuelve a hacerlo|hazlo (?:otra vez|de nuevo))"
                     r"(?![a-záéíóúñ])", re.I)

_PENDING: dict[str, dict] = {}
_LOCK = threading.Lock()


def split_tasks(text: str) -> list[str]:
    text = _WAKE.sub("", text.strip())
    parts = [p.strip(" ,.") for p in _SPLIT.split(text) if p and p.strip(" ,.")]
    return parts[:MAX_STEPS] or [text]


def _step(n: int, texto: str, previous: str | None = None) -> dict:
    intent, conf, top = active_provider().interpret(texto)
    if previous and conf < ag.CONFIDENCE_MIN and len(texto.split()) <= SHORT_FOLLOWUP_WORDS:
        # Seguimiento corto («¿y eso?», «más detalle»): se interpreta junto a la orden anterior si así se entiende mejor.
        texto2 = f"{previous} {texto}"
        i2, c2, t2 = active_provider().interpret(texto2)
        if c2 >= ag.CONFIDENCE_MIN and c2 > conf:
            intent, conf, top, texto = i2, c2, t2, texto2
    return {"n": n, "texto": texto, "intencion": intent, "confianza": round(conf, 3), "alternativas": top,
            "herramienta": intent, "estado": "PLANNED", "respuesta": None}


def resolve_followup(text: str, history: list[dict] | None) -> tuple[str, str | None]:
    """Devuelve (orden efectiva, orden anterior del usuario). «Repite» reejecuta la última orden real: pasa de nuevo
    por permisos y confirmación, así que repetir nunca se salta ninguna comprobación."""
    users = [m["content"] for m in (history or [])[-CONTEXT_TURNS:] if m.get("role") == "usuario"
             and not _REPEAT.match(_WAKE.sub("", m["content"]).strip())]
    previous = users[-1] if users else None
    if previous and _REPEAT.match(_WAKE.sub("", text).strip()):
        return previous, None
    return text, previous


def _run_tool(db: Session, user: User, step: dict, args: dict) -> None:
    tool = ag.TOOLS[step["herramienta"]]
    step["estado"] = "EXECUTING"
    t0 = time.perf_counter()
    try:
        r = tool.run(db, user, args)
        step.update(estado="COMPLETED", respuesta=r.reply, accion=r.action, datos=r.data)
    except Exception as exc:  # noqa: BLE001 - se registra y se informa; no se reintenta una acción con efectos
        db.rollback()
        step.update(estado="FAILED", respuesta=f"La herramienta «{tool.description}» falló: {str(exc)[:200]}")
    step["ms"] = round((time.perf_counter() - t0) * 1000, 1)


def _advance(db: Session, user: User, steps: list[dict], start: int,
             last_module: str | None = None, ctx: dict | None = None,
             history: list[dict] | None = None) -> tuple[str, dict | None]:
    """Ejecuta pasos desde `start`. Se detiene en el primero que requiere confirmación."""
    from app.modules.neurovoice.service import build_reply
    from app.neurocore.registry import registry
    for i in range(start, len(steps)):
        s = steps[i]
        if s["estado"] in ("COMPLETED", "FAILED", "DENIED"):
            continue
        tool = ag.TOOLS.get(s["herramienta"])
        if s["confianza"] < ag.CONFIDENCE_MIN or tool is None or tool.run is None:
            reply, it = build_reply(db, s["texto"], registry, last_module=last_module)   # pregunta de conocimiento
            s.update(estado="COMPLETED", herramienta="consulta_general", respuesta=reply, delegado=True,
                     modulo=it.module_key)
            if it.intent == "desconocida" and local_llm.enabled():
                # Ninguna herramienta ni regla encaja: conversa el modelo libre local, anclado al estado real.
                try:
                    r = local_llm.chat(s["texto"], local_llm.system_context(db, registry), history)
                    s.update(herramienta="conversacion_llm_local", respuesta=f"{r['texto']} ({local_llm.NOTE})",
                             llm={"modelo": r["modelo"], "ms": r["ms"]})
                except RuntimeError as exc:      # modo alternativo: se queda la respuesta de reglas
                    s["llm_error"] = str(exc)
            continue
        if not ag.allowed(user, tool):
            s.update(estado="DENIED", respuesta=f"Sin permiso para «{tool.description.lower()}»: requiere el rol {tool.min_role}.")
            continue
        args = tool.args(s["texto"])
        s["args"] = args
        # n8n: si el workflow no está en el registro no hay nada que confirmar (se informa directamente)
        if tool.confirm and not (tool.key == "n8n_ejecutar" and not args.get("workflow_id")):
            s["estado"] = "WAITING_CONFIRMATION"
            s["respuesta"] = ag._confirm_text(tool, args)
            for rest in steps[i + 1:]:
                rest["estado"] = "WAITING"
            pid = secrets.token_urlsafe(12)
            with _LOCK:
                now = time.time()
                for k in [k for k, v in _PENDING.items() if v["expira"] < now]:
                    _PENDING.pop(k, None)
                _PENDING[pid] = {"usuario": user.id, "indice": i, "expira": now + PENDING_TTL_S}
            return "WAITING_CONFIRMATION", {"id": pid, "herramienta": tool.key, "args": args, "paso": s["n"]}
        # El contexto de la conversación solo se entrega a las herramientas que lo piden y NO se guarda en el plan.
        _run_tool(db, user, s, {**args, "_ctx": ctx if ctx is not None else {}} if tool.needs_ctx else args)
    states = {s["estado"] for s in steps}
    return ("FAILED" if "FAILED" in states and "COMPLETED" not in states else "COMPLETED"), None


def _summary(steps: list[dict]) -> str:
    return " ".join(s["respuesta"] for s in steps if s.get("respuesta"))


def _last_action(steps: list[dict]) -> dict | None:
    acts = [s.get("accion") for s in steps if s.get("accion")]
    return acts[-1] if acts else None


def _save(db: Session, ex: AgentExecution, steps: list[dict], state: str, t0: float) -> None:
    ex.plan = [{k: v for k, v in s.items() if k != "datos"} for s in steps]
    ex.state = state
    ex.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
    if state in ("COMPLETED", "FAILED", "CANCELLED"):
        ex.finished_at = datetime.now(UTC)
    db.add(ex)
    db.commit()


def run(db: Session, user: User, text: str, history: list[dict] | None = None, last_module: str | None = None,
        context: dict | None = None) -> dict:
    t0 = time.perf_counter()
    ctx = copy.deepcopy(context) if context else {}      # contexto de la conversación (fenómeno, parámetros, última simulación)
    text, previous = resolve_followup(text, history)
    steps = [_step(i + 1, t, previous) for i, t in enumerate(split_tasks(text))]
    ex = AgentExecution(user_id=user.id, request=text[:2000], provider=active_provider().key, state="PLANNING")
    state, pending = _advance(db, user, steps, 0, last_module, ctx, history)
    _save(db, ex, steps, state, t0)
    if pending:
        with _LOCK:
            _PENDING[pending["id"]]["ejecucion"] = ex.id
    out = _response(ex, steps, state, pending)
    out["contexto"] = ctx
    return out


def confirm(db: Session, user: User, pid: str, accept: bool = True) -> dict:
    with _LOCK:
        p = _PENDING.get(pid)
        if not p or p["usuario"] != user.id or p["expira"] < time.time() or "ejecucion" not in p:
            return {"ok": False, "estado": "FAILED", "reply": "Esa confirmación ya no es válida (caducó o no es suya). Repita la orden."}
        _PENDING.pop(pid)
    ex = db.get(AgentExecution, p["ejecucion"])
    if ex is None:
        return {"ok": False, "estado": "FAILED", "reply": "No encontré la ejecución pendiente."}
    t0 = time.perf_counter()
    steps = list(ex.plan or [])
    i = p["indice"]
    if not accept:
        for s in steps[i:]:
            s["estado"] = "CANCELLED"
        steps[i]["respuesta"] = "Acción cancelada por el usuario."
        _save(db, ex, steps, "CANCELLED", t0)
        return {"ok": True, **_response(ex, steps, "CANCELLED", None)}
    tool = ag.TOOLS[steps[i]["herramienta"]]
    if not ag.allowed(user, tool):     # el permiso se vuelve a comprobar al ejecutar
        steps[i].update(estado="DENIED", respuesta="Sin permiso para esa acción.")
        _save(db, ex, steps, "FAILED", t0)
        return {"ok": False, **_response(ex, steps, "FAILED", None)}
    _run_tool(db, user, steps[i], steps[i].get("args") or {})
    for s in steps[i + 1:]:
        s["estado"] = "PLANNED"
    state, pending = _advance(db, user, steps, i + 1)
    _save(db, ex, steps, state, t0)
    if pending:
        with _LOCK:
            _PENDING[pending["id"]]["ejecucion"] = ex.id
    return {"ok": steps[i]["estado"] == "COMPLETED", "herramienta": tool.key, **_response(ex, steps, state, pending)}


def _response(ex: AgentExecution, steps: list[dict], state: str, pending: dict | None) -> dict:
    first = steps[0]
    out = {"ejecucion_id": ex.id, "estado": state, "proveedor": ex.provider, "pasos": steps,
           "reply": _summary(steps), "accion": _last_action(steps), "pendiente": pending,
           # compatibilidad: campos del primer paso
           "intencion": first["intencion"], "confianza": first["confianza"], "metodo": active_provider().method}
    if len(steps) == 1:
        if first.get("delegado"):
            out["delegado"] = True
        if first["estado"] == "DENIED":
            out["denegado"] = True
    if pending is None:
        out.pop("pendiente")
    return out
