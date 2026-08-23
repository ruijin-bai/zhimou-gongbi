"""日报模板字段版本与结构化信息资产

Revision ID: 008_information_assets
Revises: 007_crew
Create Date: 2026-08-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "008_information_assets"
down_revision: Union[str, None] = "007_crew"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid_type():
    """Keep foreign-key UUID columns compatible across PostgreSQL and SQLite."""
    bind = op.get_bind()
    if getattr(getattr(bind, "dialect", None), "name", "postgresql") == "postgresql":
        from sqlalchemy.dialects import postgresql

        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    daily_cols = {c["name"] for c in inspector.get_columns("daily_logs")}
    if "template_id" not in daily_cols:
        op.add_column("daily_logs", sa.Column("template_id", _uuid_type(), nullable=True))
        op.create_index("ix_daily_logs_template_id", "daily_logs", ["template_id"])
    if "template_version" not in daily_cols:
        op.add_column("daily_logs", sa.Column("template_version", sa.Integer(), nullable=True))
    if "template_snapshot" not in daily_cols:
        op.add_column("daily_logs", sa.Column("template_snapshot", sa.JSON(), nullable=True))

    template_cols = {c["name"] for c in inspector.get_columns("daily_log_templates")}
    if "version" not in template_cols:
        op.add_column("daily_log_templates", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))

    if "daily_log_field_values" not in inspector.get_table_names():
        op.create_table(
            "daily_log_field_values",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("daily_log_id", _uuid_type(), sa.ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False),
            sa.Column("field_key", sa.String(100), nullable=False),
            sa.Column("label", sa.String(200), nullable=False),
            sa.Column("field_type", sa.String(30), nullable=False, server_default="text"),
            sa.Column("value_text", sa.Text(), nullable=True),
            sa.Column("value_number", sa.Numeric(18, 3), nullable=True),
            sa.Column("value_date", sa.Date(), nullable=True),
            sa.Column("value_boolean", sa.Boolean(), nullable=True),
            sa.Column("value_json", sa.JSON(), nullable=True),
            sa.Column("unit", sa.String(30), nullable=True),
            sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
            sa.Column("is_confirmed", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("daily_log_id", "field_key", name="uq_daily_log_field_value"),
        )
        op.create_index("ix_daily_log_field_values_daily_log_id", "daily_log_field_values", ["daily_log_id"])
        op.create_index("ix_daily_log_field_values_field_key", "daily_log_field_values", ["field_key"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "daily_log_field_values" in inspector.get_table_names():
        op.drop_table("daily_log_field_values")
    # 保留历史日报的模板快照，降级不删除业务数据列。
