"""NEURO AGENT CORE: trazabilidad de cada ejecución del agente (solicitud, plan, herramientas, resultados, estado)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin


class AgentExecution(IdMixin, TimestampMixin, Base):
    __tablename__ = "agent_executions"
    __table_args__ = (Index("ix_agent_executions_user_id", "user_id"),)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_agent_executions_user_id_users", ondelete="SET NULL"))
    request: Mapped[str] = mapped_column(Text, nullable=False)          # texto de la orden (sin secretos)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    # IDLE … COMPLETED / FAILED / CANCELLED / WAITING_CONFIRMATION
    state: Mapped[str] = mapped_column(String(24), nullable=False)
    plan: Mapped[list] = mapped_column(JSON, default=list)               # pasos con herramienta, estado y resultado
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[float | None] = mapped_column(Float)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
