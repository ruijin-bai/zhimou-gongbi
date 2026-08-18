"""Lightweight plan-actual-output-evidence cockpit.

Revision ID: 010_production_cockpit
Revises: 009_recognition_jobs
Create Date: 2026-08-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "010_production_cockpit"
down_revision: Union[str, None] = "009_recognition_jobs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid_type():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    if "weekly_plan_tasks" in sa.inspect(bind).get_table_names():
        return
    uuid_type = _uuid_type()
    op.create_table(
        "weekly_plan_tasks",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("project_id", uuid_type, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workpoint_id", uuid_type, sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("target_quantity", sa.Numeric(18, 3), nullable=False),
        sa.Column("quantity_unit", sa.String(20), nullable=False),
        sa.Column("unit_price", sa.Numeric(18, 2), nullable=True),
        sa.Column("target_output_value", sa.Numeric(18, 2), nullable=True),
        sa.Column("owner_name", sa.String(100), nullable=True),
        sa.Column("created_by", uuid_type, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("project_id", "workpoint_id", "week_start", name="uq_weekly_plan_task"),
    )
    for column in ("project_id", "workpoint_id", "week_start"):
        op.create_index(f"ix_weekly_plan_tasks_{column}", "weekly_plan_tasks", [column])


def downgrade() -> None:
    bind = op.get_bind()
    if "weekly_plan_tasks" in sa.inspect(bind).get_table_names():
        op.drop_table("weekly_plan_tasks")
