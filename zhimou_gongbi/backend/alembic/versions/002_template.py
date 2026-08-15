"""日报模板表 — daily_log_templates

Revision ID: 002_template
Revises: 001_full
Create Date: 2026-08-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "002_template"
down_revision: Union[str, None] = "001_full"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid_type():
    bind = op.get_bind()
    dialect = getattr(bind, "dialect", None)
    dialect_name = getattr(dialect, "name", "postgresql")
    if dialect_name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    op.create_table(
        "daily_log_templates",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("project_id", _uuid_type(), nullable=True),
        sa.Column("sections", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_daily_log_templates_project_id", "daily_log_templates", ["project_id"])
    op.create_foreign_key(
        "fk_templates_project_id", "daily_log_templates", "projects",
        ["project_id"], ["id"], ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_table("daily_log_templates")
