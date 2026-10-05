"""Hard-pinned disposable PostgreSQL: migration preservation, pricing locks, frozen amounts."""
import asyncio
import hashlib
import json
import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TEST_DB = "upgrade_u05_price_" + uuid.uuid4().hex
DSN = "postgresql+asyncpg://postgres@127.0.0.1:55439/" + TEST_DB
os.environ.update(DATABASE_URL=DSN, ZHIMOU_JWT_SECRET=uuid.uuid4().hex, ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex, SEED_DEMO_DATA="false")
from alembic import command
from alembic.config import Config
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models import Project, User, Workpoint, WorkTask, DailyLog, ActualEntry, WeeklyReport
from app.models.task_pricing import TaskPricingVersion
from app.schemas.task_pricing import PriceVersionInput
from app.services.task_pricing_service import TaskPricingService
from app.services.fact_ledger_service import FactLedgerService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.core.exceptions import ConflictException


async def prepare():
    engine = create_async_engine("postgresql+asyncpg://postgres@127.0.0.1:55439/postgres", isolation_level="AUTOCOMMIT")
    async with engine.connect() as c:
        await c.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    await engine.dispose()


async def old_fixture():
    engine = create_async_engine(DSN)
    p, user, wp, task, log = [uuid.uuid4() for _ in range(5)]
    async with engine.begin() as c:
        await c.execute(Project.__table__.insert().values(id=p, name="Isolated U05", code="U05", timezone="Africa/Lagos", data_environment="legacy_unknown"))
        await c.execute(User.__table__.insert().values(id=user, username=user.hex, password_hash="unusable", full_name="Isolated", role="manager"))
        await c.execute(Workpoint.__table__.insert().values(id=wp, project_id=p, name="Isolated fill"))
        await c.execute(WorkTask.__table__.insert().values(id=task, project_id=p, workpoint_id=wp, process_code="FILL", unit="m3", unit_price=10, currency="USD"))
        await c.execute(DailyLog.__table__.insert().values(id=log, project_id=p, workpoint_id=wp, date=date(2026, 9, 1), created_by=user, status="submitted", quantity_done=80, quantity_unit="m3", source_kind="synthetic"))
        await c.execute(ActualEntry.__table__.insert().values(project_id=p, work_task_id=task, quantity=80, unit="m3", metric_code="quantity", unit_price=10, currency="USD", occurrence_date=date(2026, 9, 1), release_key="old", source_kind="synthetic", kind="original", released_by=user))
        await c.execute(WeeklyReport.__table__.insert().values(project_id=p, week_start=date(2026, 8, 31), week_end=date(2026, 9, 6), status="submitted", total_output_value=800, source_snapshot='{"old":"frozen"}'))
    await engine.dispose()
    return p, user, task


def canonical(value):
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    return str(value)


async def snapshot():
    engine = create_async_engine(DSN)
    async with engine.connect() as c:
        tables = [r[0] for r in (await c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' AND tablename NOT LIKE 'task_pric%' ORDER BY tablename"))).all()]
        result = {}
        for table in tables:
            rows = [dict(r) for r in (await c.execute(text(f'SELECT * FROM "{table}"'))).mappings()]
            if table == "actual_entries":
                for row in rows:
                    assert row.pop("amount_snapshot", None) is None
            result[table] = sorted(json.dumps(r, sort_keys=True, default=canonical) for r in rows)
    await engine.dispose()
    return result


def price_data(request_id=None, *, supersedes_id=None):
    return PriceVersionInput(request_id=request_id or uuid.uuid4().hex, effective_from=date(2026, 10, 1), effective_to=date(2026, 10, 31),
        supersedes_id=supersedes_id, note="isolated manual confirmation", components=[
            {"boq_code": "B1", "source_ref": "isolated!F5", "source_version": "1", "unit": "m3", "share": ".75", "rate": "10", "currency": "USD"},
            {"boq_code": "B2", "source_ref": "isolated!F6", "source_version": "1", "unit": "m3", "share": ".25", "rate": "12", "currency": "USD"}])


async def contracts(p, user, task_id):
    engine = create_async_engine(DSN)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async def create(data):
        async with session() as db:
            try:
                result = await TaskPricingService.create_version(db, str(task_id), data, str(user))
                await db.commit()
                return {"status": "accepted", "result": result}
            except ConflictException:
                await db.rollback()
                return {"status": "conflict"}
    outcomes = await asyncio.gather(create(price_data()), create(price_data()))
    assert sorted(r["status"] for r in outcomes) == ["accepted", "conflict"]
    v1 = next(r["result"] for r in outcomes if r["status"] == "accepted")
    repeat = price_data(supersedes_id=v1["id"])
    repeated = await asyncio.gather(create(repeat), create(repeat))
    assert all(r["status"] == "accepted" for r in repeated) and repeated[0]["result"]["id"] == repeated[1]["result"]["id"]
    async with session() as db:
        entry = await FactLedgerService.release_actual_entry(db, work_task_id=str(task_id), quantity=80,
            occurrence_date=date(2026, 10, 1), released_by=str(user), unit_price=10, currency="USD")
        assert entry.unit_price == Decimal("10.500000") and entry.amount_snapshot == Decimal("840.00")
        await db.commit()
        new = price_data(supersedes_id=repeated[0]["result"]["id"])
        new.components[0].rate = Decimal("11.123456")
        v3 = await TaskPricingService.create_version(db, str(task_id), new, str(user))
        await db.commit()
        await db.refresh(entry)
        assert entry.unit_price == Decimal("10.500000") and entry.pricing_basis["version_number"] == 2
        replay = await FactLedgerService.release_actual_entry(db, work_task_id=str(task_id), quantity=80,
            occurrence_date=date(2026, 10, 1), released_by=str(user), unit_price=10, currency="USD")
        assert replay.id == entry.id
        result = await FactLedgerService.correct_actual_entry(db, entry_id=str(entry.id), reason="isolated correction", corrected_by=str(user), new_quantity=81, propagate_reports=False)
        await db.commit()
        reversal = await db.get(ActualEntry, result["reversal_id"])
        assert reversal.amount_snapshot == Decimal("-840.00")
        stats = await LedgerStatisticsService.snapshot(db, work_task_id=str(task_id), start_date=date(2026, 10, 1))
        assert stats["total_amount"] == Decimal("850.50")
        assert (await db.get(ActualEntry, result["replacement_id"])).unit_price == Decimal("10.500000")
        assert await db.scalar(select(func.count()).select_from(TaskPricingVersion)) == 3
        await db.rollback()
    await engine.dispose()
    return {"different_requests": "one accepted / one 409", "same_request": "same immutable version",
        "price": "10.500000", "amount": "840.00", "after_correction": "850.50", "frozen_old_price": True}


if __name__ == "__main__":
    asyncio.run(prepare())
    config = Config("alembic.ini")
    command.upgrade(config, "048_capture_records")
    fixture = asyncio.run(old_fixture())
    before = asyncio.run(snapshot())
    command.upgrade(config, "049_task_pricing")
    assert before == asyncio.run(snapshot())
    command.downgrade(config, "048_capture_records")
    assert before == asyncio.run(snapshot())
    command.upgrade(config, "049_task_pricing")
    concurrency = asyncio.run(contracts(*fixture))
    try:
        command.downgrade(config, "048_capture_records")
    except RuntimeError as exc:
        assert "禁止破坏性降级" in str(exc)
    else:
        raise AssertionError("Used price versions cannot be dropped")
    receipt = {"database": TEST_DB, "port": 55439, "old_rows_equal": True, "clean_downgrade": "passed", "used_downgrade": "refused",
        "old_snapshot_sha256": hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(), "concurrency": concurrency, "business_database_modified": False}
    output = Path("../../output/upgrade/u05-pricing-pg.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt))
