"""NEURO AGENT CORE: tabla agent_executions (trazabilidad)

Revision ID: f6c1d2e3a4b5
Revises: e2a7c5d81b34
Create Date: 2026-11-30 23:00:00

Solo AÑADE una tabla nueva (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f6c1d2e3a4b5"
down_revision: Union[str, Sequence[str], None] = "e2a7c5d81b34"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_executions",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=True),
        sa.Column("request", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("plan", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_agent_executions_user_id_users", ondelete="SET NULL"),
    )
    op.create_index("ix_agent_executions_user_id", "agent_executions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_executions_user_id", table_name="agent_executions")
    op.drop_table("agent_executions")
