"""AI recognition job governance

Revision ID: 009_recognition_jobs
Revises: 008_information_assets
Create Date: 2026-08-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


def _uuid_type():
    """与基线迁移保持一致：PostgreSQL 原生 UUID，其它方言使用字符串。"""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


revision: str = "009_recognition_jobs"
down_revision: Union[str, None] = "008_information_assets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if "recognition_jobs" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "recognition_jobs",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("image_id", _uuid_type(), sa.ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False),
        sa.Column("recognition_result_id", _uuid_type(), sa.ForeignKey("recognition_results.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
        sa.Column("image_sha256", sa.String(64), nullable=True),
        sa.Column("provider", sa.String(100), nullable=True),
        sa.Column("model_name", sa.String(150), nullable=True),
        sa.Column("prompt_version", sa.String(100), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("failure_code", sa.String(80), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("human_feedback", sa.JSON(), nullable=True),
        sa.Column("feedback_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("feedback_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    for column in ("project_id", "image_id", "recognition_result_id", "created_by", "status"):
        op.create_index(f"ix_recognition_jobs_{column}", "recognition_jobs", [column])


def downgrade() -> None:
    bind = op.get_bind()
    if "recognition_jobs" in sa.inspect(bind).get_table_names():
        op.drop_table("recognition_jobs")
