"""055 preservation/rollback, real concurrent triggers/claims; isolated55439 only."""
import asyncio
import hashlib
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from upgrade_pg_capture import prepare, old_fixture, DSN, TEST_DB
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from alembic import command
from alembic.config import Config
from app.models import User
from app.models.p6 import P6Import, P6Task
from app.models.scan_run import ScanPolicy, ScanRun, ScanTrigger
from app.models.warning import Warning, WarningEvent, OutboxDelivery
from app.schemas.scan_run import ScanPolicyUpdate
from app.services.scan_run_service import ScanRunService
from app.services.scan_scheduler import execute


async def snapshot():
    engine = create_async_engine(DSN)
    async with engine.connect() as db:
        tables = (await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' AND tablename NOT LIKE 'scan_%' ORDER BY tablename"))).scalars()
        result = {table: sorted(json.dumps(dict(row), sort_keys=True, default=str) for row in
            (await db.execute(text(f'SELECT * FROM "{table}"'))).mappings()) for table in tables}
    await engine.dispose(); return result


async def verify(project, actor, task):
    engine = create_async_engine(DSN); factory = async_sessionmaker(engine, expire_on_commit=False)
    now = datetime(2026, 10, 5, 10)
    async with factory() as db:
        plan = P6Import(project_id=project, file_name='explicit-synthetic-scans.xer', sha256='e'*64,
            imported_at=now-timedelta(days=2), created_at=now-timedelta(days=2))
        db.add(plan); await db.flush()
        p6 = P6Task(project_id=project, import_id=plan.id, task_id='1', task_code='SYN-SCAN-1',
            task_name='合成浮时作业', total_float_hours=4, excluded=False)
        db.add(p6); await db.flush()
        await ScanRunService.update_policy(db, project, ScanPolicyUpdate(expected_version=0, enabled=True,
            import_id=plan.id, plan_valid_until=date(2027, 1, 1), owner_id=actor), await db.get(User, actor))
        await db.commit()
    before = await snapshot()
    async def event(event_id, kind):
        async with factory() as db:
            row = await ScanRunService.event(db, project, event_id, kind, now); await db.commit(); return str(row.id)
    ids = await asyncio.gather(event('actual:same', 'actual_published'), event('actual:same', 'actual_published'),
        event('basis:second', 'plan_confirmed'))
    assert len(set(ids)) == 1
    claims = await asyncio.gather(execute(ids[0], factory, now+timedelta(seconds=60)), execute(ids[0], factory, now+timedelta(seconds=60)))
    assert sorted(claims) == [False, True]
    async with factory() as db:
        first = await db.get(ScanRun, ids[0]); assert first.state == 'succeeded', first.error_code
        assert set(first.input_snapshot['trigger_ids']) == {'actual:same', 'basis:second'}
        assert first.input_snapshot['cutoff_mode'] == 'strict'
        assert await db.scalar(select(func.count()).select_from(ScanTrigger)) == 2
        warning = (await db.execute(select(Warning))).scalar_one()
        immutable = (warning.id, warning.detail, warning.evidence_refs, warning.fact_cutoff, warning.version)
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 1
        second = await ScanRunService.event(db, project, 'actual:later', 'actual_published', now+timedelta(minutes=2))
        await db.commit(); second_id = second.id
    await execute(second_id, factory, now+timedelta(minutes=3))
    async with factory() as db:
        warning = (await db.execute(select(Warning))).scalar_one()
        assert (warning.id, warning.detail, warning.evidence_refs, warning.fact_cutoff, warning.version) == immutable
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 1
        assert await db.scalar(select(func.count()).select_from(WarningEvent)) == 2
        assert (await db.get(ScanRun, second_id)).result['continued'] == 1
        first_result = (await db.get(ScanRun, ids[0])).result
        second_result = (await db.get(ScanRun, second_id)).result
        assert first_result['evaluation_schema'] == second_result['evaluation_schema'] == 'scan-conditions-v1'
        assert first_result['conditions'] == second_result['conditions'] and first_result['conditions']
    after = await snapshot()
    for table in before:
        if table not in ('warnings', 'warning_events', 'outbox_deliveries', 'project_source_mappings'):
            assert before[table] == after[table], table
    await engine.dispose()
    return {'database': TEST_DB, 'port': 55439, 'concurrent_events': 'one run/two retained triggers',
        'concurrent_claims': 'one worker', 'continuous_violation': 'one immutable warning/two snapshot events/one outbox',
        'old_fact_report_rows': 'identical', 'frozen_condition_rows':len(first_result['conditions']),
        'condition_sha256':hashlib.sha256(json.dumps(first_result['conditions'],sort_keys=True).encode()).hexdigest(),
        'business_database_modified': False}


if __name__ == '__main__':
    out = Path(__file__).resolve().parents[3] / 'output/upgrade' / f'u09b-scans-pg-{TEST_DB}.json'
    if out.exists(): raise FileExistsError('Preserve existing scan acceptance receipt')
    asyncio.run(prepare()); config = Config('alembic.ini'); command.upgrade(config, '054_image_clues')
    fixture = asyncio.run(old_fixture()); before = asyncio.run(snapshot())
    command.upgrade(config, '055_automatic_scans'); assert asyncio.run(snapshot()) == before
    command.downgrade(config, '054_image_clues'); assert asyncio.run(snapshot()) == before
    command.upgrade(config, '055_automatic_scans'); result = asyncio.run(verify(*fixture))
    try: command.downgrade(config, '054_image_clues')
    except RuntimeError as exc: assert '扫描记录已使用' in str(exc)
    else: raise AssertionError('used scan audit cannot be dropped')
    async def head():
        engine = create_async_engine(DSN)
        async with engine.connect() as db: value = await db.scalar(text('SELECT version_num FROM alembic_version'))
        await engine.dispose(); return value
    assert asyncio.run(head()) == '055_automatic_scans'
    result.update(old_rows_identical=True, empty_downgrade='passed', used_downgrade='refused', schema_after_refusal='055_automatic_scans')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8'); print(json.dumps(result, ensure_ascii=False))
