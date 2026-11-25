"""NEURO_SCENARIO_MANAGER: escenarios de NEURO 3D SIMULATOR con identificador, versión y linaje (misión 2.2)."""
from __future__ import annotations

from sqlalchemy import JSON, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin


class SimScenario(IdMixin, TimestampMixin, Base):
    """Configuración congelada de un escenario. Una modificación crea una VERSIÓN nueva (no se sobrescribe)."""

    __tablename__ = "sim_scenarios"
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    family_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)   # id de la versión 1
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("sim_scenarios.id", ondelete="SET NULL"))
    kind: Mapped[str | None] = mapped_column(String(1))            # A, B, C, D (comparación §6) o vacío
    dem_record_id: Mapped[str | None] = mapped_column(ForeignKey("data_records.id", ondelete="SET NULL"))
    start: Mapped[dict] = mapped_column(JSON, nullable=False)       # {lon, lat, radio_m}
    window_half_m: Mapped[float] = mapped_column(Float, nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)   # cientifico, demostracion
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False)
    numeric: Mapped[dict] = mapped_column(JSON, nullable=False)
    n_trajectories: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    obstacle_record_ids: Mapped[list] = mapped_column(JSON, default=list)
    barriers: Mapped[list] = mapped_column(JSON, default=list)       # hipotéticas: ESCENARIO DE DISEÑO NO VALIDADO
    simulated_objects: Mapped[list] = mapped_column(JSON, default=list)
    params_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    scientific: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="borrador")  # borrador, ejecutado, error
    last_run_id: Mapped[str | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
