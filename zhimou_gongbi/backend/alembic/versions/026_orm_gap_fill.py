"""ORM gap fill — 补齐迁移链与 ORM metadata 的差距（阶段 1B，标准答案=ORM）

背景（2026-09-19 schema 收口研究结论）：
- 001→025 迁移链不改动（历史真相源），但链 head 与 ORM metadata 存在差距：
  缺 3 张纯 create_all 表（p6_imports / p6_tasks / project_dictionaries）、
  6 个外键、2 个唯一约束、1 个索引。
- 本迁移**只补差距**，使「全新 PG 空库 001→026」的最终 schema 与 ORM 一致。
- 全部操作带存在性守卫（与 013–025 的守卫风格一致），重复执行安全。
- SQLite 开发库不走 alembic（001 为 PG 方言），由 create_all 管理，见 18 号文档。
"""
from sqlalchemy import inspect

from alembic import op
import sqlalchemy as sa

revision = "026_orm_gap_fill"
down_revision = "025_confidence_nullable"
branch_labels = None
depends_on = None


def _insp():
    return inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _insp().get_table_names()


def _has_column(table: str, column: str) -> bool:
    return any(c["name"] == column for c in _insp().get_columns(table))


def _has_index(table: str, name: str) -> bool:
    return any(i["name"] == name for i in _insp().get_indexes(table))


def _has_unique(table: str, name: str) -> bool:
    return any(u["name"] == name for u in _insp().get_unique_constraints(table))


def _has_fk(table: str, name: str) -> bool:
    return any(f.get("name") == name for f in _insp().get_foreign_keys(table))


def _uuid_type():
    """根据当前方言返回逻辑 UUID 列类型（PG 原生 UUID / 其它方言 VARCHAR(36)）。

    阶段 2B 修复：001 建表用方言感知 UUID，本文件历史上写死 sa.String(36)，
    在 PG 上与被引用 PK（uuid）类型不匹配导致 CREATE TABLE ... FK 直接失败。
    统一改用方言感知类型（SQLite 渲染不变，PG 渲染为 native UUID）。
    """
    from sqlalchemy.dialects import postgresql

    if op.get_bind().dialect.name == "postgresql":
        return postgresql.UUID(as_uuid=True)
    return sa.String(36)


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"

    # ---- 1) p6_imports ----
    if not _has_table("p6_imports"):
        op.create_table(
            "p6_imports",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("file_name", sa.String(255), nullable=False),
            sa.Column("xer_project_name", sa.String(255), nullable=True),
            sa.Column("sha256", sa.String(64), nullable=True),
            sa.Column("task_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("aligned_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("imported_by", _uuid_type(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("imported_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
    if not _has_index("p6_imports", "ix_p6_imports_project_id"):
        op.create_index("ix_p6_imports_project_id", "p6_imports", ["project_id"])
    if not _has_index("p6_imports", "ix_p6_imports_sha256"):
        op.create_index("ix_p6_imports_sha256", "p6_imports", ["sha256"])

    # ---- 2) p6_tasks ----
    if not _has_table("p6_tasks"):
        op.create_table(
            "p6_tasks",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("import_id", _uuid_type(), sa.ForeignKey("p6_imports.id", ondelete="CASCADE"), nullable=False),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("task_id", sa.String(64), nullable=False),
            sa.Column("task_code", sa.String(50), nullable=True),
            sa.Column("task_name", sa.String(255), nullable=True),
            sa.Column("wbs_path", sa.String(512), nullable=True),
            sa.Column("planned_start", sa.Date(), nullable=True),
            sa.Column("planned_end", sa.Date(), nullable=True),
            sa.Column("planned_duration_days", sa.Integer(), nullable=True),
            sa.Column("planned_quantity", sa.Numeric(18, 3), nullable=True),
            sa.Column("quantity_unit", sa.String(20), nullable=True),
            sa.Column("phys_complete_pct", sa.Numeric(5, 2), nullable=True),
            sa.Column("workpoint_id", _uuid_type(), sa.ForeignKey("workpoints.id", ondelete="SET NULL"), nullable=True),
            sa.Column("align_method", sa.String(20), nullable=True),
            sa.Column("align_confidence", sa.String(10), nullable=True),
            sa.Column("excluded", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("import_id", "task_id", name="uq_p6_task"),
        )
    for idx, cols in [
        ("ix_p6_tasks_import_id", ["import_id"]),
        ("ix_p6_tasks_project_id", ["project_id"]),
        ("ix_p6_tasks_workpoint_id", ["workpoint_id"]),
    ]:
        if _has_table("p6_tasks") and not _has_index("p6_tasks", idx):
            op.create_index(idx, "p6_tasks", cols)

    # ---- 3) project_dictionaries ----
    if not _has_table("project_dictionaries"):
        op.create_table(
            "project_dictionaries",
            sa.Column("id", _uuid_type(), primary_key=True),
            sa.Column("project_id", _uuid_type(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("category", sa.String(20), nullable=False),
            sa.Column("values", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("updated_by", _uuid_type(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("project_id", "category", name="uq_project_dictionary_category"),
        )
    if _has_table("project_dictionaries") and not _has_index("project_dictionaries", "ix_project_dictionaries_project_id"):
        op.create_index("ix_project_dictionaries_project_id", "project_dictionaries", ["project_id"])

    # ---- 4) 补 6 个缺失外键（列在链中已加，FK 未加）----
    fk_specs = [
        ("fk_daily_logs_template_id", "daily_logs", ["template_id"],
         "daily_log_templates", ["id"], "SET NULL"),
        ("fk_daily_logs_submitted_by", "daily_logs", ["submitted_by"],
         "users", ["id"], None),
        ("fk_daily_logs_approved_by", "daily_logs", ["approved_by"],
         "users", ["id"], None),
        ("fk_daily_logs_output_value_published_by", "daily_logs", ["output_value_published_by"],
         "users", ["id"], None),
        ("fk_daily_log_versions_created_by", "daily_log_versions", ["created_by"],
         "users", ["id"], None),
        ("fk_recognition_jobs_retry_of_job_id", "recognition_jobs", ["retry_of_job_id"],
         "recognition_jobs", ["id"], "SET NULL"),
    ]
    for name, table, cols, ref_table, ref_cols, ondelete in fk_specs:
        if is_sqlite:
            # SQLite 不支持 ALTER ADD FK；由 create_all / tools/reconcile_sqlite.py 负责
            continue
        if _has_table(table) and _has_column(table, cols[0]) and not _has_fk(table, name):
            kw = {"ondelete": ondelete} if ondelete else {}
            op.create_foreign_key(name, table, ref_table, cols, ref_cols, **kw)

    if not is_sqlite and _has_table("recognition_jobs") and not _has_index(
        "recognition_jobs", "ix_recognition_jobs_retry_of_job_id"
    ):
        op.create_index("ix_recognition_jobs_retry_of_job_id", "recognition_jobs", ["retry_of_job_id"])

    # ---- 5) 补 2 个缺失唯一约束 ----
    if is_sqlite:
        # SQLite 上以唯一索引等价实现（与 tools/reconcile_sqlite.py 一致）
        for name, table, cols in [
            ("uq_sqlite_daily_log_field_value", "daily_log_field_values", ["daily_log_id", "field_key"]),
            ("uq_sqlite_weekly_plan_task", "weekly_plan_tasks", ["project_id", "workpoint_id", "week_start"]),
        ]:
            if _has_table(table) and not _has_index(table, name):
                op.create_index(name, table, cols, unique=True)
        return

    if _has_table("daily_log_field_values") and not _has_unique("daily_log_field_values", "uq_daily_log_field_value"):
        op.create_unique_constraint(
            "uq_daily_log_field_value", "daily_log_field_values", ["daily_log_id", "field_key"]
        )
    if _has_table("weekly_plan_tasks") and not _has_unique("weekly_plan_tasks", "uq_weekly_plan_task"):
        op.create_unique_constraint(
            "uq_weekly_plan_task", "weekly_plan_tasks", ["project_id", "workpoint_id", "week_start"]
        )


def downgrade() -> None:
    # 差距补齐迁移的 downgrade 按对称逻辑回退（仅 PG 环境使用）
    insp = inspect(op.get_bind())
    if "weekly_plan_tasks" in insp.get_table_names():
        uqs = [u["name"] for u in insp.get_unique_constraints("weekly_plan_tasks")]
        if "uq_weekly_plan_task" in uqs:
            op.drop_constraint("uq_weekly_plan_task", "weekly_plan_tasks", type_="unique")
    if "daily_log_field_values" in insp.get_table_names():
        uqs = [u["name"] for u in insp.get_unique_constraints("daily_log_field_values")]
        if "uq_daily_log_field_value" in uqs:
            op.drop_constraint("uq_daily_log_field_value", "daily_log_field_values", type_="unique")
    if "recognition_jobs" in insp.get_table_names():
        idxs = [i["name"] for i in insp.get_indexes("recognition_jobs")]
        if "ix_recognition_jobs_retry_of_job_id" in idxs:
            op.drop_index("ix_recognition_jobs_retry_of_job_id", table_name="recognition_jobs")
        fks = [f.get("name") for f in insp.get_foreign_keys("recognition_jobs")]
        if "fk_recognition_jobs_retry_of_job_id" in fks:
            op.drop_constraint("fk_recognition_jobs_retry_of_job_id", "recognition_jobs", type_="foreignkey")
    for name, table in [
        ("fk_daily_log_versions_created_by", "daily_log_versions"),
        ("fk_daily_logs_output_value_published_by", "daily_logs"),
        ("fk_daily_logs_approved_by", "daily_logs"),
        ("fk_daily_logs_submitted_by", "daily_logs"),
        ("fk_daily_logs_template_id", "daily_logs"),
    ]:
        if table in insp.get_table_names():
            fks = [f.get("name") for f in insp.get_foreign_keys(table)]
            if name in fks:
                op.drop_constraint(name, table, type_="foreignkey")
    if "project_dictionaries" in insp.get_table_names():
        if "ix_project_dictionaries_project_id" in [i["name"] for i in insp.get_indexes("project_dictionaries")]:
            op.drop_index("ix_project_dictionaries_project_id", table_name="project_dictionaries")
        if "project_dictionaries" in insp.get_table_names():
            op.drop_table("project_dictionaries")
    if "p6_tasks" in insp.get_table_names():
        for idx in ["ix_p6_tasks_workpoint_id", "ix_p6_tasks_project_id", "ix_p6_tasks_import_id"]:
            if idx in [i["name"] for i in insp.get_indexes("p6_tasks")]:
                op.drop_index(idx, table_name="p6_tasks")
        op.drop_table("p6_tasks")
    if "p6_imports" in insp.get_table_names():
        for idx in ["ix_p6_imports_sha256", "ix_p6_imports_project_id"]:
            if idx in [i["name"] for i in insp.get_indexes("p6_imports")]:
                op.drop_index(idx, table_name="p6_imports")
        op.drop_table("p6_imports")
