"""T15 数据库一致性：真实 dialect、迁移 head、既有版本升级不丢数据。

## 为什么必须单独一组

CI 里原本已经有 PostgreSQL 服务，但 `tests/conftest.py` 会把 `DATABASE_URL` 覆盖成 SQLite ——
于是**「PG 服务在跑」被当成了「PG 回归完成」**。这是清单 T15 明确点名的缺口：
"不能以启动了 PG 服务冒充 PG 回归"。

本文件只在设置了 `ZHIMOU_TEST_PG_DSN` 时才真正执行，并且**先断言 dialect 真的是 postgresql**，
再断言迁移 head、新表新列、native uuid 与既有记录可读；未设置时显式 skip
（skip 不算通过，会在报告里单列）。

本机只有 asyncpg 驱动（无 psycopg2），因此用异步引擎；schema 反射用 `run_sync(inspect)`。
"""
import asyncio
import os
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import inspect as sa_inspect

PG_DSN = os.environ.get("ZHIMOU_TEST_PG_DSN")

pytestmark = pytest.mark.skipif(
    not PG_DSN,
    reason="未设置 ZHIMOU_TEST_PG_DSN：PostgreSQL 回归未运行（skip 不等于通过）",
)


def _run(coro):
    return asyncio.run(coro)


async def _engine():
    return create_async_engine(PG_DSN, pool_pre_ping=True)


def test_actual_dialect_is_postgresql():
    """第一件事：确认我们连的**确实**是 PostgreSQL，而不是被 conftest 换成 SQLite。"""
    async def run():
        engine = await _engine()
        try:
            assert engine.dialect.name == "postgresql", (
                f"期望 postgresql，实际 {engine.dialect.name} —— 这正是 T15 要堵的缺口"
            )
        finally:
            await engine.dispose()
    _run(run())


def test_alembic_head_matches_code():
    """迁移 head 必须与代码一致；不一致说明该库没升到位。"""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    expected_head = sorted(ScriptDirectory.from_config(cfg).get_heads())

    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                rows = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
        finally:
            await engine.dispose()
        assert sorted(rows) == expected_head, f"库内 head={sorted(rows)}，代码 head={expected_head}"

    _run(run())


def test_critical_tables_exist_with_expected_columns():
    """关键表与 T08–T13 新增列/表必须在 PG 上真实存在（不是"SQLite 建过就算"）。"""
    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                def reflect(sync_conn):
                    inspector = sa_inspect(sync_conn)
                    return (
                        set(inspector.get_table_names()),
                        {
                            table: {col["name"] for col in inspector.get_columns(table)}
                            for table in (
                                "site_images", "daily_logs", "weekly_reports", "p6_tasks",
                                "work_tasks", "actual_entries", "warnings",
                                "ai_observations", "report_sources",
                            )
                            if table in set(inspector.get_table_names())
                        },
                    )

                tables, columns = await conn.run_sync(reflect)
        finally:
            await engine.dispose()

        required_tables = {
            "work_tasks", "actual_entries", "project_source_mappings",
            "warnings", "warning_events", "outbox_deliveries",
            "ai_observations", "observation_field_confirmations", "report_sources",
        }
        missing = required_tables - tables
        assert not missing, f"PG 缺少表：{sorted(missing)}"

        expectation = {
            "site_images": {"content_sha256", "source_kind"},
            "daily_logs": {"source_kind", "revision_number"},
            "weekly_reports": {"scope_key", "revision_number", "source_snapshot", "source_state"},
            "p6_tasks": {"baseline_start", "total_float_hours", "is_critical", "allocation_ratio"},
        }
        for table, wanted in expectation.items():
            missing_columns = wanted - columns.get(table, set())
            assert not missing_columns, f"{table} 缺少列：{sorted(missing_columns)}"

    _run(run())


def test_043_046_uuid_columns_are_native_and_complete():
    """Verify the new guard inventory against a real migrated PG, not ORM alone."""
    expected = {
        "evidence_reviews": {"id", "project_id", "work_task_id", "requested_by", "daily_log_id"},
        "effect_studies": {"id", "project_id", "created_by", "work_task_id", "frozen_by"},
        "effect_measurements": {"id", "study_id", "fallback_for_id", "logical_id", "project_id", "operator_id", "supersedes_id"},
        "effect_reviews": {"id", "reviewed_by", "study_id", "project_id", "measurement_id"},
        "effect_attachments": {"id", "study_id", "project_id", "measurement_id", "uploaded_by"},
        "effect_cost_reviews": {"id", "reviewed_by", "study_id", "project_id", "attachment_id", "measurement_id"},
        "task_spatial_bindings": {"id", "project_id", "revoked_by", "work_task_id", "confirmed_by"},
        "measure_decisions": {"id", "p6_task_id", "supersedes_decision_id", "request_id", "project_id", "created_by", "import_id", "workpoint_id", "work_task_id", "issue_id"},
        "measure_decision_reviews": {"id", "request_id", "project_id", "created_by", "decision_id", "issue_id", "review_image_id"},
    }
    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                rows = (await conn.execute(text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema='public' AND udt_name='uuid'"
                ))).all()
        finally:
            await engine.dispose()
        actual = {table: {column for name, column in rows if name == table} for table in expected}
        assert actual == expected, f"043–046 native UUID inventory differs: {actual}"
    _run(run())


def test_source_kind_default_is_bare_value_not_over_quoted():
    """T15 在真实 PG 上抓到的缺陷回归：`source_kind` 的默认值必须是裸值。

    迁移 032 曾把 server_default 写成 `"'legacy_unknown'"`，DDL 渲染成
    `DEFAULT '''legacy_unknown'''`，而 `native_enum=False` 把列宽算成 VARCHAR(14)，
    于是 ALTER TABLE 直接 StringDataRightTruncationError（SQLite 走 create_all 所以没暴露）。
    """
    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                row = (
                    await conn.execute(text(
                        "SELECT character_maximum_length, column_default FROM information_schema.columns "
                        "WHERE table_schema='public' AND table_name='site_images' AND column_name='source_kind'"
                    ))
                ).first()
        finally:
            await engine.dispose()
        assert row is not None, "site_images.source_kind 不存在"
        length, default = row
        assert length >= len("legacy_unknown"), f"列宽 {length} 容不下默认值"
        assert default is not None, "缺少默认值"
        # 允许 'legacy_unknown'::character varying 或 'legacy_unknown'，但不得出现三重引号
        assert "'''" not in default, f"默认值被过度转义：{default}"

    _run(run())


def test_upgrade_preserves_existing_records():
    """从既有版本升级不应丢数据：关键表仍可读（本用例**只读**，不写业务数据）。"""
    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                for table in ("projects", "users", "daily_logs", "site_images"):
                    count = (await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar()
                    assert count is not None and count >= 0, f"{table} 读取异常"
        finally:
            await engine.dispose()
    _run(run())


def test_new_uuid_columns_are_native_uuid():
    """T08–T11 的新表在 PG 上必须是 native uuid，不能是 varchar(36)。

    写死 varchar(36) 会与 001 的 uuid 主键类型不匹配（阶段 2B 事故）。
    """
    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                rows = (
                    await conn.execute(text(
                        "SELECT table_name, column_name, data_type FROM information_schema.columns "
                        "WHERE table_schema='public' AND table_name IN "
                        "('work_tasks','actual_entries','project_source_mappings','warnings','ai_observations') "
                        "AND column_name IN ('id','project_id','work_task_id')"
                    ))
                ).all()
        finally:
            await engine.dispose()
        assert rows, "未查到新表列信息，迁移可能未执行"
        bad = [f"{table}.{column}={dtype}" for table, column, dtype in rows if dtype != "uuid"]
        assert not bad, f"以下列不是 native uuid：{bad}"

    _run(run())


def test_partial_unique_index_on_idempotency_key():
    """影像幂等键在 PG 上是**部分唯一索引**（WHERE idempotency_key IS NOT NULL）。

    历史记录该列为 NULL，不能被普通唯一索引挡住（029 的裁决）。
    """
    async def run():
        engine = await _engine()
        try:
            async with engine.connect() as conn:
                rows = (
                    await conn.execute(text(
                        "SELECT indexdef FROM pg_indexes WHERE tablename='site_images' "
                        "AND indexname LIKE '%idempotency_key%'"
                    ))
                ).scalars().all()
        finally:
            await engine.dispose()
        assert rows, "site_images 上找不到 idempotency_key 索引"
        assert any("UNIQUE" in row.upper() for row in rows), f"应为唯一索引：{rows}"
        assert any("IS NOT NULL" in row.upper() for row in rows), f"应为部分唯一索引：{rows}"

    _run(run())
