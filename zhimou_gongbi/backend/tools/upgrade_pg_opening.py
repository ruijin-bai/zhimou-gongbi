"""Hard-pinned isolated PostgreSQL only: 050 preservation, source import and net totals."""
import asyncio
import hashlib
import json
import os
import sys
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
NAME = 'upgrade_u05_opening_' + uuid.uuid4().hex
DSN = 'postgresql+asyncpg://postgres@127.0.0.1:55439/' + NAME
os.environ.update(DATABASE_URL=DSN, ZHIMOU_JWT_SECRET=uuid.uuid4().hex, ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex,
    SEED_DEMO_DATA='false', HISTORICAL_IMPORT_APPLY_ENABLED='true')
from alembic import command
from alembic.config import Config
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models import Project, User, Workpoint, WorkTask, DailyLog, ActualEntry
from app.models.historical_value import HistoricalImportBatch, HistoricalPeriodValue, OpeningBalance, OpeningTaskQuantity
from app.schemas.historical_value import HistoryStageInput, HistoryActivateInput
from app.services.value_workbook_parser import ValueWorkbookParser
from app.services.historical_value_service import HistoricalValueService
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.fact_ledger_service import FactLedgerService
from app.core.exceptions import ConflictException


async def prepare():
    engine = create_async_engine('postgresql+asyncpg://postgres@127.0.0.1:55439/postgres', isolation_level='AUTOCOMMIT')
    async with engine.connect() as c:
        await c.execute(text(f'CREATE DATABASE "{NAME}"'))
    await engine.dispose()


async def old_fixture():
    engine = create_async_engine(DSN)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        project = Project(name='Isolated original-source import', code=uuid.uuid4().hex, timezone='Africa/Lagos', data_environment='legacy_unknown')
        user = User(username=uuid.uuid4().hex, full_name='Isolated import operator', password_hash='unusable', role='manager')
        db.add_all([project, user]); await db.flush()
        point = Workpoint(project_id=project.id, name='Isolated mapping'); db.add(point); await db.flush()
        diary = DailyLog(project_id=project.id, workpoint_id=point.id, date=date(2026, 9, 1),
            created_by=user.id, status='draft', source_kind='synthetic')
        db.add(diary); await db.commit()
        result = (str(project.id), str(user.id), str(point.id))
    await engine.dispose()
    return result


async def snapshot():
    engine = create_async_engine(DSN)
    async with engine.connect() as c:
        tables = [r[0] for r in (await c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' AND tablename NOT LIKE 'historical_%' AND tablename NOT LIKE 'opening_%' ORDER BY tablename"))).all()]
        result = {t: sorted(json.dumps(dict(r), sort_keys=True, default=str) for r in (await c.execute(text(f'SELECT * FROM "{t}"'))).mappings()) for t in tables}
    await engine.dispose()
    return result


async def contracts(project_id, actor_id, point_id, preview):
    engine = create_async_engine(DSN)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    scopes = []
    async with factory() as db:
        for sheet in preview['sheets']:
            links = []
            for q in sheet['opening_preview']['quantity_items']:
                task = WorkTask(project_id=project_id, workpoint_id=point_id, process_code=q['source_key'],
                    process_name='Isolated source mapping ' + q['boq_code'], unit=q['unit'], unit_price=10, currency='USD', source_kind='real_capture')
                db.add(task); await db.flush()
                links.append({'source_key': q['source_key'], 'work_task_id': str(task.id)})
            scopes.append({'sheet': sheet['sheet'], 'scope_key': sheet['sheet'], 'currency': 'USD', 'task_links': links,
                'mismatch_resolution': 'use_source_cumulative', 'resolution_note': 'Isolated validation choice only: preserve source cumulative and all conflicting weekly amounts; currency USD is test mapping, final business review outstanding'})
        await db.commit()
    data = HistoryStageInput(request_id=uuid.uuid4().hex, source_sha256=preview['source_sha256'], scopes=scopes)
    async def stage():
        async with factory() as db:
            result = await HistoricalValueService.stage(db, project_id=project_id, data=data, preview=preview, actor_id=actor_id)
            await db.commit(); return result
    staged = await asyncio.gather(stage(), stage())
    assert staged[0]['id'] == staged[1]['id']
    assert not staged[0]['reconciliation']['activation_blockers']
    async def activate():
        async with factory() as db:
            result = await HistoricalValueService.activate(db, batch_id=staged[0]['id'], data=HistoryActivateInput(), actor_id=actor_id)
            await db.commit(); return result
    activated = await asyncio.gather(activate(), activate())
    assert activated[0]['id'] == activated[1]['id']
    async with factory() as db:
        assert await db.scalar(select(func.count()).select_from(HistoricalImportBatch)) == 1
        assert await db.scalar(select(func.count()).select_from(OpeningBalance)) == 2
        assert await db.scalar(select(func.count()).select_from(OpeningTaskQuantity)) == 28
        assert await db.scalar(select(func.count()).select_from(DailyLog)) == 1
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 0
        opening = await OpeningStatisticsService.snapshot(db, project_id=project_id, as_of=date(2026, 10, 2))
        assert opening['cumulative']['amounts'][0]['amount'] == '16209524.44'
        assert opening['annual']['amounts'][0]['amount'] == '15881986.02'
        task_id = scopes[0]['task_links'][0]['work_task_id']
        before_quantity = next(q for q in opening['quantity_totals'] if q['work_task_id'] == task_id)
        base_quantity = Decimal(before_quantity['cumulative_quantity'])
        await FactLedgerService.release_actual_entry(db, work_task_id=task_id, quantity=500, unit_price=10, currency='USD',
            occurrence_date=date(2026, 10, 1), released_by=actor_id, source_kind='real_capture')
        entry = await FactLedgerService.release_actual_entry(db, work_task_id=task_id, quantity=10, unit_price=10, currency='USD',
            occurrence_date=date(2026, 10, 3), released_by=actor_id, source_kind='real_capture')
        await db.commit()
        after = await OpeningStatisticsService.snapshot(db, project_id=project_id, as_of=date(2026, 10, 3))
        assert after['cumulative']['amounts'][0]['amount'] == '16209624.44' and after['annual']['amounts'][0]['amount'] == '15882086.02'
        assert len(after['overlap_entries']) == 1 and Decimal(next(q for q in after['quantity_totals'] if q['work_task_id'] == task_id)['cumulative_quantity']) == base_quantity + 10
        await FactLedgerService.correct_actual_entry(db, entry_id=str(entry.id), corrected_by=actor_id, reason='isolated net correction', new_quantity=8, propagate_reports=False)
        await db.commit()
        corrected = await OpeningStatisticsService.snapshot(db, project_id=project_id, as_of=date(2026, 10, 3))
        assert corrected['cumulative']['amounts'][0]['amount'] == '16209604.44'
        rows = (await db.execute(select(HistoricalPeriodValue.granularity).distinct())).scalars().all()
        assert set(rows) == {'year', 'month', 'week'}
        counts = {t.__tablename__: await db.scalar(select(func.count()).select_from(t)) for t in (HistoricalImportBatch, HistoricalPeriodValue, OpeningBalance, OpeningTaskQuantity)}
    await engine.dispose()
    return {'same_request_concurrency': 'one batch and two openings', 'counts': counts,
        'opening': opening, 'after_increment': after, 'after_correction': corrected,
        'currency': 'USD explicitly chosen for isolated test; business confirmation outstanding',
        'source_conflict_resolution': 'use source cumulative only in isolated test; original weekly source amounts retained'}


if __name__ == '__main__':
    source = Path(sys.argv[1])
    content = source.read_bytes(); digest = hashlib.sha256(content).hexdigest()
    preview = ValueWorkbookParser.preview(content, file_name=source.name)
    asyncio.run(prepare()); config = Config('alembic.ini')
    command.upgrade(config, '049_task_pricing'); fixture = asyncio.run(old_fixture()); before = asyncio.run(snapshot())
    command.upgrade(config, '050_historical_opening'); assert before == asyncio.run(snapshot())
    command.downgrade(config, '049_task_pricing'); assert before == asyncio.run(snapshot())
    command.upgrade(config, '050_historical_opening'); result = asyncio.run(contracts(*fixture, preview))
    try:
        command.downgrade(config, '049_task_pricing')
    except RuntimeError as exc:
        assert '破坏性降级' in str(exc)
    else:
        raise AssertionError('Used histories cannot be dropped')
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    receipt = {'database': NAME, 'port': 55439, 'source_sha256': digest, 'source_unchanged': True,
        'business_database_modified': False, 'migration_old_rows_equal': True, 'clean_downgrade': 'passed', 'used_downgrade': 'refused', **result}
    output = Path('../../output/upgrade/u05-opening-pg.json'); output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps({k: v for k, v in receipt.items() if k not in ('opening', 'after_increment', 'after_correction')}, ensure_ascii=True))
