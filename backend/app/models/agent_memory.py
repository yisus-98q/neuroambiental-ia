"""NEURO MEMORY: memoria de proyecto del agente, por usuario (hechos y preferencias autorizadas, nunca secretos)."""
from __future__ import annotations

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin


class AgentMemory(IdMixin, TimestampMixin, Base):
    __tablename__ = "agent_memory"
    __table_args__ = (Index("ix_agent_memory_user_id", "user_id"),)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_agent_memory_user_id_users", ondelete="CASCADE"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    origin: Mapped[str] = mapped_column(String(16), nullable=False, default="voz")   # voz, texto, interfaz
