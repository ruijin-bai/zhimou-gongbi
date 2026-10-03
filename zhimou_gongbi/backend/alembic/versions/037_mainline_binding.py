"""P6施工任务融合与日报固定来源。历史绑定为空，不回填审批或来源。"""
import sqlalchemy as sa
from alembic import op

revision = "037_mainline_binding"
down_revision = "036_report_sources"
branch_labels = None
depends_on = None


def _uuid_type():
    from sqlalchemy.dialects.postgresql import UUID
    return UUID(as_uuid=True)


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    # 032来源枚举列为14字节；当前ORM保留24字节兼容容量，追加补齐，原值不改。
    for table in ("daily_logs", "site_images"):
        op.alter_column(table, "source_kind", existing_type=sa.String(14), type_=sa.String(24))
    op.alter_column("work_tasks", "unit", existing_type=sa.String(20), nullable=True)
    op.add_column("work_tasks", sa.Column("unit_price", sa.Numeric(18, 2), nullable=True))
    op.add_column("work_tasks", sa.Column("currency", sa.String(8), nullable=True))
    op.add_column("work_tasks", sa.Column("price_basis", sa.Text(), nullable=True))
    op.add_column("daily_logs", sa.Column("work_task_id", _uuid_type(), sa.ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=True))
    op.create_index("ix_daily_logs_work_task_id", "daily_logs", ["work_task_id"])
    op.add_column("daily_logs", sa.Column("ai_observation_refs", sa.JSON(), nullable=True))
    op.add_column("daily_logs", sa.Column("confirmed_facts", sa.JSON(), nullable=True))
    op.create_table(
        "task_plan_mappings",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("import_id", _uuid_type(), sa.ForeignKey("p6_imports.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("p6_task_id", _uuid_type(), sa.ForeignKey("p6_tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("work_task_id", _uuid_type(), sa.ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("allocation_ratio", sa.Numeric(9, 6), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("confirmed_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.UniqueConstraint("p6_task_id", "work_task_id", "version_number", name="uq_task_plan_mapping_version"),
    )
    op.create_index("ix_task_plan_mapping_scope", "task_plan_mappings", ["project_id", "import_id", "work_task_id"])
    op.create_index("ix_task_plan_mappings_p6_task_id", "task_plan_mappings", ["p6_task_id"])
    op.create_index("ix_task_plan_mappings_work_task_id", "task_plan_mappings", ["work_task_id"])


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        return
    op.drop_table("task_plan_mappings")
    op.drop_column("daily_logs", "confirmed_facts")
    op.drop_column("daily_logs", "ai_observation_refs")
    op.drop_index("ix_daily_logs_work_task_id", table_name="daily_logs")
    op.drop_column("daily_logs", "work_task_id")
    op.drop_column("work_tasks", "price_basis")
    op.drop_column("work_tasks", "currency")
    op.drop_column("work_tasks", "unit_price")
    # 新任务可暂缺单位；回退不能替这些任务制造单位，故保留nullable。
