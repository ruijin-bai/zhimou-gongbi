"""现场问题表 — issues（问题闭环：责任/期限/状态）

Revision ID: 004_issue
Revises: 003_unit_price
Create Date: 2026-08-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "004_issue"
down_revision: Union[str, None] = "003_unit_price"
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
        "issues",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), nullable=False),
        sa.Column("workpoint_id", _uuid_type(), nullable=True),
        sa.Column("daily_log_id", _uuid_type(), nullable=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(50)),
        sa.Column("responsibility", sa.String(100)),
        sa.Column("deadline", sa.Date()),
        sa.Column("status", sa.Enum("open", "rectifying", "resolved", "closed", name="issuestatus"), nullable=False),
        sa.Column("created_by", _uuid_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime()),
    )
    op.create_index("ix_issues_project_id", "issues", ["project_id"])
    op.create_index("ix_issues_status", "issues", ["status"])
    op.create_index("ix_issues_workpoint_id", "issues", ["workpoint_id"])
    op.create_foreign_key("fk_issues_project_id", "issues", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_issues_workpoint_id", "issues", "workpoints", ["workpoint_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_issues_daily_log_id", "issues", "daily_logs", ["daily_log_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_issues_created_by", "issues", "users", ["created_by"], ["id"])


def downgrade() -> None:
    op.drop_table("issues")
