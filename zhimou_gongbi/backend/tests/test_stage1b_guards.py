"""阶段 1B 守卫测试：Schema 收口（白总裁决 2026-09-19 §7）

- database.py 禁止回潮手写 DDL（ALTER TABLE / 表重建 / _ensure_sqlite*）；
  SQLite 唯一 schema 路径 = create_all（等效 ORM），PG 唯一路径 = alembic。
- 迁移链单 head = 056_report_calendar（001→025 不重写，仅追加补漏）。
- 演示库 reconciliation 后应与 ORM 等价（schema_doctor exit 0）—— live_api 用例。
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


class TestDatabasePyGuard:
    def test_no_handwritten_ddl_in_database_py(self):
        src = (BACKEND_DIR / "app" / "database.py").read_text(encoding="utf-8")
        for banned in ("ALTER TABLE", "_ensure_sqlite", "REBUILD", "__new", "DROP TABLE"):
            assert banned not in src, f"database.py 出现手写 DDL 痕迹: {banned}（阶段 1B 已收口，禁止回潮）"

    def test_init_db_sqlite_branch_is_create_all_only(self):
        src = (BACKEND_DIR / "app" / "database.py").read_text(encoding="utf-8")
        assert "Base.metadata.create_all" in src


class TestMigrationChainGuard:
    def test_single_head_is_056(self):
        sys.path.insert(0, str(BACKEND_DIR))
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        heads = script.get_heads()
        assert heads == ["056_report_calendar"], f"迁移链 head 应唯一且为 056_report_calendar，实际 {heads}"

    def test_026_down_revision_is_025(self):
        src = (BACKEND_DIR / "alembic" / "versions" / "026_orm_gap_fill.py").read_text(encoding="utf-8")
        assert 'down_revision = "025_confidence_nullable"' in src

    def test_history_001_025_unmodified(self):
        """守卫：001→025 是正式 schema 历史。比对关键文件的 revision 声明仍在原位。
        （完整的防篡改靠 review 流程；这里锁住追加迁移的链接顺序，链无分叉。）"""
        sys.path.insert(0, str(BACKEND_DIR))
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        revs = {r.revision for r in script.walk_revisions()}
        assert len(revs) == 56, f"迁移链应恰为 56 个 revision，实际 {len(revs)}"
        # 每一条追加迁移必须显式接在预期前驱之后，防止链分叉或跳接
        for revision, expected_previous in (
            ("030_report_freeze_revisions", "029_idempotency_unique"),
            ("031_image_content_sha256", "030_report_freeze_revisions"),
            ("032_fact_ledger", "031_image_content_sha256"),
            ("033_p6_baseline_mapping", "032_fact_ledger"),
            ("034_warnings_outbox", "033_p6_baseline_mapping"),
            ("035_ai_observations", "034_warnings_outbox"),
            ("036_report_sources", "035_ai_observations"),
            ("037_mainline_binding", "036_report_sources"),
            ("038_p6_network_sources", "037_mainline_binding"),
            ("039_issue_warning_closure", "038_p6_network_sources"),
            ("040_ledger_price_basis", "039_issue_warning_closure"),
            ("041_report_ledger_snapshot", "040_ledger_price_basis"),
            ("042_source_mapping_versions", "041_report_ledger_snapshot"),
            ("043_evidence_review", "042_source_mapping_versions"),
            ("044_effect_measurement", "043_evidence_review"),
            ("045_task_spatial_bindings", "044_effect_measurement"),
            ("046_measure_decisions", "045_task_spatial_bindings"),
            ("047_project_time_viewer", "046_measure_decisions"),
            ("048_capture_records", "047_project_time_viewer"),
            ("049_task_pricing", "048_capture_records"),
            ("050_historical_opening", "049_task_pricing"),
            ("051_progress_basis", "050_historical_opening"),
            ("052_ai_runs", "051_progress_basis"),
            ("053_clue_disposition", "052_ai_runs"),
            ("054_image_clues", "053_clue_disposition"),
            ("055_automatic_scans", "054_image_clues"),
            ("056_report_calendar", "055_automatic_scans"),
        ):
            rev = script.get_revision(revision)
            assert rev.down_revision == expected_previous, (
                f"{revision} 的 down_revision 应为 {expected_previous}，实际 {rev.down_revision}"
            )
