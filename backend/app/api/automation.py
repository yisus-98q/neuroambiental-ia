"""NEURO AUTOMATION (n8n): estado, registro de workflows, ejecución autorizada y eventos firmados."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.security import require_role
from app.database.session import get_db
from app.integrations.n8n import engine
from app.models import User
from app.models.automation import AutomationEvent

router = APIRouter(prefix="/api/automation", tags=["NEURO AUTOMATION (n8n)"])


@router.get("/status")
def status(_: User = Depends(require_role("analista"))) -> dict:
    return engine.status()


@router.get("/workflows")
def workflows(user: User = Depends(require_role("analista"))) -> list[dict]:
    return [w.public(user) for w in engine.registry()]


class ExecIn(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=80)
    parametros: dict = Field(default_factory=dict)


@router.post("/execute")
def execute(body: ExecIn, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    w = engine.find(body.workflow_id)
    if w is None or w.id != body.workflow_id:
        raise HTTPException(404, "Workflow no registrado: NEURO solo ejecuta workflows del registro.")
    try:
        r = engine.execute(w, body.parametros, user)
    except engine.AutomationError as exc:
        audit(db, "n8n_ejecutar", user_id=user.id, target_type="workflow", target_id=w.id, success=False,
              details={"motivo": str(exc)[:200]})
        raise HTTPException(409, str(exc)) from exc
    audit(db, "n8n_ejecutar", user_id=user.id, target_type="workflow", target_id=w.id, details={"http": r["http"]})
    return r


@router.post("/events", status_code=202)
async def receive_event(request: Request, x_neuro_signature: str | None = Header(default=None),
                        db: Session = Depends(get_db)) -> dict:
    """Webhook entrante de n8n. Exige firma HMAC-SHA256 (N8N_WEBHOOK_SECRET) y es idempotente por event_id."""
    body = await request.body()
    if len(body) > 256_000:
        raise HTTPException(413, "Evento demasiado grande.")
    if not engine.verify_signature(body, x_neuro_signature):
        raise HTTPException(401, "Firma de evento ausente o no válida.")
    try:
        import json
        data = json.loads(body)
        event_id = str(data["event_id"])[:80]
        event_type = str(data.get("type", "evento"))[:64]
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, "El evento debe ser JSON con «event_id».") from exc
    ev = AutomationEvent(event_id=event_id, workflow_id=str(data.get("workflow", ""))[:80], event_type=event_type,
                         payload=data.get("payload") if isinstance(data.get("payload"), dict) else {})
    db.add(ev)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"estado": "duplicado", "event_id": event_id}
    audit(db, "n8n_evento", target_type="automation_event", target_id=ev.id, details={"tipo": event_type})
    return {"estado": "recibido", "event_id": event_id}


@router.get("/events")
def events(limit: int = 50, _: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(AutomationEvent).order_by(AutomationEvent.created_at.desc()).limit(max(1, min(limit, 200))))
    return [{"id": e.id, "event_id": e.event_id, "workflow": e.workflow_id, "tipo": e.event_type,
             "recibido": e.created_at, "payload": e.payload} for e in rows]
