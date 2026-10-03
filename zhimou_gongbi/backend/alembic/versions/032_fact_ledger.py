"""T08 实绩账本：work_tasks / actual_entries / project_source_mappings + 来源字段

对应 docs/competition-upgrade/domain-contracts.md 第 1/2/3.1 节。

要点：
- 新建三张账本表（任务、实绩行、外部来源映射）；
- 为 site_images / daily_logs 补 source_kind（R13 固定枚举，默认 legacy_unknown）；
- 为 daily_logs 补 revision_number（内容修订号，历史版本仍在 daily_log_versions）；
- 已有批准量不回填、不推断：账本表为空起步，来源状态保持 legacy_unknown，
  等对账后再切换读取路径（01 第 10 节 扩展—迁移—切换）。

SQLite 分支为安全 no-op（演示库由 create_all 管理）。
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "032_fact_ledger"
down_revision = "031_image_content_sha256"
branch_labels = None
depends_on = None

# 注意：这里必须是**裸值**，不能带引号。
# server_default 会被 SQLAlchemy 自行加引号；写成 "'legacy_unknown'" 会渲染成
# DEFAULT '''legacy_unknown'''，对 native_enum=False 的 VARCHAR(14) 直接溢出（PG 实测）。
_SOURCE_KIND = "legacy_unknown"
# 直接写字面量而不是包一层辅助函数：迁移链的枚举守卫是**文本级**扫描
# （test_migration_fk_type_consistency），只认 `sa.Enum("a","b", name="x")` 形态。
# 参数化会让这些枚举在守卫里"未定义"，因此这里刻意重复四个值集合。
_SOURCE_KIND_ENUM = sa.Enum("real_capture", "demo", "synthetic", "legacy_unknown", name="sourcekind", native_enum=False)
_TASK_STATUS_ENUM = sa.Enum("open", "closed", name="worktaskstatus", native_enum=False)
_ENTRY_KIND_ENUM = sa.Enum("original", "reversal", "replacement", name="actualentrykind", native_enum=False)

# 说明：以上三个枚举在 PG 上以 VARCHAR + CHECK 落地（native_enum=False），
# 不建原生 ENUM —— 原生 ENUM 加值必须 ALTER TYPE 且不能在事务里，历史上已因此
# 拒绝过合法值（阶段 2B 事故）。ORM 侧仍用 SAEnum 保证 Python 层取值受控。


def _uuid_type():
    """方言感知 UUID 类型：PG 用 native uuid，其它用 String(36)。

    与 001/027 的约定一致；禁止写死 sa.String(36) 建逻辑 UUID 列
    （PG 上会与 native uuid 主键冲突，test_migration_fk_type_consistency 守这条）。
    """
    if op.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import UUID
        return UUID(as_uuid=True)
    return sa.String(36)


def _has_table(bind, name):
    return name in set(inspect(bind).get_table_names())


def _has_column(bind, table, column):
    if not _has_table(bind, table):
        return False
    return column in {c["name"] for c in inspect(bind).get_columns(table)}


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return

    # ---- 来源字段与修订号（加列带默认，不动历史行内容）----
    if not _has_column(bind, "site_images", "source_kind"):
        op.add_column(
            "site_images",
            sa.Column("source_kind", _SOURCE_KIND_ENUM, nullable=False, server_default=_SOURCE_KIND),
        )
    if not _has_column(bind, "daily_logs", "source_kind"):
        op.add_column(
            "daily_logs",
            sa.Column("source_kind", _SOURCE_KIND_ENUM, nullable=False, server_default=_SOURCE_KIND),
        )
    if not _has_column(bind, "daily_logs", "revision_number"):
        op.add_column(
            "daily_logs",
            sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        )

    # ---- work_tasks ----
    if not _has_table(bind, "work_tasks"):
        op.create_table(
            "work_tasks",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workpoint_id", _uuid_type(), sa.ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False),
            sa.Column("process_code", sa.String(64), nullable=False),
            sa.Column("process_name", sa.String(200), nullable=True),
            sa.Column("metric_code", sa.String(64), nullable=False, server_default="quantity"),
            sa.Column("unit", sa.String(20), nullable=False),
            sa.Column("target_quantity", sa.Numeric(18, 3), nullable=True),
            sa.Column("owner_id", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", _TASK_STATUS_ENUM, nullable=False, server_default="open"),
            sa.Column("source_kind", _SOURCE_KIND_ENUM, nullable=False, server_default=_SOURCE_KIND),
            sa.Column("created_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "project_id", "workpoint_id", "process_code", "metric_code",
                name="uq_work_task_scope",
            ),
        )
        op.create_index("ix_work_tasks_project_id", "work_tasks", ["project_id"])
        op.create_index("ix_work_tasks_workpoint_id", "work_tasks", ["workpoint_id"])
        op.create_index("ix_work_tasks_project_workpoint", "work_tasks", ["project_id", "workpoint_id"])

    # ---- actual_entries ----
    if not _has_table(bind, "actual_entries"):
        op.create_table(
            "actual_entries",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("work_task_id", _uuid_type(), sa.ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("metric_code", sa.String(64), nullable=False, server_default="quantity"),
            sa.Column("quantity", sa.Numeric(18, 3), nullable=False),
            sa.Column("unit", sa.String(20), nullable=False),
            sa.Column("occurrence_date", sa.Date(), nullable=False),
            sa.Column("kind", _ENTRY_KIND_ENUM, nullable=False, server_default="original"),
            sa.Column("corrects_entry_id", _uuid_type(), sa.ForeignKey("actual_entries.id", ondelete="RESTRICT"), nullable=True),
            sa.Column("correction_reason", sa.Text(), nullable=True),
            sa.Column("source_kind", _SOURCE_KIND_ENUM, nullable=False, server_default=_SOURCE_KIND),
            sa.Column("source_log_id", _uuid_type(), sa.ForeignKey("daily_logs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("source_revision", sa.Integer(), nullable=True),
            sa.Column("evidence_image_ids", sa.Text(), nullable=True),
            sa.Column("unit_price", sa.Numeric(18, 2), nullable=True),
            sa.Column("currency", sa.String(8), nullable=True),
            sa.Column("release_key", sa.String(80), nullable=False),
            sa.Column("released_at", sa.DateTime(), nullable=False),
            sa.Column("released_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("release_key", name="uq_actual_entry_release_key"),
        )
        op.create_index("ix_actual_entries_project_id", "actual_entries", ["project_id"])
        op.create_index("ix_actual_entries_work_task_id", "actual_entries", ["work_task_id"])
        op.create_index("ix_actual_entries_occurrence_date", "actual_entries", ["occurrence_date"])
        op.create_index("ix_actual_entries_source_log_id", "actual_entries", ["source_log_id"])
        op.create_index(
            "ix_actual_entries_scope_date", "actual_entries",
            ["project_id", "work_task_id", "occurrence_date"],
        )

    # ---- project_source_mappings ----
    if not _has_table(bind, "project_source_mappings"):
        op.create_table(
            "project_source_mappings",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("source_system", sa.String(32), nullable=False),
            sa.Column("external_id", sa.String(128), nullable=False),
            sa.Column("source_version", sa.String(64), nullable=False, server_default="1"),
            sa.Column("target_type", sa.String(32), nullable=False),
            sa.Column("target_id", _uuid_type(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("synced_at", sa.DateTime(), nullable=True),
            sa.Column("created_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "project_id", "source_system", "external_id", "source_version",
                name="uq_project_source_mapping_version",
            ),
        )
        op.create_index("ix_project_source_mappings_project_id", "project_source_mappings", ["project_id"])
        op.create_index(
            "ix_source_mappings_lookup", "project_source_mappings",
            ["project_id", "source_system", "external_id"],
        )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        return
    for table in ("project_source_mappings", "actual_entries", "work_tasks"):
        if _has_table(bind, table):
            op.drop_table(table)
    if _has_column(bind, "daily_logs", "revision_number"):
        op.drop_column("daily_logs", "revision_number")
    if _has_column(bind, "daily_logs", "source_kind"):
        op.drop_column("daily_logs", "source_kind")
    if _has_column(bind, "site_images", "source_kind"):
        op.drop_column("site_images", "source_kind")
