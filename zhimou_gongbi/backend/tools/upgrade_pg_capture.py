"""Hard-pinned disposable PostgreSQL capture migration and true concurrent submits."""
import asyncio
import hashlib
import json
import os
import sys
import uuid
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEST_DB = "upgrade_u03_" + uuid.uuid4().hex
DSN = "postgresql+asyncpg://postgres@127.0.0.1:55439/" + TEST_DB
os.environ.update(DATABASE_URL=DSN, ZHIMOU_JWT_SECRET=uuid.uuid4().hex, ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex, SEED_DEMO_DATA="false")
from alembic import command
from alembic.config import Config
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models import User, Workpoint, WorkTask, DailyLog, ActualEntry, WeeklyReport, Project
from app.models.capture_record import CaptureRecord, CaptureRequestReceipt
from app.schemas.capture_record import CaptureCreate, CaptureAction
from app.services.capture_service import CaptureService
from app.core.exceptions import ConflictException


async def prepare():
    engine = create_async_engine("postgresql+asyncpg://postgres@127.0.0.1:55439/postgres", isolation_level="AUTOCOMMIT")
    async with engine.connect() as c:
        await c.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    await engine.dispose()


async def old_fixture():
    engine = create_async_engine(DSN)
    p, author, reviewer, wp, task, log, report = [uuid.uuid4() for _ in range(7)]
    async with engine.begin() as c:
        await c.execute(Project.__table__.insert().values(id=p, name="Synthetic isolated capture", code="U03", timezone="Africa/Lagos", data_environment="production"))
        for uid in (author, reviewer):
            await c.execute(User.__table__.insert().values(id=uid, username=uid.hex, password_hash="unusable", full_name="Synthetic", role="admin"))
        await c.execute(Workpoint.__table__.insert().values(id=wp, project_id=p, name="Fill"))
        await c.execute(WorkTask.__table__.insert().values(id=task, project_id=p, workpoint_id=wp, process_code="FILL", unit="m3", unit_price=10, currency="USD"))
        await c.execute(DailyLog.__table__.insert().values(id=log, project_id=p, workpoint_id=wp, date=date(2026, 10, 1), created_by=author, approved_by=reviewer, status="submitted", quantity_done=80, quantity_unit="m3", source_kind="synthetic"))
        await c.execute(ActualEntry.__table__.insert().values(work_task_id=task, project_id=p, metric_code="quantity", unit="m3", quantity=80, occurrence_date=date(2026, 10, 1), source_log_id=log, source_revision=1, release_key="old-fixture", released_by=reviewer, source_kind="synthetic", kind="original", unit_price=10, currency="USD"))
        await c.execute(WeeklyReport.__table__.insert().values(id=report, project_id=p, week_start=date(2026, 9, 28), week_end=date(2026, 10, 4), status="submitted", total_output_value=800, source_snapshot='{"old":"frozen"}'))
    await engine.dispose()
    return p, author, task


async def snapshot():
    engine = create_async_engine(DSN)
    async with engine.connect() as c:
        tables = [r[0] for r in (await c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' AND tablename NOT LIKE 'capture_%' ORDER BY tablename"))).all()]
        result = {}
        for table in tables:
            rows = [dict(row) for row in (await c.execute(text(f'SELECT * FROM "{table}"'))).mappings()]
            if table == "daily_logs":
                for row in rows:
                    for key in ("capture_item_id", "record_kind", "capture_policy_version", "field_origin_snapshot"):
                        row.pop(key, None)
            result[table] = sorted(json.dumps(row, sort_keys=True, default=str) for row in rows)
    await engine.dispose()
    return result


async def concurrent_contract(p, author_id, task):
    engine = create_async_engine(DSN)
    session = async_sessionmaker(engine, expire_on_commit=False)
    data = CaptureCreate(project_id=p, client_record_id=uuid.uuid4().hex, occurrence_date=date(2026, 10, 1),
        items=[{"kind": "quantity_report", "description": "No-photo fill", "quantity": "80", "unit": "m3", "work_task_id": task}])

    async def create():
        async with session() as db:
            author = await db.get(User, author_id)
            result = await CaptureService.create(db, data, author)
            await db.commit()
            return result
    created = await asyncio.gather(create(), create())
    assert created[0]['id'] == created[1]['id']
    record = created[0]

    async def submit(request_id):
        async with session() as db:
            author = await db.get(User, author_id)
            try:
                result = await CaptureService.act(db, record['id'], CaptureAction(expected_version=1,
                    request_id=request_id, selected_item_ids=[record['items'][0]['id']]), author)
                await db.commit()
                return {"state": "accepted", "result": result}
            except ConflictException:
                await db.rollback()
                return {"state": "conflict"}
    outcomes = await asyncio.gather(submit(uuid.uuid4().hex), submit(uuid.uuid4().hex))
    assert sorted(o['state'] for o in outcomes) == ['accepted', 'conflict']
    async with session() as db:
        assert (await db.execute(select(func.count()).select_from(CaptureRequestReceipt))).scalar() == 1
        assert (await db.execute(select(func.count()).select_from(DailyLog).where(DailyLog.capture_item_id.isnot(None)))).scalar() == 1
        # Submission never adds an actual ledger quantity.
        assert (await db.execute(select(func.count()).select_from(ActualEntry))).scalar() == 1
        receipt = (await db.execute(select(CaptureRequestReceipt))).scalar_one()
        ids = receipt.request_id
    retry = await asyncio.gather(submit(ids), submit(ids))
    assert all(o['state'] == 'accepted' for o in retry)
    assert retry[0]['result'] == retry[1]['result']
    await engine.dispose()
    return {"concurrent_create": "same record", "different_submit_keys": "one accepted / one 409",
        "same_key_response_loss": "same durable receipt", "diaries_created": 1, "approved_quantity_unchanged": True}


if __name__ == "__main__":
    asyncio.run(prepare())
    config = Config("alembic.ini")
    command.upgrade(config, "047_project_time_viewer")
    fixture = asyncio.run(old_fixture())
    before = asyncio.run(snapshot())
    command.upgrade(config, "048_capture_records")
    assert before == asyncio.run(snapshot())
    command.downgrade(config, "047_project_time_viewer")
    assert before == asyncio.run(snapshot())
    command.upgrade(config, "048_capture_records")
    concurrency = asyncio.run(concurrent_contract(*fixture))
    try:
        command.downgrade(config, "047_project_time_viewer")
    except RuntimeError as exc:
        assert "禁止破坏性降级" in str(exc)
    else:
        raise AssertionError("Used capture schema cannot be dropped")
    receipt = {"database": TEST_DB, "port": 55439, "old_rows_equal": True, "clean_downgrade": "passed",
        "used_downgrade": "refused", "old_snapshot_sha256": hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(),
        "concurrency": concurrency, "business_database_modified": False}
    output = Path("../../output/upgrade/u03-pg.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt))
