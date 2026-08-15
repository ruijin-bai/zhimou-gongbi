"""日报审批签名列 + 历史版本表

- daily_logs 加 submitted_by / approved_by / approved_at（三级审批留痕）
- 新建 daily_log_versions（编辑历史快照）

Revision ID: 005_approval
Revises: 004_issue
Create Date: 2026-08-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "005_approval"
down_revision: Union[str, None] = "004_issue"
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
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("daily_logs")}
    for name in ["submitted_by", "approved_by", "approved_at"]:
        if name not in cols:
            op.add_column("daily_logs", sa.Column(name, _uuid_type() if name != "approved_at" else sa.DateTime(), nullable=True))

    op.create_table(
        "daily_log_versions",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("daily_log_id", _uuid_type(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("data", sa.Text(), nullable=False),
        sa.Column("created_by", _uuid_type(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_daily_log_versions_daily_log_id", "daily_log_versions", ["daily_log_id"])
    op.create_foreign_key("fk_versions_daily_log_id", "daily_log_versions", "daily_logs", ["daily_log_id"], ["id"], ondelete="CASCADE")


def downgrade() -> None:
    op.drop_table("daily_log_versions")
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    cols = {c["name"] for c in inspector.get_columns("daily_logs")}
    for name in ["approved_at", "approved_by", "submitted_by"]:
        if name in cols:
            op.drop_column("daily_logs", name)
