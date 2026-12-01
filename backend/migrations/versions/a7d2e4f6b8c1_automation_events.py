"""n8n: tabla automation_events (eventos idempotentes)

Revision ID: a7d2e4f6b8c1
Revises: f6c1d2e3a4b5
Create Date: 2026-11-30 23:30:00

Solo AÑADE una tabla nueva (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7d2e4f6b8c1"
down_revision: Union[str, Sequence[str], None] = "f6c1d2e3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "automation_events",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_id", sa.String(length=80), nullable=False),
        sa.Column("workflow_id", sa.String(length=80), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.UniqueConstraint("event_id", name="uq_automation_events_event_id"),
    )


def downgrade() -> None:
    op.drop_table("automation_events")
