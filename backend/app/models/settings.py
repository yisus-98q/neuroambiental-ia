"""Preferencias de usuario controladas por el servidor (p. ej. Modo Analítica e Investigación)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import utcnow


class UserSetting(Base):
    __tablename__ = "user_settings"
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_user_settings_user_id_users", ondelete="CASCADE"), primary_key=True)
    # Solo muestra herramientas avanzadas; NUNCA concede permisos (el rol se verifica aparte).
    research_mode: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(32))
