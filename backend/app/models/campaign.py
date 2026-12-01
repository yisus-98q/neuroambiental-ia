"""NEURO AUTOEXPERIMENT ENGINE: campañas de experimentos (cada experimento es un Run del motor de entrenamiento)."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin

CAMPAIGN_STATES = ("borrador", "en_cola", "ejecutando", "pausada", "cancelada", "completada")


class ExperimentCampaign(IdMixin, TimestampMixin, Base):
    __tablename__ = "experiment_campaigns"
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    dataset_record_id: Mapped[str] = mapped_column(
        ForeignKey("data_records.id", name="fk_experiment_campaigns_dataset", ondelete="RESTRICT"), nullable=False)
    task: Mapped[str] = mapped_column(String(16), nullable=False)
    target: Mapped[str] = mapped_column(String(128), nullable=False)
    features: Mapped[list] = mapped_column(JSON, nullable=False)
    space: Mapped[dict] = mapped_column(JSON, nullable=False)        # espacio de búsqueda declarado
    plan: Mapped[list] = mapped_column(JSON, nullable=False)         # configuraciones expandidas (≤ 1000)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="borrador")
    next_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)   # punto de reanudación
    done: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    profile: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", name="fk_experiment_campaigns_created_by_users", ondelete="SET NULL"))
