"""Modo Analítica e Investigación: tabla user_settings

Revision ID: e2a7c5d81b34
Revises: d4b9a1c2e7f0
Create Date: 2026-11-30 21:00:00

Solo AÑADE una tabla nueva (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e2a7c5d81b34"
down_revision: Union[str, Sequence[str], None] = "d4b9a1c2e7f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_settings",
        sa.Column("user_id", sa.String(length=32), primary_key=True),
        sa.Column("research_mode", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_user_settings_user_id_users", ondelete="CASCADE"),
    )


def downgrade() -> None:
    op.drop_table("user_settings")
