"""Voice Notes: notas de investigación (texto y, con consentimiento, transcripción) asociadas a otros registros."""
from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base
from app.models.common import IdMixin, TimestampMixin

LINK_TYPES = ("data_record", "event", "alert", "run", "experiment", "scenario", "report")


class VoiceNote(IdMixin, TimestampMixin, Base):
    __tablename__ = "voice_notes"
    __table_args__ = (
        CheckConstraint("transcript IS NULL OR transcript_consent", name="ck_voice_notes_transcript_consent"),
        Index("ix_voice_notes_user_id", "user_id"),
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_voice_notes_user_id_users", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="es")
    transcript: Mapped[str | None] = mapped_column(Text)            # solo con consentimiento explícito
    transcript_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    linked_type: Mapped[str | None] = mapped_column(String(16))
    linked_id: Mapped[str | None] = mapped_column(String(32))
    audio_path: Mapped[str | None] = mapped_column(String(256))        # relativo a uploads_dir; local, nunca se sincroniza
    audio_sha256: Mapped[str | None] = mapped_column(String(64))
    audio_bytes: Mapped[int | None] = mapped_column()
