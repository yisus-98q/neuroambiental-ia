"""Voice Notes: tabla voice_notes (integración Supabase)

Revision ID: d4b9a1c2e7f0
Revises: c7a1f0d93e52
Create Date: 2026-11-30 17:00:00

Solo AÑADE una tabla nueva (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4b9a1c2e7f0"
down_revision: Union[str, Sequence[str], None] = "c7a1f0d93e52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "voice_notes",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("transcript_consent", sa.Boolean(), nullable=False),
        sa.Column("linked_type", sa.String(length=16), nullable=True),
        sa.Column("linked_id", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_voice_notes_user_id_users", ondelete="CASCADE"),
        sa.CheckConstraint("transcript IS NULL OR transcript_consent", name="ck_voice_notes_transcript_consent"),
    )
    op.create_index("ix_voice_notes_user_id", "voice_notes", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_voice_notes_user_id", table_name="voice_notes")
    op.drop_table("voice_notes")
