"""Job Manager: registro persistente de cada trabajo del backend (entrenamientos, campañas…)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin

JOB_STATES = ("queued", "initializing", "running", "paused", "completed", "failed", "cancelled",
              "interrupted", "resumable")
ACTIVE_STATES = ("queued", "initializing", "running", "paused", "resumable")


class Job(IdMixin, TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_priority", "status", "priority"), Index("ix_jobs_dedup_key", "dedup_key"))
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=5)        # mayor = antes
    dedup_key: Mapped[str | None] = mapped_column(String(128))                       # evita duplicar trabajos activos
    requested: Mapped[str | None] = mapped_column(String(16))                        # pausa/cancelación pedida en curso
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    input: Mapped[dict] = mapped_column(JSON, default=dict)
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    log: Mapped[list] = mapped_column(JSON, default=list)
    resources: Mapped[dict] = mapped_column(JSON, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", name="fk_jobs_created_by_users",
                                                              ondelete="SET NULL"))
