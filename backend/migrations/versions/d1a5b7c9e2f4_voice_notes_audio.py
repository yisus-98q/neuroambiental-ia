"""Voice Notes: columnas de audio local (audio_path, audio_sha256, audio_bytes)

Revision ID: d1a5b7c9e2f4
Revises: c9f4a6b8d1e3
Create Date: 2026-12-01 02:30:00

Solo AÑADE columnas opcionales (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1a5b7c9e2f4"
down_revision: Union[str, Sequence[str], None] = "c9f4a6b8d1e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("voice_notes") as b:
        b.add_column(sa.Column("audio_path", sa.String(length=256), nullable=True))
        b.add_column(sa.Column("audio_sha256", sa.String(length=64), nullable=True))
        b.add_column(sa.Column("audio_bytes", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("voice_notes") as b:
        b.drop_column("audio_bytes")
        b.drop_column("audio_sha256")
        b.drop_column("audio_path")
