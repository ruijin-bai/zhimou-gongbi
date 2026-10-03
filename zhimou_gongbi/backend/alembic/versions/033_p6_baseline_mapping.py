"""T09 P6 基线、日历、浮时与任务级映射字段

对应 `docs/competition-upgrade/domain-contracts.md` 第 1/3.3 节与 01 第 7 节。

要点：
- `p6_tasks` 补基线/目标/实际日期（分开表达，计划不被实际改写）；
- 补日历、浮时、关键标记、剩余工期（缺字段时保持 NULL = 未知，不默认 False）；
- 补任务级映射（work_task_id / allocation_rule / allocation_ratio / mapping_status）；
- `p6_imports` 补数据日期、基线名与"本次导入是否含日历/关系/浮时"的能力标记
  （缺失时不得宣称关键路径分析完成）。

SQLite 分支为安全 no-op（演示库由 create_all 管理）。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "033_p6_baseline_mapping"
down_revision = "032_fact_ledger"
branch_labels = None
depends_on = None

_TASK_DATE_COLUMNS = (
    ("baseline_start", "基线开始 base_start_date"),
    ("baseline_end", "基线完成 base_end_date"),
    ("target_start", "当前目标开始 target_start_date"),
    ("target_end", "当前目标完成 target_end_date"),
    ("actual_start", "P6 记录实际开始 act_start_date"),
    ("actual_end", "P6 记录实际完成 act_end_date"),
)


def _uuid_type():
    if op.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import UUID
        return UUID(as_uuid=True)
    return sa.String(36)


def _has_table(bind, name):
    return name in set(inspect(bind).get_table_names())


def _columns(bind, table):
    if not _has_table(bind, table):
        return set()
    return {c["name"] for c in inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return

    task_columns = _columns(bind, "p6_tasks")
    for name, comment in _TASK_DATE_COLUMNS:
        if name not in task_columns:
            op.add_column("p6_tasks", sa.Column(name, sa.Date(), nullable=True, comment=comment))
    if "calendar_id" not in task_columns:
        op.add_column("p6_tasks", sa.Column("calendar_id", sa.String(64), nullable=True, comment="作业日历 ID"))
    if "calendar_name" not in task_columns:
        op.add_column("p6_tasks", sa.Column("calendar_name", sa.String(255), nullable=True, comment="作业日历名"))
    if "total_float_hours" not in task_columns:
        op.add_column("p6_tasks", sa.Column("total_float_hours", sa.Numeric(12, 2), nullable=True, comment="总浮时"))
    if "free_float_hours" not in task_columns:
        op.add_column("p6_tasks", sa.Column("free_float_hours", sa.Numeric(12, 2), nullable=True, comment="自由浮时"))
    if "is_critical" not in task_columns:
        op.add_column("p6_tasks", sa.Column("is_critical", sa.Boolean(), nullable=True, comment="P6 关键作业标记；NULL=未知"))
    if "remaining_duration_hours" not in task_columns:
        op.add_column("p6_tasks", sa.Column("remaining_duration_hours", sa.Numeric(12, 2), nullable=True, comment="剩余工期"))
    if "work_task_id" not in task_columns:
        op.add_column("p6_tasks", sa.Column("work_task_id", _uuid_type(), sa.ForeignKey("work_tasks.id", ondelete="SET NULL"), nullable=True, comment="对齐到的计量任务"))
        op.create_index("ix_p6_tasks_work_task_id", "p6_tasks", ["work_task_id"])
    if "allocation_rule" not in task_columns:
        op.add_column("p6_tasks", sa.Column("allocation_rule", sa.String(20), nullable=True, comment="实绩分配规则 sole/shared_ratio/none"))
    if "allocation_ratio" not in task_columns:
        op.add_column("p6_tasks", sa.Column("allocation_ratio", sa.Numeric(9, 6), nullable=True, comment="共享作业分配比例 0-1"))
    if "mapping_status" not in task_columns:
        op.add_column("p6_tasks", sa.Column("mapping_status", sa.String(20), nullable=False, server_default="pending", comment="映射审核状态"))
    if "mapping_confirmed_by" not in task_columns:
        op.add_column("p6_tasks", sa.Column("mapping_confirmed_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="映射确认人"))
    if "mapping_confirmed_at" not in task_columns:
        op.add_column("p6_tasks", sa.Column("mapping_confirmed_at", sa.DateTime(), nullable=True, comment="映射确认时间"))

    import_columns = _columns(bind, "p6_imports")
    if "data_date" not in import_columns:
        op.add_column("p6_imports", sa.Column("data_date", sa.Date(), nullable=True, comment="P6 数据日期"))
    if "baseline_name" not in import_columns:
        op.add_column("p6_imports", sa.Column("baseline_name", sa.String(255), nullable=True, comment="选定基线名称"))
    if "has_calendar_data" not in import_columns:
        op.add_column("p6_imports", sa.Column("has_calendar_data", sa.Boolean(), nullable=False, server_default=sa.false(), comment="本次导入是否含日历表"))
    if "has_relation_data" not in import_columns:
        op.add_column("p6_imports", sa.Column("has_relation_data", sa.Boolean(), nullable=False, server_default=sa.false(), comment="本次导入是否含作业关系表"))
    if "has_float_data" not in import_columns:
        op.add_column("p6_imports", sa.Column("has_float_data", sa.Boolean(), nullable=False, server_default=sa.false(), comment="本次导入是否含浮时/关键标记"))


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    task_columns = _columns(bind, "p6_tasks")
    for name in (
        "mapping_confirmed_at", "mapping_confirmed_by", "mapping_status",
        "allocation_ratio", "allocation_rule", "work_task_id",
        "remaining_duration_hours", "is_critical", "free_float_hours",
        "total_float_hours", "calendar_name", "calendar_id",
    ):
        if name in task_columns:
            op.drop_column("p6_tasks", name)
    for name, _comment in _TASK_DATE_COLUMNS:
        if name in task_columns:
            op.drop_column("p6_tasks", name)
    import_columns = _columns(bind, "p6_imports")
    for name in ("has_float_data", "has_relation_data", "has_calendar_data", "baseline_name", "data_date"):
        if name in import_columns:
            op.drop_column("p6_imports", name)
