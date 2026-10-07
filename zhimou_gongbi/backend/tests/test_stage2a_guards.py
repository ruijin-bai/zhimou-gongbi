"""阶段 2A 守卫测试：PG 迁移准备（027 / 搬运工具 / schema diff / compose 模板）

- 当前迁移链 head=054_scene_records；027 历史保留 SQLite no-op 与非法值阻断语义；
- 搬运工具 TABLE_ORDER 必须与 ORM metadata 表集合完全一致（防漏表）；
- UUID/JSON 转换函数单测（非法值阻断、不造新 UUID）；
- zhimou_gongbi/.env.example（compose 变量模板）存在。
注意：**027 的在线验证属阶段 2B 硬门**，本文件不宣称 PG 在线验证通过。
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


class TestMigration027:
    def test_head_is_054(self):
        sys.path.insert(0, str(BACKEND_DIR))
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        assert script.get_heads() == ["054_scene_records"]

    def test_027_has_sqlite_noop_and_blocking_semantics(self):
        src = (BACKEND_DIR / "alembic" / "versions" / "027_pg_native_uuid.py").read_text(encoding="utf-8")
        # SQLite no-op 守卫
        assert 'op.get_bind().dialect.name == "postgresql"' in src
        assert 'if not _is_pg():' in src
        assert "return  # SQLite" in src
        # 非法值阻断（绝不生成新 UUID）
        assert "027 发现非法 UUID 值" in src
        assert "禁止生成新 UUID 替代" in src
        # FK 顺序处理：先 drop 后 recreate
        assert "_drop_fks" in src and "_recreate_fks" in src
        # downgrade 存在且方向可验证
        assert '_alter_columns(bind, "VARCHAR(36)", "::text")' in src

    def test_027_uuid_inventory_matches_orm(self):
        """027 的 UUID_COLUMNS 必须与 ORM StrSafeUUID 列集合一致（防模型演进漏更）。

        030_report_freeze_revisions 在 027 之后为周/月报追加了自引用
        revision_of_id UUID 列（独立迁移负责建列）；032_fact_ledger 新增
        work_tasks / actual_entries / project_source_mappings 三张账本表（同理）。
        这两批是允许的 027↔ORM 差异；出现任何其他漂移本测试照常失败。
        """
        import os
        os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///.pytest_tmp/_guard_inv.db")
        sys.path.insert(0, str(BACKEND_DIR))
        import app.models  # noqa: F401
        from app.core.db_types import StrSafeUUID
        from app.database import Base

        orm_map = {}
        for tname, t in Base.metadata.tables.items():
            cols = [c.name for c in t.columns
                    if isinstance(c.type, StrSafeUUID) or (hasattr(c.type, "impl") and isinstance(c.type.impl, StrSafeUUID))]
            if cols:
                orm_map[tname] = sorted(cols)
        # 解析 027 源码中的 UUID_COLUMNS 字面量
        import ast
        src = (BACKEND_DIR / "alembic" / "versions" / "027_pg_native_uuid.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        mig_map = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "UUID_COLUMNS":
                mig_map = {k: sorted(v) for k, v in ast.literal_eval(node.value).items()}
        assert mig_map is not None, "027 未找到 UUID_COLUMNS 定义"

        post_027 = {
            # 047–049独立创建原生UUID列，禁止回写027历史迁移。
            "task_config_changes": {"id", "task_id", "author_id"},
            "collection_report_rules": {"id", "project_id", "author_id", "base_id"},
            "ai_automation_policies": {"id", "project_id", "author_id", "base_id"},
            "automation_jobs": {"id", "project_id", "actor_id"},
            "project_configurations": {"id", "project_id", "author_id", "base_id"},
            "mobile_memberships": {"user_id", "project_id", "leader_id"},
            "mobile_preferences": {"user_id", "project_id"},
            "scene_records": {"id", "project_id", "owner_id", "workpoint_id"},
            "scene_record_images": {"record_id", "image_id"},
            "scene_record_links": {"id", "record_id", "daily_log_id", "issue_id", "actor_id"},
            "image_likes": {"image_id", "user_id"},
            "image_comments": {"id", "image_id", "author_id", "parent_id"},
            "weekly_reports": {"revision_of_id"},
            "monthly_reports": {"revision_of_id"},
            # 032_fact_ledger：三张新账本表整体由 032 建表，027 清单里本就不该有
            "work_tasks": {"id", "project_id", "workpoint_id", "owner_id", "created_by"},
            "actual_entries": {
                "id", "project_id", "work_task_id", "corrects_entry_id", "source_log_id", "released_by",
            },
            "project_source_mappings": {"id", "project_id", "target_id", "created_by", "supersedes_id", "confirmed_by"},
            # 034_warnings_outbox：三张新表同样整体由 034 建表
            "warnings": {
                "id", "project_id", "owner_id", "linked_issue_id",
                "acknowledged_by", "closed_by",
            },
            "warning_events": {"id", "warning_id", "actor_id"},
            "outbox_deliveries": {"id", "project_id", "warning_id"},
            # 035_ai_observations：两张新表
            "ai_observations": {
                "id", "project_id", "job_id", "primary_image_id", "daily_log_id",
            },
            "observation_field_confirmations": {"id", "observation_id", "confirmed_by"},
            # 036_report_sources：新表（report_id 为多态引用，不建 FK）
            "report_sources": {"id", "project_id", "report_id", "source_id"},
            # 037新表独立迁移建原生UUID，027历史保持原样。
            "task_plan_mappings": {"id", "project_id", "import_id", "p6_task_id", "work_task_id", "confirmed_by"},
            # 038 固定批次的关系/日历原行，UUID只包含明确内部引用。
            "p6_source_relations": {"id", "project_id", "import_id", "predecessor_task_id", "successor_task_id"},
            "p6_source_calendars": {"id", "project_id", "import_id"},
            # 043–046 each create these native UUID columns independently of 027.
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
        # 033 为已存在的 p6_tasks 追加的 UUID 列（表本身在 027 清单内，只吃列级差异）
        post_027_column_additions = {
            "p6_tasks": {"work_task_id", "mapping_confirmed_by"},
            "daily_logs": {"work_task_id"},
            # 039 问题闭环归属与人工复核；032来源表的042两列在上方完整清单内。
            "issues": {"work_task_id", "owner_id", "review_submitted_by", "reviewed_by"},
        }
        # 1) ORM 相对 027 清单的新增列必须恰为白名单，不得有其他漂移
        actual_diff = {}
        for tname, cols in orm_map.items():
            extra = set(cols) - set(mig_map.get(tname, []))
            if extra:
                actual_diff[tname] = extra
        expected_diff = dict(post_027)
        for tname, cols in post_027_column_additions.items():
            if tname in expected_diff:
                expected_diff[tname] = expected_diff[tname] | cols
            else:
                expected_diff[tname] = set(cols)
        assert actual_diff == expected_diff, f"ORM UUID 列出现白名单之外的漂移: {actual_diff}"
        # 2) 剔除白名单后，027 清单仍须与 ORM 完全一致（含列集与表集）。
        #    完全由 032 新建的表在剔除白名单后会变成空集，不参与 027 比对。
        adjusted = {
            tname: sorted(set(cols) - expected_diff.get(tname, set()))
            for tname, cols in orm_map.items()
        }
        adjusted = {tname: cols for tname, cols in adjusted.items() if cols}
        assert {k: sorted(v) for k, v in mig_map.items()} == adjusted, "027 UUID_COLUMNS 与 ORM 漂移"


class TestMigrateTool:
    def test_target_requires_current_head_before_transfer(self):
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        from migrate_sqlite_to_pg import _target_revision_is_current
        assert _target_revision_is_current("054_scene_records")
        for revision in (None, "049_ai_automation_policies", "046_measure_decisions", "048_collection_report_rules", "unknown"):
            assert not _target_revision_is_current(revision)

    def test_table_order_covers_all_orm_tables(self):
        sys.path.insert(0, str(BACKEND_DIR))
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        import app.models  # noqa: F401
        from app.database import Base
        from migrate_sqlite_to_pg import SKIP_TABLES, TABLE_ORDER

        orm_tables = set(Base.metadata.tables)
        assert set(TABLE_ORDER) == orm_tables, (
            f"搬运清单与 ORM 不一致：缺 {sorted(orm_tables - set(TABLE_ORDER))}，"
            f"多 {sorted(set(TABLE_ORDER) - orm_tables)}"
        )
        assert "construction_parts" in SKIP_TABLES and "alembic_version" in SKIP_TABLES
        assert len(TABLE_ORDER) == len(set(TABLE_ORDER)), "搬运顺序不能重复表"
        for table in Base.metadata.tables.values():
            for fk in table.foreign_keys:
                parent = fk.column.table.name
                if parent != table.name:
                    assert TABLE_ORDER.index(parent) < TABLE_ORDER.index(table.name), f"{table.name}必须在依赖{parent}之后搬运"

    def test_config_revision_history_parent_first_and_invalid_links_block(self):
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        import migrate_sqlite_to_pg as m
        from uuid import uuid4
        parent, child, missing = (uuid4() for _ in range(3))
        for table in ("collection_report_rules", "ai_automation_policies", "project_configurations"):
            rows = [(child, parent, {"events": ["批准"]}), (parent, None, {"events": ["提交"]})]
            before = list(rows)
            m._blockers.clear()
            assert m._order_revision_rows(table, "base_id", ["id", "base_id", "payload"], rows) == [rows[1], rows[0]]
            assert rows == before and not m._blockers
            for bad, reason in (([(child, missing)], "缺父"), ([(child, parent), (parent, child)], "循环"), ([(child, child)], "循环"), ([(child, None), (child, None)], "重复主键")):
                m._blockers.clear()
                assert m._order_revision_rows(table, "base_id", ["id", "base_id"], bad) == bad
                assert any(table in message and reason in message for message in m._blockers)
        m._blockers.clear()

    def test_source_revision_self_reference_parent_first_without_changing_values(self):
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        import migrate_sqlite_to_pg as m
        from uuid import uuid4
        parent, child, grandson, independent = (uuid4() for _ in range(4))
        rows = [(grandson, child, 3, "孙修订原说明"), (independent, None, 1, "独立出处"), (child, parent, 2, "第二修订"), (parent, None, 1, "旧记录未补签")]
        before = list(rows); m._blockers.clear()
        ordered = m._order_source_mapping_revisions(["id", "supersedes_id", "governance_revision", "note"], rows)
        assert ordered == [rows[1], rows[3], rows[2], rows[0]]
        assert rows == before and set(ordered) == set(before) and not m._blockers
        assert m._order_source_mapping_revisions(["id", "note"], [(parent, "旧平表")]) == [(parent, "旧平表")]

    def test_source_revision_missing_parent_cycle_and_self_loop_block_before_write(self):
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        import migrate_sqlite_to_pg as m
        from uuid import uuid4
        first, second, missing = (uuid4() for _ in range(3))
        for rows, reason in (([(first, missing)], "缺父"), ([(first, second), (second, first)], "循环"), ([(first, first)], "循环")):
            m._blockers.clear()
            assert m._order_source_mapping_revisions(["id", "supersedes_id"], rows) == rows
            assert any(reason in message and "project_source_mappings" in message for message in m._blockers)

    def test_uuid_conversion_blocks_invalid(self):
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        import migrate_sqlite_to_pg as m

        m._blockers.clear()
        ok_hex = m._convert_uuid("t", "c", "pk1", "a" * 32)
        ok_dash = m._convert_uuid("t", "c", "pk2", "a]".replace("]", ""))  # 非法样例另测
        assert isinstance(ok_hex, __import__("uuid").UUID)
        m._convert_uuid("t", "c", "pk3", "not-a-uuid")
        assert any("pk3" in b for b in m._blockers), "非法 UUID 未被阻断记录"

    def test_json_conversion_blocks_invalid(self):
        sys.path.insert(0, str(BACKEND_DIR / "tools"))
        import migrate_sqlite_to_pg as m

        m._blockers.clear()
        assert m._convert_json("t", "c", "pk1", '{"a": 1}') == {"a": 1}
        m._convert_json("t", "c", "pk2", "{broken")
        assert any("pk2" in b for b in m._blockers)


class TestComposeEnvTemplate:
    def test_project_env_example_exists(self):
        assert (BACKEND_DIR.parent / ".env.example").exists()
        src = (BACKEND_DIR.parent / ".env.example").read_text(encoding="utf-8")
        for var in ("POSTGRES_PASSWORD", "ZHIMOU_JWT_SECRET", "ZHIMOU_ENCRYPTION_KEY"):
            assert var in src
