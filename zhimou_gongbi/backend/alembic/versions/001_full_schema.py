"""基线迁移 — 与当前 ORM 模型完全对齐（全量建表）

Revision ID: 001_full
Revises: (none)
Create Date: 2026-08-15

背景：旧 001/002/003 迁移与 ORM 模型严重漂移（projects 表从未在迁移中创建、
日报/周月报/影像新列缺失、recognitionsource 枚举缺 demo 等），生产 PostgreSQL
首次启动即失败。本文件为重建后的权威基线，与 `app/models/` 逐列对齐；
开发（SQLite）走 `create_all`，生产（PostgreSQL）以本基线为准。
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "001_full"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid_type():
    """根据当前方言返回合适的 UUID 类型（PG 原生 UUID / 其它方言字符串）。"""
    bind = op.get_bind()
    dialect = getattr(bind, "dialect", None)
    dialect_name = getattr(dialect, "name", "postgresql")
    if dialect_name == "postgresql":
        from sqlalchemy.dialects import postgresql
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    # ===== projects =====
    op.create_table(
        "projects",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(50), nullable=False),
        sa.Column("country", sa.String(100)),
        sa.Column("location", sa.String(500)),
        sa.Column("manager", sa.String(100)),
        sa.Column("status", sa.Enum("active", "completed", "paused", name="projectstatus"), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("start_date", sa.Date()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_projects_code", "projects", ["code"], unique=True)

    # ===== users =====
    op.create_table(
        "users",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("username", sa.String(50), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("role", sa.Enum("technician", "project_manager", "manager", "documenter", "admin", name="userrole"), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("project_id", _uuid_type(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)
    op.create_index("ix_users_project_id", "users", ["project_id"])
    op.create_foreign_key("fk_users_project_id", "users", "projects", ["project_id"], ["id"], ondelete="SET NULL")

    # ===== workpoints（多级分部分项树）=====
    op.create_table(
        "workpoints",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("location", sa.String(500)),
        sa.Column("manager", sa.String(100)),
        sa.Column("status", sa.Enum("active", "completed", "suspended", name="workpointstatus"), nullable=False),
        sa.Column("description", sa.Text),
        sa.Column("parent_id", _uuid_type(), nullable=True),
        sa.Column("hierarchy_level", sa.Integer(), nullable=False),
        sa.Column("node_type", sa.Enum("single_item", "unit", "division", "subdivision", "inspection_batch", name="nodetype"), nullable=False),
        sa.Column("code", sa.String(50)),
        sa.Column("start_date", sa.Date()),
        sa.Column("planned_end_date", sa.Date()),
        sa.Column("progress_percent", sa.Integer()),
        sa.Column("quantity_value", sa.Numeric(18, 3)),
        sa.Column("quantity_unit", sa.String(20)),
        sa.Column("output_value", sa.Numeric(18, 2)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_workpoints_project_id", "workpoints", ["project_id"])
    op.create_index("ix_workpoints_parent_id", "workpoints", ["parent_id"])
    op.create_foreign_key("fk_workpoints_project_id", "workpoints", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_workpoints_parent_id", "workpoints", "workpoints", ["parent_id"], ["id"], ondelete="CASCADE")

    # ===== site_images（part_id 为 legacy 恒 NULL 列，无外键/无表）=====
    op.create_table(
        "site_images",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), nullable=False),
        sa.Column("workpoint_id", _uuid_type(), nullable=True),
        sa.Column("part_id", _uuid_type(), nullable=True),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("thumbnail_path", sa.String(500)),
        sa.Column("original_filename", sa.String(255)),
        sa.Column("file_size", sa.String(50)),
        sa.Column("file_type", sa.String(50)),
        sa.Column("capture_time", sa.DateTime()),
        sa.Column("capture_method", sa.Enum("drone", "phone", "camera", "surveillance", name="capturemethod"), nullable=False),
        sa.Column("recognition_status", sa.Enum("pending", "recognized", "failed", name="recognitionstatus"), nullable=False),
        sa.Column("uploaded_by", _uuid_type(), nullable=False),
        sa.Column("exif_data", sa.JSON()),
        sa.Column("remark", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_site_images_project_id", "site_images", ["project_id"])
    op.create_index("ix_site_images_workpoint_id", "site_images", ["workpoint_id"])
    op.create_index("ix_site_images_part_id", "site_images", ["part_id"])
    op.create_foreign_key("fk_site_images_project_id", "site_images", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_site_images_workpoint_id", "site_images", "workpoints", ["workpoint_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_site_images_uploaded_by", "site_images", "users", ["uploaded_by"], ["id"])

    # ===== recognition_results =====
    op.create_table(
        "recognition_results",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("image_id", _uuid_type(), nullable=False),
        sa.Column("construction_part", sa.Text()),
        sa.Column("process", sa.Text()),
        sa.Column("personnel", sa.Text()),
        sa.Column("machinery", sa.Text()),
        sa.Column("materials", sa.Text()),
        sa.Column("completion_status", sa.Text()),
        sa.Column("issues", sa.Text()),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("source", sa.Enum("ai", "rule_engine", "demo", "unknown", name="recognitionsource"), nullable=False),
        sa.Column("ai_provider", sa.String(50)),
        sa.Column("original_elements", sa.JSON()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_recognition_results_image_id", "recognition_results", ["image_id"], unique=True)
    op.create_foreign_key("fk_recognition_results_image_id", "recognition_results", "site_images", ["image_id"], ["id"], ondelete="CASCADE")

    # ===== daily_logs =====
    op.create_table(
        "daily_logs",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("workpoint_id", _uuid_type(), nullable=False),
        sa.Column("weather", sa.String(100)),
        sa.Column("construction_part", sa.Text()),
        sa.Column("process", sa.Text()),
        sa.Column("personnel", sa.Text()),
        sa.Column("machinery", sa.Text()),
        sa.Column("materials", sa.Text()),
        sa.Column("completion", sa.Text()),
        sa.Column("issues", sa.Text()),
        sa.Column("next_day_plan", sa.Text()),
        sa.Column("personnel_count", sa.Integer()),
        sa.Column("machinery_count", sa.Integer()),
        sa.Column("quantity_done", sa.Numeric(18, 3)),
        sa.Column("quantity_unit", sa.String(20)),
        sa.Column("completion_percent", sa.Integer()),
        sa.Column("daily_output_value", sa.Numeric(18, 2)),
        sa.Column("status", sa.Enum("draft", "pending_review", "submitted", "returned", name="dailylogstatus"), nullable=False),
        sa.Column("created_by", _uuid_type(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("submitted_at", sa.DateTime()),
        sa.Column("ai_generated", sa.Boolean(), nullable=False),
        sa.Column("ai_draft_snapshot", sa.Text()),
    )
    op.create_index("ix_daily_logs_project_id", "daily_logs", ["project_id"])
    op.create_index("ix_daily_logs_date", "daily_logs", ["date"])
    op.create_index("ix_daily_logs_workpoint_id", "daily_logs", ["workpoint_id"])
    op.create_foreign_key("fk_daily_logs_project_id", "daily_logs", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_daily_logs_workpoint_id", "daily_logs", "workpoints", ["workpoint_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_daily_logs_created_by", "daily_logs", "users", ["created_by"], ["id"])

    # ===== daily_log_images =====
    op.create_table(
        "daily_log_images",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("daily_log_id", _uuid_type(), nullable=False),
        sa.Column("image_id", _uuid_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_daily_log_images_daily_log_id", "daily_log_images", ["daily_log_id"])
    op.create_index("ix_daily_log_images_image_id", "daily_log_images", ["image_id"])
    op.create_foreign_key("fk_daily_log_images_daily_log_id", "daily_log_images", "daily_logs", ["daily_log_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_daily_log_images_image_id", "daily_log_images", "site_images", ["image_id"], ["id"], ondelete="CASCADE")

    # ===== weekly_reports =====
    op.create_table(
        "weekly_reports",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("week_end", sa.Date(), nullable=False),
        sa.Column("workpoint_id", _uuid_type(), nullable=False),
        sa.Column("progress", sa.Text()),
        sa.Column("personnel_summary", sa.Text()),
        sa.Column("machinery_summary", sa.Text()),
        sa.Column("materials_summary", sa.Text()),
        sa.Column("issues_summary", sa.Text()),
        sa.Column("next_week_plan", sa.Text()),
        sa.Column("total_person_days", sa.Integer()),
        sa.Column("total_machinery_days", sa.Integer()),
        sa.Column("total_quantity", sa.Numeric(18, 3)),
        sa.Column("quantity_unit", sa.String(20)),
        sa.Column("total_output_value", sa.Numeric(18, 2)),
        sa.Column("completion_percent", sa.Integer()),
        sa.Column("status", sa.Enum("draft", "submitted", name="reportstatus"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_weekly_reports_project_id", "weekly_reports", ["project_id"])
    op.create_index("ix_weekly_reports_week_start", "weekly_reports", ["week_start"])
    op.create_index("ix_weekly_reports_workpoint_id", "weekly_reports", ["workpoint_id"])
    op.create_foreign_key("fk_weekly_reports_project_id", "weekly_reports", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_weekly_reports_workpoint_id", "weekly_reports", "workpoints", ["workpoint_id"], ["id"], ondelete="CASCADE")

    # ===== monthly_reports =====
    op.create_table(
        "monthly_reports",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("workpoint_id", _uuid_type(), nullable=False),
        sa.Column("progress", sa.Text()),
        sa.Column("personnel_summary", sa.Text()),
        sa.Column("machinery_summary", sa.Text()),
        sa.Column("materials_summary", sa.Text()),
        sa.Column("issues_summary", sa.Text()),
        sa.Column("next_month_plan", sa.Text()),
        sa.Column("total_person_days", sa.Integer()),
        sa.Column("total_machinery_days", sa.Integer()),
        sa.Column("total_quantity", sa.Numeric(18, 3)),
        sa.Column("quantity_unit", sa.String(20)),
        sa.Column("total_output_value", sa.Numeric(18, 2)),
        sa.Column("completion_percent", sa.Integer()),
        sa.Column("status", sa.Enum("draft", "submitted", name="reportstatus"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_monthly_reports_project_id", "monthly_reports", ["project_id"])
    op.create_index("ix_monthly_reports_month", "monthly_reports", ["month"])
    op.create_index("ix_monthly_reports_workpoint_id", "monthly_reports", ["workpoint_id"])
    op.create_foreign_key("fk_monthly_reports_project_id", "monthly_reports", "projects", ["project_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_monthly_reports_workpoint_id", "monthly_reports", "workpoints", ["workpoint_id"], ["id"], ondelete="CASCADE")

    # ===== operation_logs =====
    op.create_table(
        "operation_logs",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", _uuid_type(), nullable=True),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("operator_id", _uuid_type(), nullable=False),
        sa.Column("remark", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_operation_logs_entity_id", "operation_logs", ["entity_id"])
    op.create_foreign_key("fk_operation_logs_operator_id", "operation_logs", "users", ["operator_id"], ["id"])

    # ===== system_config =====
    op.create_table(
        "system_config",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("value", sa.Text()),
        sa.Column("description", sa.String(255)),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_system_config_key", "system_config", ["key"], unique=True)

    # ===== user_project_links（联合主键）=====
    op.create_table(
        "user_project_links",
        sa.Column("user_id", _uuid_type(), primary_key=True, nullable=False),
        sa.Column("project_id", _uuid_type(), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_foreign_key("fk_upl_user_id", "user_project_links", "users", ["user_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("fk_upl_project_id", "user_project_links", "projects", ["project_id"], ["id"], ondelete="CASCADE")


def downgrade() -> None:
    op.drop_table("user_project_links")
    op.drop_table("system_config")
    op.drop_table("operation_logs")
    op.drop_table("monthly_reports")
    op.drop_table("weekly_reports")
    op.drop_table("daily_log_images")
    op.drop_table("daily_logs")
    op.drop_table("recognition_results")
    op.drop_table("site_images")
    op.drop_table("workpoints")
    op.drop_table("users")
    op.drop_table("projects")
