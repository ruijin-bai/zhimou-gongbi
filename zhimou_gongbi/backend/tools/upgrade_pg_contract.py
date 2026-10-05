"""Disposable U02 PostgreSQL migration/reconciliation. Hard pinned to the dedicated test port."""
import asyncio
import hashlib
import json
import os
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DB = "upgrade_u02_" + uuid.uuid4().hex
DSN = "postgresql+asyncpg://postgres@127.0.0.1:55439/" + TEST_DB
os.environ["DATABASE_URL"] = DSN
os.environ["ZHIMOU_JWT_SECRET"] = uuid.uuid4().hex + uuid.uuid4().hex
os.environ["ZHIMOU_ENCRYPTION_KEY"] = uuid.uuid4().hex + uuid.uuid4().hex
os.environ["SEED_DEMO_DATA"] = "false"

from app.models import User, Workpoint, WorkTask, DailyLog, ActualEntry, WeeklyReport


async def seed():
    engine = create_async_engine(DSN)
    ids = [uuid.uuid4() for _ in range(7)]
    p, author, reviewer, wp, task, log, report = ids
    async with engine.begin() as c:
        head = (await c.execute(text("SELECT version_num FROM alembic_version"))).scalar()
        assert head == "046_measure_decisions", "Only runs on the explicitly prepared old-head isolated database"
        await c.execute(text("INSERT INTO projects(id,name,code,status,is_active,created_at,updated_at) VALUES(:id,'Synthetic U02','U02-test','active',true,:now,:now)"), {"id": p, "now": datetime(2026, 10, 1)})
        for uid in [author, reviewer]:
            await c.execute(User.__table__.insert().values(id=uid, username="u02-" + uid.hex, password_hash="synthetic-unusable", full_name="Synthetic", role="manager"))
        await c.execute(Workpoint.__table__.insert().values(id=wp, project_id=p, name="Synthetic earthwork"))
        await c.execute(WorkTask.__table__.insert().values(id=task, project_id=p, workpoint_id=wp, process_code="fill", metric_code="quantity", unit="m3", target_quantity=100, unit_price=10, currency="USD", source_kind="synthetic"))
        await c.execute(DailyLog.__table__.insert().values(id=log, project_id=p, workpoint_id=wp, work_task_id=task, date=date(2026, 10, 1), created_by=author, approved_by=reviewer, status="submitted", quantity_done=80, quantity_unit="m3", source_kind="synthetic"))
        await c.execute(ActualEntry.__table__.insert().values(work_task_id=task, project_id=p, metric_code="quantity", unit="m3", quantity=80, occurrence_date=date(2026, 10, 1), source_log_id=log, source_revision=1, release_key="synthetic-u02-test", released_by=reviewer, source_kind="synthetic", kind="original", unit_price=10, currency="USD"))
        await c.execute(WeeklyReport.__table__.insert().values(id=report, project_id=p, week_start=date(2026, 9, 28), week_end=date(2026, 10, 4), status="submitted", total_output_value=800, source_snapshot='{"synthetic":"frozen"}'))
    await engine.dispose()
    return p


async def snapshot():
    engine = create_async_engine(DSN)
    async with engine.connect() as c:
        tables = [row[0] for row in (await c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' ORDER BY tablename"))).all()]
        result = {}
        for table in tables:
            # Names originate exclusively from PostgreSQL metadata in this empty-owned test DB.
            rows = [dict(row) for row in (await c.execute(text(f'SELECT * FROM "{table}"'))).mappings()]
            for row in rows:
                if table == "projects":
                    row.pop("timezone", None)
                    row.pop("data_environment", None)
            result[table] = sorted([json.dumps(row, sort_keys=True, default=str) for row in rows])
    await engine.dispose()
    return result


async def configured_roundtrip(p):
    engine = create_async_engine(DSN)
    async with engine.begin() as c:
        rows = (await c.execute(text("SELECT timezone,data_environment FROM projects WHERE id=:id"), {"id": p})).one()
        assert rows == (None, "legacy_unknown")
        await c.execute(text("UPDATE projects SET timezone='Africa/Lagos',data_environment='production' WHERE id=:id"), {"id": p})
        await c.execute(User.__table__.insert().values(username="synthetic-viewer", password_hash="unusable", full_name="Synthetic viewer", role="viewer"))
    await engine.dispose()


if __name__ == "__main__":
    async def create_database():
        engine = create_async_engine("postgresql+asyncpg://postgres@127.0.0.1:55439/postgres", isolation_level="AUTOCOMMIT")
        async with engine.connect() as c:
            await c.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
        await engine.dispose()
    asyncio.run(create_database())
    config = Config("alembic.ini")
    command.upgrade(config, "046_measure_decisions")
    project = asyncio.run(seed())
    before = asyncio.run(snapshot())
    command.upgrade(config, "047_project_time_viewer")
    after = asyncio.run(snapshot())
    assert before == after, "Migration must preserve every old cell including frozen report/quantity/amount"
    command.downgrade(config, "046_measure_decisions")
    assert asyncio.run(snapshot()) == before
    command.upgrade(config, "047_project_time_viewer")
    asyncio.run(configured_roundtrip(project))
    try:
        command.downgrade(config, "046_measure_decisions")
    except RuntimeError as exc:
        assert "不可降级" in str(exc)
    else:
        raise AssertionError("Configured project/viewer account must prevent destructive downgrade")
    receipt = {"check": "U02 isolated PostgreSQL", "port": 55439, "old_rows_preserved": {k: len(v) for k, v in before.items()},
               "old_snapshot_sha256": hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(),
               "migration": "046 -> 047", "clean_downgrade": "passed", "configured_downgrade": "refused", "business_database_modified": False}
    output = Path("../../output/upgrade/u02-pg.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt))
