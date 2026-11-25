"""NEURO 3D SIMULATOR: tabla sim_scenarios (misión 2.2, fase 8)

Revision ID: c7a1f0d93e52
Revises: b3d8e2a41c07
Create Date: 2026-11-25 08:00:00

Solo AÑADE una tabla nueva (no modifica ni borra datos existentes). Autorizada por el usuario el 24 nov. 2026,
con copia previa de la base en data/backups/.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c7a1f0d93e52"
down_revision: Union[str, Sequence[str], None] = "b3d8e2a41c07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sim_scenarios",
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("family_id", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.String(length=32), nullable=True),
        sa.Column("kind", sa.String(length=1), nullable=True),
        sa.Column("dem_record_id", sa.String(length=32), nullable=True),
        sa.Column("start", sa.JSON(), nullable=False),
        sa.Column("window_half_m", sa.Float(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("numeric", sa.JSON(), nullable=False),
        sa.Column("n_trajectories", sa.Integer(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("obstacle_record_ids", sa.JSON(), nullable=True),
        sa.Column("barriers", sa.JSON(), nullable=True),
        sa.Column("simulated_objects", sa.JSON(), nullable=True),
        sa.Column("params_sha256", sa.String(length=64), nullable=False),
        sa.Column("scientific", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("last_run_id", sa.String(length=32), nullable=True),
        sa.Column("created_by", sa.String(length=32), nullable=True),
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["parent_id"], ["sim_scenarios.id"], name="fk_sim_scenarios_parent_id_sim_scenarios",
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dem_record_id"], ["data_records.id"],
                                name="fk_sim_scenarios_dem_record_id_data_records", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["last_run_id"], ["runs.id"], name="fk_sim_scenarios_last_run_id_runs",
                                ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_sim_scenarios_created_by_users",
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("sim_scenarios", schema=None) as batch_op:
        batch_op.create_index("ix_sim_scenarios_family_id", ["family_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("sim_scenarios", schema=None) as batch_op:
        batch_op.drop_index("ix_sim_scenarios_family_id")
    op.drop_table("sim_scenarios")
