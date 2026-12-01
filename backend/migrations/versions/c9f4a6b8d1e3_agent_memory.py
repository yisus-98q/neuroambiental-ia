"""NEURO MEMORY: tabla agent_memory

Revision ID: c9f4a6b8d1e3
Revises: b8e3f5a7c9d2
Create Date: 2026-12-01 02:00:00

Solo AÑADE una tabla nueva (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c9f4a6b8d1e3"
down_revision: Union[str, Sequence[str], None] = "b8e3f5a7c9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "agent_memory",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_agent_memory_user_id_users", ondelete="CASCADE"),
    )
    op.create_index("ix_agent_memory_user_id", "agent_memory", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_agent_memory_user_id", table_name="agent_memory")
    op.drop_table("agent_memory")
