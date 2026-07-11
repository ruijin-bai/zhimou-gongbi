"""初始迁移 — 建表

Revision ID: 001
Revises:
Create Date: 2026-01-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # users
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("username", sa.String(50), unique=True, nullable=False, index=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("role", sa.Enum("technician", "project_manager", "manager", "documenter", "admin", name="userrole"), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # workpoints
    op.create_table(
        "workpoints",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("location", sa.String(500)),
        sa.Column("manager", sa.String(100)),
        sa.Column("status", sa.Enum("active", "completed", "suspended", name="workpointstatus"), nullable=False, server_default="active"),
        sa.Column("description", sa.Text),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # construction_parts
    op.create_table(
        "construction_parts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("construction_parts.id", ondelete="CASCADE")),
        sa.Column("level", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # site_images
    op.create_table(
        "site_images",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("part_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("construction_parts.id", ondelete="SET NULL"), index=True),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("thumbnail_path", sa.String(500)),
        sa.Column("original_filename", sa.String(255)),
        sa.Column("file_size", sa.String(50)),
        sa.Column("file_type", sa.String(50)),
        sa.Column("capture_time", sa.DateTime),
        sa.Column("capture_method", sa.Enum("drone", "phone", "camera", "surveillance", name="capturemethod"), nullable=False, server_default="phone"),
        sa.Column("recognition_status", sa.Enum("pending", "recognized", "failed", name="recognitionstatus"), nullable=False, server_default="pending"),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("exif_data", postgresql.JSON),
        sa.Column("remark", sa.Text),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # recognition_results
    op.create_table(
        "recognition_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("image_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False, unique=True, index=True),
        sa.Column("construction_part", sa.Text),
        sa.Column("process", sa.Text),
        sa.Column("personnel", sa.Text),
        sa.Column("machinery", sa.Text),
        sa.Column("materials", sa.Text),
        sa.Column("completion_status", sa.Text),
        sa.Column("issues", sa.Text),
        sa.Column("confidence", sa.Float, nullable=False, server_default="0"),
        sa.Column("source", sa.Enum("ai", "rule_engine", name="recognitionsource"), nullable=False, server_default="rule_engine"),
        sa.Column("ai_provider", sa.String(50)),
        sa.Column("original_elements", postgresql.JSON),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # daily_logs
    op.create_table(
        "daily_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("workpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("weather", sa.String(100)),
        sa.Column("construction_part", sa.Text),
        sa.Column("process", sa.Text),
        sa.Column("personnel", sa.Text),
        sa.Column("machinery", sa.Text),
        sa.Column("materials", sa.Text),
        sa.Column("completion", sa.Text),
        sa.Column("issues", sa.Text),
        sa.Column("next_day_plan", sa.Text),
        sa.Column("status", sa.Enum("draft", "pending_review", "submitted", "returned", name="dailylogstatus"), nullable=False, server_default="draft"),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("submitted_at", sa.DateTime),
    )

    # daily_log_images
    op.create_table(
        "daily_log_images",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("daily_log_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("image_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # weekly_reports
    op.create_table(
        "weekly_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("week_start", sa.Date, nullable=False, index=True),
        sa.Column("week_end", sa.Date, nullable=False),
        sa.Column("workpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("progress", sa.Text),
        sa.Column("personnel_summary", sa.Text),
        sa.Column("machinery_summary", sa.Text),
        sa.Column("materials_summary", sa.Text),
        sa.Column("issues_summary", sa.Text),
        sa.Column("next_week_plan", sa.Text),
        sa.Column("status", sa.Enum("draft", "submitted", name="reportstatus"), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # monthly_reports
    op.create_table(
        "monthly_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("month", sa.String(7), nullable=False, index=True),
        sa.Column("workpoint_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("progress", sa.Text),
        sa.Column("personnel_summary", sa.Text),
        sa.Column("machinery_summary", sa.Text),
        sa.Column("materials_summary", sa.Text),
        sa.Column("issues_summary", sa.Text),
        sa.Column("next_month_plan", sa.Text),
        sa.Column("status", sa.Enum("draft", "submitted", name="reportstatus"), nullable=False, server_default="draft"),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )

    # operation_logs
    op.create_table(
        "operation_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), index=True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("operator_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("remark", sa.Text),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("operation_logs")
    op.drop_table("monthly_reports")
    op.drop_table("weekly_reports")
    op.drop_table("daily_log_images")
    op.drop_table("daily_logs")
    op.drop_table("recognition_results")
    op.drop_table("site_images")
    op.drop_table("construction_parts")
    op.drop_table("workpoints")
    op.drop_table("users")
