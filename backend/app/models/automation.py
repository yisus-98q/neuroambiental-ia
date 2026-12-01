"""Eventos recibidos de n8n (idempotentes por event_id)."""
from __future__ import annotations

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin


class AutomationEvent(IdMixin, TimestampMixin, Base):
    __tablename__ = "automation_events"
    __table_args__ = (UniqueConstraint("event_id", name="uq_automation_events_event_id"),)
    event_id: Mapped[str] = mapped_column(String(80), nullable=False)
    workflow_id: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    # informativo: n8n nunca emite alertas oficiales
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
