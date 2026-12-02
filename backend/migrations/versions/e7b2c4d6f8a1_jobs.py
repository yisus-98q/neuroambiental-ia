"""Job Manager: tabla jobs (trabajos persistentes y recuperables)

Revision ID: e7b2c4d6f8a1
Revises: d1a5b7c9e2f4
Create Date: 2026-12-02 13:45:00

Solo CREA una tabla nueva (no modifica ni borra datos existentes).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e7b2c4d6f8a1"
down_revision: Union[str, Sequence[str], None] = "d1a5b7c9e2f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("dedup_key", sa.String(length=128), nullable=True),
        sa.Column("requested", sa.String(length=16), nullable=True),
        sa.Column("config", sa.JSON(), nullable=True),
        sa.Column("input", sa.JSON(), nullable=True),
        sa.Column("progress", sa.Float(), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("log", sa.JSON(), nullable=True),
        sa.Column("resources", sa.JSON(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.String(length=32),
                  sa.ForeignKey("users.id", name="fk_jobs_created_by_users", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_jobs_status_priority", "jobs", ["status", "priority"])
    op.create_index("ix_jobs_dedup_key", "jobs", ["dedup_key"])


def downgrade() -> None:
    op.drop_index("ix_jobs_dedup_key", table_name="jobs")
    op.drop_index("ix_jobs_status_priority", table_name="jobs")
    op.drop_table("jobs")
