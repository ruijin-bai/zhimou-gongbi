"""051 migration and actual PostgreSQL locks; hard-pinned fresh test DB, no business writes."""
import asyncio
import json
import os
from pathlib import Path
import sys
import uuid
from datetime import date
from decimal import Decimal
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
NAME = 'upgrade_u06_progress_' + uuid.uuid4().hex
DSN = 'postgresql+asyncpg://postgres@127.0.0.1:55439/' + NAME
os.environ.update(DATABASE_URL=DSN, ZHIMOU_JWT_SECRET=uuid.uuid4().hex, ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex, SEED_DEMO_DATA='false')
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from alembic import command
from alembic.config import Config
from app.models import Project, User, Workpoint, WorkTask, DailyLog, WeeklyReport
from app.models.progress_basis import ProgressBasisVersion
from app.schemas.progress_basis import ProgressBasisInput
from app.services.progress_basis_service import ProgressBasisService
from app.services.progress_metrics_service import ProgressMetricsService
from app.services.fact_ledger_service import FactLedgerService
from app.core.exceptions import ConflictException


async def create_db():
    engine = create_async_engine('postgresql+asyncpg://postgres@127.0.0.1:55439/postgres', isolation_level='AUTOCOMMIT')
    async with engine.connect() as c:
        await c.execute(text(f'CREATE DATABASE "{NAME}"'))
    await engine.dispose()


async def fixture():
    engine = create_async_engine(DSN); session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        p = Project(name='Isolated U06', code=uuid.uuid4().hex, timezone='Africa/Lagos')
        u = User(username=uuid.uuid4().hex, full_name='Isolated', password_hash='unusable', role='manager')
        db.add_all([p, u]); await db.flush()
        wp = Workpoint(project_id=p.id, name='Isolated'); db.add(wp); await db.flush()
        t1 = WorkTask(project_id=p.id, workpoint_id=wp.id, process_code='T1', unit='m3', target_quantity=100, unit_price=10, currency='USD')
        t2 = WorkTask(project_id=p.id, workpoint_id=wp.id, process_code='T2', unit='m', target_quantity=50, unit_price=20, currency='USD')
        db.add_all([t1, t2]); await db.flush()
        db.add(DailyLog(project_id=p.id, workpoint_id=wp.id, created_by=u.id, date=date(2026, 10, 1), status='draft', source_kind='synthetic'))
        db.add(WeeklyReport(project_id=p.id, week_start=date(2026, 9, 28), week_end=date(2026, 10, 4), status='submitted', source_snapshot='{"old":"frozen"}', total_output_value=0))
        await db.commit(); result = tuple(str(o.id) for o in (p, u, t1, t2))
    await engine.dispose(); return result


async def snapshot():
    engine = create_async_engine(DSN)
    async with engine.connect() as c:
        tables = [r[0] for r in (await c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('alembic_version','progress_basis_versions','task_progress_weights','plan_quantity_points') ORDER BY tablename"))).all()]
        result = {t: sorted(json.dumps(dict(r), sort_keys=True, default=str) for r in (await c.execute(text(f'SELECT * FROM "{t}"'))).mappings()) for t in tables}
    await engine.dispose(); return result


def data(t1, t2):
    return ProgressBasisInput(request_id=uuid.uuid4().hex, scope_key='project', scope_name='Isolated scope', scope_kind='project',
        effective_from='2026-10-01', data_date='2026-10-04', baseline_ref='PB1', weight_method='manual_work_points', source_ref='isolated approved plan',
        tasks=[{'work_task_id': t1, 'unit': 'm3', 'target_quantity': '100', 'weight': '60', 'source_ref': 'PB1/T1',
            'plan_points': [{'point_date': '2026-10-04', 'cumulative_planned_quantity': '90', 'source_ref': 'PB1/T1/04'}]},
            {'work_task_id': t2, 'unit': 'm', 'target_quantity': '50', 'weight': '40', 'source_ref': 'PB1/T2',
            'plan_points': [{'point_date': '2026-10-04', 'cumulative_planned_quantity': '30', 'source_ref': 'PB1/T2/04'}]}])


async def contracts(p, u, t1, t2):
    engine = create_async_engine(DSN); session = async_sessionmaker(engine, expire_on_commit=False)
    async def create(value):
        async with session() as db:
            try:
                result = await ProgressBasisService.create(db, project_id=p, data=value, actor_id=u)
                await db.commit(); return {'status': 'accepted', 'result': result}
            except ConflictException:
                await db.rollback(); return {'status': 'conflict'}
    different = await asyncio.gather(create(data(t1, t2)), create(data(t1, t2)))
    assert sorted(v['status'] for v in different) == ['accepted', 'conflict']
    first = next(v['result'] for v in different if v['status'] == 'accepted')
    revised = data(t1, t2); revised.supersedes_id = uuid.UUID(first['id'])
    same = await asyncio.gather(create(revised), create(revised))
    assert same[0]['result']['id'] == same[1]['result']['id']
    async with session() as db:
        for task, quantity, day in ((t1, 80, date(2026, 10, 1)), (t2, 20, date(2026, 10, 3))):
            await FactLedgerService.release_actual_entry(db, work_task_id=task, quantity=quantity, occurrence_date=day, released_by=u, source_kind='real_capture')
        await db.commit()
        metrics = await ProgressMetricsService.compute(db, project_id=p, as_of=date(2026, 10, 4))
        assert Decimal(metrics['actual_percent']) == 64 and Decimal(metrics['planned_percent']) == 78 and Decimal(metrics['gap_pp']) == -14
        assert await db.scalar(select(func.count()).select_from(ProgressBasisVersion)) == 2
    await engine.dispose()
    return {'different_requests': 'one accepted / one conflict', 'same_request': 'same version', 'metrics': metrics}


if __name__ == '__main__':
    asyncio.run(create_db()); config = Config('alembic.ini'); command.upgrade(config, '050_historical_opening')
    ids = asyncio.run(fixture()); before = asyncio.run(snapshot())
    command.upgrade(config, '051_progress_basis'); assert before == asyncio.run(snapshot())
    command.downgrade(config, '050_historical_opening'); assert before == asyncio.run(snapshot())
    command.upgrade(config, '051_progress_basis'); result = asyncio.run(contracts(*ids))
    try:
        command.downgrade(config, '050_historical_opening')
    except RuntimeError as exc:
        assert '破坏性降级' in str(exc)
    else:
        raise AssertionError('Used progress versions cannot be dropped')
    receipt = {'database': NAME, 'port': 55439, 'migration_old_rows_equal': True, 'clean_downgrade': 'passed',
        'used_downgrade': 'refused', 'business_database_modified': False, **result}
    output = Path('../../output/upgrade/u06-progress-pg.json'); output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in receipt.items() if k != 'metrics'}))
