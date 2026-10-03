"""T03 迁移 030_report_freeze_revisions 独立验证（SQLite 上直跑 upgrade()）。

覆盖派单验收中的迁移硬约束：
1. 遗留行绝不改写正文，只补 scope_key/revision_number 等元数据列，
   source_state 落 legacy_unknown——不伪造历史来源日报 ID。
2. 遗留重复（同项目/周期/范围/修订号 >1 行）必须显式报错要求人工审计，
   严禁静默删重（删掉的是正式报告 = 数据事故）。
3. 唯一索引 ux_*_report_scope_revision 建成后，重复插入被数据库层拒绝。

不导入 app（不走 create_all），直接用 SQLAlchemy 引擎 + alembic
MigrationContext/Operations 以编程方式执行迁移模块的 upgrade()，
确保验证的是迁移脚本本身而非 ORM 建表路径。
"""
import importlib.util
import shutil
import tempfile
import uuid
from pathlib import Path

import pytest
from sqlalchemy import (
    Column, Date, Integer, MetaData, String, Table, Text, create_engine, inspect, text,
)
from alembic.migration import MigrationContext
from alembic.operations import Operations

BACKEND_DIR = Path(__file__).resolve().parent.parent
MIGRATION_FILE = BACKEND_DIR / "alembic" / "versions" / "030_report_freeze_revisions.py"

# 不用 pytest 的 tmp_path：其 pytest-of-* 根目录在本机易被 ACL 卡死（WinError 5）。
# 自管理子目录：新建不扫描既有目录，测试结束自行清理。
_PYTEST_TMP = BACKEND_DIR / ".pytest_tmp"


@pytest.fixture()
def work_dir():
    d = Path(tempfile.mkdtemp(dir=str(_PYTEST_TMP)))
    yield d
    shutil.rmtree(d, ignore_errors=True)


def _load_migration_module():
    spec = importlib.util.spec_from_file_location(
        "mig030_report_freeze_revisions", str(MIGRATION_FILE)
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_upgrade(mod, engine) -> None:
    """在单个事务里执行迁移 upgrade()（失败即回滚，不残留半套 DDL）。"""
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        ops = Operations(ctx)
        # 迁移模块内 `from alembic import op` 是模块级名字，重绑定到编程式 Operations
        mod.op = ops
        mod.upgrade()


def _legacy_engine(work_dir, name: str):
    """构造一张 030 之前的周/月报骨架表（仅含迁移引用到的既有列）。"""
    engine = create_engine(f"sqlite:///{(work_dir / name).as_posix()}")
    md = MetaData()
    Table(
        "weekly_reports", md,
        Column("id", String(36), primary_key=True),
        Column("project_id", String(36), nullable=False),
        Column("week_start", Date, nullable=False),
        Column("week_end", Date),
        Column("workpoint_id", String(36)),
        Column("progress", Text),
    )
    Table(
        "monthly_reports", md,
        Column("id", String(36), primary_key=True),
        Column("project_id", String(36), nullable=False),
        Column("month", String(7), nullable=False),
        Column("workpoint_id", String(36)),
        Column("progress", Text),
    )
    md.create_all(engine)
    return engine


def _insert_legacy(engine, table: str, project_id, period_col, period_value, progress, workpoint_id=None):
    with engine.begin() as conn:
        conn.execute(
            text(
                f"INSERT INTO {table} (id, project_id, {period_col}, workpoint_id, progress) "
                f"VALUES (:id, :pid, :period, :wp, :prog)"
            ),
            {
                "id": uuid.uuid4().hex,
                "pid": project_id,
                "period": period_value,
                "wp": workpoint_id,
                "prog": progress,
            },
        )


def test_upgrade_preserves_legacy_rows_and_marks_source_unknown(work_dir):
    mod = _load_migration_module()
    engine = _legacy_engine(work_dir, "legacy_ok.db")
    wp_id = uuid.uuid4().hex
    _insert_legacy(engine, "weekly_reports", "proj-a", "week_start", "2026-09-21", "A 项目级原文", None)
    _insert_legacy(engine, "weekly_reports", "proj-b", "week_start", "2026-09-21", "B 分项原文", wp_id)
    _insert_legacy(engine, "monthly_reports", "proj-a", "month", "2026-09", "月报原文", None)

    _run_upgrade(mod, engine)

    insp = inspect(engine)
    weekly_cols = {c["name"] for c in insp.get_columns("weekly_reports")}
    assert {"scope_key", "revision_number", "revision_of_id", "revision_reason",
            "source_snapshot", "source_state", "metric_version", "source_cutoff_at"} <= weekly_cols
    monthly_cols = {c["name"] for c in insp.get_columns("monthly_reports")}
    assert {"scope_key", "revision_number", "source_state"} <= monthly_cols

    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT project_id, workpoint_id, progress, scope_key, revision_number, "
            "revision_of_id, source_state, source_snapshot, metric_version, source_cutoff_at "
            "FROM weekly_reports ORDER BY project_id"
        )).all()
    assert len(rows) == 2
    # 正文原值不动
    assert [r[2] for r in rows] == ["A 项目级原文", "B 分项原文"]
    # scope_key 按分项归属推导
    by_project = {r[0]: r for r in rows}
    assert by_project["proj-a"][3] == "project"
    assert by_project["proj-b"][3] == f"workpoint:{wp_id}"
    # 遗留行：修订槽 1、无指回、来源未知（不伪造日报 ID/指标版本/截点）
    for r in rows:
        assert r[4] == 1 and r[5] is None and r[6] == "legacy_unknown"
        assert r[7] is None and r[8] is None and r[9] is None

    with engine.connect() as conn:
        monthly = conn.execute(text(
            "SELECT scope_key, revision_number, source_state, progress FROM monthly_reports"
        )).all()
    assert monthly == [("project", 1, "legacy_unknown", "月报原文")]

    # 唯一索引建成，且能实际拦截同项目/周期/范围/修订号的重复插入
    indexes = {i["name"]: i for i in insp.get_indexes("weekly_reports")}
    # SQLite 反射的 unique 返回 1/0，PG 返回 bool，二者等价处理
    assert bool(indexes["ux_weekly_report_scope_revision"]["unique"]) is True
    with pytest.raises(Exception) as exc_info:
        _insert_legacy(engine, "weekly_reports", "proj-a", "week_start", "2026-09-21", "重复行", None)
    assert "UNIQUE" in str(exc_info.value).upper()


def test_upgrade_with_duplicate_legacy_rows_fails_loudly_and_keeps_rows(work_dir):
    mod = _load_migration_module()
    engine = _legacy_engine(work_dir, "legacy_dup.db")
    _insert_legacy(engine, "weekly_reports", "proj-a", "week_start", "2026-09-21", "第一份", None)
    _insert_legacy(engine, "weekly_reports", "proj-a", "week_start", "2026-09-21", "重复份", None)

    with pytest.raises(RuntimeError) as exc_info:
        _run_upgrade(mod, engine)
    assert "duplicate legacy report scope" in str(exc_info.value)

    # 关键红线：绝不静默删重。迁移失败回滚后两行正式报告都必须还在。
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT progress FROM weekly_reports WHERE project_id='proj-a'"
        )).scalars().all()
    assert sorted(rows) == sorted(["第一份", "重复份"])


def test_downgrade_removes_added_columns_and_index(work_dir):
    mod = _load_migration_module()
    engine = _legacy_engine(work_dir, "downgrade.db")
    _insert_legacy(engine, "weekly_reports", "proj-a", "week_start", "2026-09-21", "原文", None)

    _run_upgrade(mod, engine)
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        ops = Operations(ctx)
        mod.op = ops
        mod.downgrade()
        conn.commit()

    insp = inspect(engine)
    weekly_cols = {c["name"] for c in insp.get_columns("weekly_reports")}
    assert not ({"scope_key", "revision_number", "source_state"} & weekly_cols)
    assert "ux_weekly_report_scope_revision" not in {i["name"] for i in insp.get_indexes("weekly_reports")}
    # 正文数据在降级后依然完好
    with engine.connect() as conn:
        assert conn.execute(text("SELECT progress FROM weekly_reports")).scalar() == "原文"
