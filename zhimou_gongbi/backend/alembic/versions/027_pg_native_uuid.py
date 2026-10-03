"""PG native UUID 收口（阶段 2A，白总裁决 2026-09-19）

裁决要点：
- 026 不修改；本迁移把 PostgreSQL 上所有逻辑 UUID 列（PK/FK）从 VARCHAR(36)
  收口为 **native UUID**，使 Schema、ORM、实际数据库统一为一个真相。
- SQLite 分支安全 no-op（alembic 链不在 SQLite 执行；演示库由 create_all 管理）。
- 转换前**校验全部已有值**：仅接受 32-hex 或标准连字符 UUID；发现非法值
  直接失败并列出 表/列/值 详单，**绝不生成新 UUID 替代**。
- FK 处理：先 drop 全部涉及 UUID 列的外键 → 改列型（USING c::uuid，PG 自动
  重建表内索引/唯一约束）→ 按原定义重建外键。不关闭约束、不粗暴重建表。
- 兼容两种起点：全新 PG（001→027 链式升级，空表转换无数据风险）；
  已有合法数据的 PG（校验→转换）。
- downgrade：drop FK → 改回 VARCHAR(36) USING c::text → 重建 FK（明确可验证）。
"""
from alembic import op
from sqlalchemy import inspect
from sqlalchemy import text as sa_text

revision = "027_pg_native_uuid"
down_revision = "026_orm_gap_fill"
branch_labels = None
depends_on = None

# ORM metadata 中全部 StrSafeUUID 列（2026-09-19 由 Base.metadata 生成，阶段 2B 的
# PG↔ORM diff 会验证该清单与 ORM 的一致性；新增 UUID 列时必须同步本表）
UUID_COLUMNS = {
    "archive_signatures": ["id", "entity_id", "signed_by"],
    "daily_log_field_values": ["id", "daily_log_id"],
    "daily_log_images": ["id", "daily_log_id", "image_id"],
    "daily_log_templates": ["id", "project_id"],
    "daily_log_versions": ["id", "daily_log_id", "created_by"],
    "daily_logs": [
        "id", "project_id", "workpoint_id", "template_id", "created_by",
        "submitted_by", "approved_by", "output_value_published_by",
    ],
    "issues": ["id", "project_id", "workpoint_id", "daily_log_id", "created_by",
               "discovery_image_id", "rectification_image_id", "review_image_id"],
    "monthly_reports": ["id", "project_id", "workpoint_id"],
    "operation_logs": ["id", "entity_id", "operator_id"],
    "p6_imports": ["id", "project_id", "imported_by"],
    "p6_tasks": ["id", "import_id", "project_id", "workpoint_id"],
    "project_dictionaries": ["id", "project_id", "updated_by"],
    "projects": ["id"],
    "recognition_jobs": [
        "id", "project_id", "image_id", "recognition_result_id",
        "created_by", "retry_of_job_id", "feedback_by",
    ],
    "recognition_results": ["id", "image_id"],
    "site_images": ["id", "project_id", "workpoint_id", "part_id", "uploaded_by"],
    "system_config": ["id"],
    "user_project_links": ["user_id", "project_id"],
    "users": ["id", "project_id"],
    "weekly_plan_tasks": ["id", "project_id", "workpoint_id", "created_by"],
    "weekly_reports": ["id", "project_id", "workpoint_id"],
    "workpoints": ["id", "project_id", "parent_id"],
}

# 32-hex（无连字符）或标准 8-4-4-4-12 连字符形式
_UUID_REGEX = (
    r"^[0-9a-fA-F]{32}$|"
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _is_pg() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def _collect_uuid_fks(insp):
    """收集涉及 UUID 列的全部外键（本表列或被引用列任一侧命中）。

    ⚠️ ondelete 不用 inspector 反射（阶段 2B 实测重建后 ondelete 全丢为 NO ACTION，
    根因疑为 alembic async bind 反射缺失该键），改从 pg_catalog 直查 confdeltype。
    """
    bind = op.get_bind()
    del_map = {"c": "CASCADE", "n": "SET NULL", "r": "RESTRICT",
               "d": "SET DEFAULT", "a": "NO ACTION"}
    fks = []
    for table, cols in UUID_COLUMNS.items():
        if table not in insp.get_table_names():
            continue
        for fk in insp.get_foreign_keys(table):
            touched = any(c in cols for c in fk["constrained_columns"]) or (
                fk["referred_table"] in UUID_COLUMNS
                and any(c in UUID_COLUMNS[fk["referred_table"]] for c in fk["referred_columns"])
            )
            if not touched:
                continue
            # pg_catalog 直查 ondelete（约束名表内唯一，限定 conrelid 防跨表同名）
            ondelete = None
            if fk.get("name"):
                row = bind.execute(sa_text(
                    "SELECT CASE c.confdeltype WHEN 'c' THEN 'CASCADE' WHEN 'n' THEN 'SET NULL' "
                    "WHEN 'r' THEN 'RESTRICT' WHEN 'd' THEN 'SET DEFAULT' ELSE NULL END "
                    "FROM pg_constraint c WHERE c.conname = :n AND c.contype = 'f' "
                    "AND c.conrelid = CAST(:tbl AS regclass)"
                ), {"n": fk["name"], "tbl": table}).fetchone()
                if row and row[0]:
                    ondelete = row[0]
            fks.append({
                "name": fk["name"],
                "table": table,
                "constrained_columns": fk["constrained_columns"],
                "referred_table": fk["referred_table"],
                "referred_columns": fk["referred_columns"],
                "ondelete": ondelete,
            })
    return fks


def _validate_uuid_values(bind):
    """逐表逐列校验已有值；非法值 → 列出 表/列/值 并失败（绝不生成替代 UUID）。

    已是 native uuid 的列跳过——PG 类型系统本身保证值合法，且正则操作符 !~
    只适用于 text（历史教训：对 uuid 列用 !~ 报 operator does not exist）。
    """
    insp = inspect(bind)
    offenders = []
    for table, cols in UUID_COLUMNS.items():
        if table not in insp.get_table_names():
            continue
        col_types = {c["name"]: str(c["type"]).lower() for c in insp.get_columns(table)}
        for col in cols:
            if col not in col_types or col_types[col].startswith("uuid"):
                continue
            rows = bind.execute(
                sa_text(
                    f'SELECT "{col}" FROM "{table}" '
                    f'WHERE "{col}" IS NOT NULL AND "{col}" !~ :re LIMIT 20'
                ),
                {"re": _UUID_REGEX},
            ).fetchall()
            for (value,) in rows:
                offenders.append(f"{table}.{col} = {value!r}")
    if offenders:
        raise RuntimeError(
            "027 发现非法 UUID 值（按裁决禁止生成新 UUID 替代，请人工修复数据后重试）：\n"
            + "\n".join(offenders)
        )


def _alter_columns(bind, target_type: str, using: str) -> None:
    insp = inspect(bind)
    for table, cols in UUID_COLUMNS.items():
        if table not in insp.get_table_names():
            continue
        existing = {c["name"] for c in inspect(bind).get_columns(table)}
        for col in cols:
            if col not in existing:
                continue  # 列由更早迁移创建前的形态差异，diff 工具会把关
            # 链已统一方言感知类型后，PG 上多数列已是 uuid——跳过避免无谓重建
            col_info = next(c for c in inspect(bind).get_columns(table) if c["name"] == col)
            if target_type == "uuid" and str(col_info["type"]).lower().startswith("uuid"):
                continue
            if target_type == "VARCHAR(36)" and not str(col_info["type"]).lower().startswith("uuid"):
                continue
            bind.execute(sa_text(
                f'ALTER TABLE "{table}" ALTER COLUMN "{col}" TYPE {target_type} USING "{col}"{using}'
            ))


def _drop_fks(bind, fks) -> None:
    for fk in fks:
        bind.execute(sa_text(f'ALTER TABLE "{fk["table"]}" DROP CONSTRAINT IF EXISTS "{fk["name"]}"'))


def _recreate_fks(bind, fks) -> None:
    for fk in fks:
        cols = ", ".join(f'"{c}"' for c in fk["constrained_columns"])
        ref_cols = ", ".join(f'"{c}"' for c in fk["referred_columns"])
        ondelete = f" ON DELETE {fk['ondelete']}" if fk.get("ondelete") else ""
        bind.execute(sa_text(
            f'ALTER TABLE "{fk["table"]}" ADD CONSTRAINT "{fk["name"]}" '
            f'FOREIGN KEY ({cols}) REFERENCES "{fk["referred_table"]}" ({ref_cols}){ondelete}'
        ))


def upgrade() -> None:
    if not _is_pg():
        return  # SQLite：create_all 已按 ORM 建原生形态，链不在 SQLite 执行
    bind = op.get_bind()
    insp = inspect(bind)
    # JSON 收口：链上 daily_logs.ai_draft_snapshot 建为 TEXT，ORM 为 JSON
    if "daily_logs" in insp.get_table_names():
        col_types = {c["name"]: str(c["type"]).lower() for c in insp.get_columns("daily_logs")}
        if "ai_draft_snapshot" in col_types and col_types["ai_draft_snapshot"].startswith("text"):
            bind.execute(sa_text(
                'ALTER TABLE "daily_logs" ALTER COLUMN "ai_draft_snapshot" '
                'TYPE json USING NULLIF("ai_draft_snapshot", \'\')::json'
            ))
    # 列宽放宽：源库存在真实 BOQ 业务数据超长（SQLite 不强制限长），放宽无损
    for table, col, width in [("workpoints", "name", 500), ("workpoints", "code", 100)]:
        if table in insp.get_table_names():
            bind.execute(sa_text(
                f'ALTER TABLE "{table}" ALTER COLUMN "{col}" TYPE varchar({width})'
            ))
    fks = _collect_uuid_fks(insp)
    _validate_uuid_values(bind)
    _drop_fks(bind, fks)
    try:
        _alter_columns(bind, "uuid", "::uuid")
    except Exception:
        # 转换失败尽量恢复 FK，避免留下无约束中间态（列型未变时重建必然成功）
        _recreate_fks(bind, fks)
        raise
    _recreate_fks(bind, fks)


def downgrade() -> None:
    if not _is_pg():
        return
    bind = op.get_bind()
    insp = inspect(bind)
    fks = _collect_uuid_fks(insp)
    _drop_fks(bind, fks)
    try:
        _alter_columns(bind, "VARCHAR(36)", "::text")
    except Exception:
        _recreate_fks(bind, fks)
        raise
    _recreate_fks(bind, fks)
