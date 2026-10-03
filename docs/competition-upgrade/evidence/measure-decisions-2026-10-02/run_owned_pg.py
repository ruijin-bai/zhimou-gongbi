"""Owned synthetic 036->046 preservation, contention and strict restore only."""
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[4]
backend = root / "zhimou_gongbi/backend"
sys.path.insert(0, str(backend))
from tools import mainline_pg_acceptance as runner

old = '    runpy.run_path(str(backend / "tools/mainline_upgrade_preservation.py"), run_name="__main__")'
new = '''    from tools import mainline_upgrade_preservation as preservation
    preservation.TO_REVISION = "046_measure_decisions"
    preservation.run()  # Original owned/empty safety gate precedes app/Alembic.
    async def verify_decision_migration():
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import NullPool
        from sqlalchemy import text
        engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SET TRANSACTION READ ONLY"))
                revision = await conn.scalar(text("SELECT version_num FROM alembic_version"))
                assert revision == "046_measure_decisions"
                guards = (await conn.execute(text("SELECT c.relname,t.tgname,p.proname,t.tgenabled::text,t.tgtype "
                    "FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "JOIN pg_proc p ON p.oid=t.tgfoid JOIN pg_namespace pn ON pn.oid=p.pronamespace "
                    "WHERE NOT t.tgisinternal AND n.nspname='public' AND pn.nspname='public' "
                    "AND c.relname IN ('measure_decisions','measure_decision_reviews')"))).all()
                assert len(guards) == 2
                assert {row[0] for row in guards} == {"measure_decisions","measure_decision_reviews"}
                for table, name, function, enabled, kind in guards:
                    assert name == "trg_" + table + "_append_only"
                    assert function == "zhimou_measure_decision_append_only" and enabled in {"O","A"} and kind == 27
                    count = await conn.scalar(text("SELECT count(*) FROM " + table))
                    assert count == 0
                return {"revision": revision, "empty_new_tables": 2, "exact_active_append_only_guards": 2}
        finally:
            await engine.dispose()
    extra = asyncio.run(verify_decision_migration())
    path = local_path(Path(os.environ["ZHIMOU_TEST_RUNTIME_ROOT"]) / "upgrade-preservation.json")
    result = json.loads(path.read_text(encoding="utf-8"))
    result["decision_migration"] = extra
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(extra))'''
assert runner.CHILD_SOURCE.count(old) == 1
runner.CHILD_SOURCE = runner.CHILD_SOURCE.replace(old, new)
sys.argv = ["mainline_pg_acceptance.py", "--execute", "--restore-check", "--pytest-targets",
    "tests/test_measure_decisions_pg.py",
    "tests/test_measure_decisions_registered.py", "tests/test_measures_comparison.py",
    "tests/test_migration_fk_type_consistency.py"]
raise SystemExit(runner.main())
