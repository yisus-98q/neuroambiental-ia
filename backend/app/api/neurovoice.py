from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import get_current_user
from app.database.session import get_db
from app.models import Conversation, ConversationMessage, User
from app.modules.neurovoice.contracts import available_providers
from app.modules.neurovoice.service import build_reply
from app.neurocore.registry import registry
from pydantic import BaseModel, Field

from app.schemas import ChatIn, ChatOut

router = APIRouter(prefix="/api/neurovoice", tags=["NEUROVOICE IA"])


def _own(db: Session, conv_id: str, user: User) -> Conversation:
    conv = db.scalar(select(Conversation).options(selectinload(Conversation.messages))
                     .where(Conversation.id == conv_id))
    if conv is None or conv.user_id != user.id:
        raise HTTPException(404, "Conversación no encontrada.")
    return conv


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ChatOut:
    if body.conversation_id:
        conv = _own(db, body.conversation_id, user)
    else:
        conv = Conversation(user_id=user.id, title=body.message[:80])
        db.add(conv)
        db.flush()
    # Memoria de sesión: el módulo de la última respuesta permite preguntas de seguimiento («explícame más»).
    last = next((m.meta.get("module_key") for m in reversed(conv.messages or [])
                 if m.role == "asistente" and m.meta), None) if body.conversation_id else None
    if (not last or body.context_module == "simulator") and body.context_module and registry.get(body.context_module):
        last = body.context_module   # contexto de la pantalla actual (p. ej. «explícame esto» en NEURODISASTER)
    reply, it = build_reply(db, body.message, registry, last_module=last, context_ref=body.context_ref)
    db.add(ConversationMessage(conversation_id=conv.id, role="usuario", content=body.message))
    db.add(ConversationMessage(conversation_id=conv.id, role="asistente", content=reply,
                               meta={"intent": it.intent, "module_key": it.module_key,
                                     "matched_keywords": it.matched_keywords, "method": it.method}))
    db.commit()
    return ChatOut(conversation_id=conv.id, reply=reply, intent=it.intent, module_key=it.module_key,
                   method=it.method)


@router.get("/capabilities")
def capabilities() -> dict:
    """Qué etapas de voz existen realmente (ASR, TTS, idiomas, herramientas)."""
    return available_providers()


@router.get("/conversations")
def conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id)
                      .order_by(Conversation.created_at.desc()).limit(50))
    return [{"id": c.id, "title": c.title, "created_at": c.created_at} for c in rows]


@router.get("/conversations/{conv_id}")
def conversation(conv_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    conv = _own(db, conv_id, user)
    return {"id": conv.id, "title": conv.title, "messages": [
        {"role": m.role, "content": m.content, "created_at": m.created_at, "meta": m.meta} for m in conv.messages]}


# ───────────── NEURO AGENT CORE (NEUROVOICE es su interfaz de voz y texto) ─────────────
class ConfirmIn(BaseModel):
    id: str = Field(min_length=8, max_length=40)
    aceptar: bool = True


@router.post("/agent")
def agent(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Interpreta la orden, planifica los pasos y ejecuta las herramientas registradas.
    Consultar y navegar se ejecuta al momento; lo que modifica algo espera confirmación."""
    from app.modules.neurovoice import orchestrator

    # Conversación persistente: el agente recuerda los últimos mensajes y el módulo del que se hablaba.
    if body.conversation_id:
        conv = _own(db, body.conversation_id, user)
    else:
        conv = Conversation(user_id=user.id, title=body.message[:80])
        db.add(conv)
        db.flush()
    past = list(conv.messages or [])[-orchestrator.CONTEXT_TURNS:]
    history = [{"role": m.role, "content": m.content} for m in past]
    last = next((m.meta.get("module_key") for m in reversed(past) if m.role == "asistente" and m.meta), None)
    if (not last or body.context_module == "simulator") and body.context_module and registry.get(body.context_module):
        last = body.context_module
    context = next((m.meta.get("contexto") for m in reversed(past) if m.role == "asistente" and m.meta and m.meta.get("contexto")), None)
    out = orchestrator.run(db, user, body.message, history=history, last_module=last, context=context)
    module = next((s.get("modulo") for s in out["pasos"] if s.get("modulo")), None) or last
    db.add(ConversationMessage(conversation_id=conv.id, role="usuario", content=body.message))
    db.add(ConversationMessage(conversation_id=conv.id, role="asistente", content=out["reply"][:4000],
                               meta={"module_key": module, "ejecucion_id": out["ejecucion_id"],
                                     "herramientas": [s["herramienta"] for s in out["pasos"]],
                                     "contexto": out.get("contexto") or None}))
    db.commit()
    out["conversation_id"] = conv.id
    return out


@router.post("/agent/confirm")
def agent_confirm(body: ConfirmIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    from app.modules.neurovoice import orchestrator

    return orchestrator.confirm(db, user, body.id, body.aceptar)


@router.get("/agent/tools")
def agent_tools(user: User = Depends(get_current_user)) -> dict:
    from app.modules.neurovoice import agent as ag
    from app.modules.neurovoice import orchestrator

    return {"metodo": "Perceptrón multicapa local (scikit-learn) sobre n-gramas de caracteres; sin servicios externos.",
            "umbral_confianza": ag.CONFIDENCE_MIN, "max_pasos": orchestrator.MAX_STEPS,
            "herramientas": [{"clave": t.key, "descripcion": t.description, "rol_minimo": t.min_role,
                              "requiere_confirmacion": t.confirm, "permitida": ag.allowed(user, t),
                              "ejemplos": t.examples[:3]} for t in ag.TOOLS.values()]}


@router.get("/agent/provider")
def agent_provider(_: User = Depends(get_current_user)) -> dict:
    from dataclasses import asdict

    from app.modules.neurovoice import providers

    from app.modules.neurovoice import local_llm

    return {"solicitado": providers.requested(), "activo": providers.active_provider().key,
            "proveedores": [asdict(p) for p in providers.status()], "llm_local": local_llm.status()}


class TtsIn(BaseModel):
    texto: str = Field(min_length=1, max_length=1500)
    velocidad: float = Field(default=0.9, ge=0.5, le=1.5)


@router.get("/tts/estado")
def tts_status(_: User = Depends(get_current_user)) -> dict:
    from app.modules.neurovoice import piper_tts
    return piper_tts.status()


@router.post("/tts")
def tts(body: TtsIn, _: User = Depends(get_current_user)):
    """Voz femenina local (Piper). Si no está disponible responde 503 y el navegador usa su propia voz."""
    from fastapi.responses import Response

    from app.modules.neurovoice import piper_tts
    try:
        wav = piper_tts.synthesize(body.texto, body.velocidad)
    except (RuntimeError, OSError) as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(content=wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.get("/agent/executions")
def agent_executions(limit: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    """Trazabilidad: cada usuario ve sus ejecuciones; el administrador, todas."""
    from app.core.security import ROLE_LEVELS
    from app.models.agent import AgentExecution

    stmt = select(AgentExecution).order_by(AgentExecution.created_at.desc()).limit(max(1, min(limit, 200)))
    if ROLE_LEVELS.get(user.role_key, 0) < ROLE_LEVELS["admin"]:
        stmt = stmt.where(AgentExecution.user_id == user.id)
    return [{"id": e.id, "fecha": e.created_at, "usuario": e.user_id, "solicitud": e.request, "estado": e.state,
             "proveedor": e.provider, "duracion_ms": e.duration_ms, "pasos": e.plan} for e in db.scalars(stmt)]


@router.get("/agent/memory")
def agent_memory(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    """Memoria de proyecto del usuario (consultable y borrable por él mismo)."""
    from app.models.agent_memory import AgentMemory

    rows = db.scalars(select(AgentMemory).where(AgentMemory.user_id == user.id).order_by(AgentMemory.created_at.desc()))
    return [{"id": m.id, "texto": m.text, "origen": m.origin, "fecha": m.created_at} for m in rows]


@router.post("/agent/memory/{memory_id}/delete")
def agent_memory_delete(memory_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    from app.models.agent_memory import AgentMemory

    m = db.get(AgentMemory, memory_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(404, "Nota de memoria no encontrada.")
    db.delete(m)
    db.commit()
    return {"ok": True}
