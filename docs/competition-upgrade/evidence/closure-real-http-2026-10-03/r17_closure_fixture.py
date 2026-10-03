"""Extend only the unique owned C04 synthetic fixture, before its HTTP starts."""
from pathlib import Path
import asyncio, json, os, sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from sqlalchemy.engine import make_url
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool

repo = Path(__file__).resolve().parents[1]
root = Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve()
assert root.parent == (repo / '.runtime').resolve() and root.name.startswith('mainline-pg-')
assert os.environ['ZHIMOU_TEST_SYNTHETIC_FIXTURES'] == '1'
assert os.environ['SEED_DEMO_DATA'] == os.environ['OUTBOX_DISPATCH_ENABLED'] == 'false'
token = root.name.rsplit('-', 1)[1]
url = make_url(os.environ['DATABASE_URL'])
assert url.host == '127.0.0.1' and url.username == url.database == 'm11_' + token
assert not (root / 'r17-fixture.json').exists()
fixture = json.loads((root / 'integration-fixture.json').read_text(encoding='utf-8'))
assert fixture['owned'] and fixture['synthetic'] and Path(fixture['owned_root']).resolve() == root
from app.config import settings
assert make_url(settings.DATABASE_URL) == url
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.fact_ledger import ActualEntry, SourceKind
from app.models.warning import Warning, WarningStatus, WarningSeverity

async def main():
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            assert tuple((await connection.execute(text('SELECT current_database(), current_user'))).one()) == (url.database, url.username)
            assert (await connection.execute(text('SELECT version_num FROM alembic_version'))).scalars().all() == ['046_measure_decisions']
            for name in ['issues', 'warnings', 'daily_logs']:
                assert not await connection.scalar(text('SELECT EXISTS (SELECT 1 FROM ' + name + ' LIMIT 1)'))
            async with AsyncSession(bind=connection, expire_on_commit=False) as db:
                from uuid import UUID
                uid = lambda raw: UUID(raw)
                project, task, wp = [uid(fixture[k]['id']) for k in ['project', 'work_task', 'workpoint']]
                actor = uid(fixture['accounts']['manager']['id'])
                log = DailyLog(project_id=project, workpoint_id=wp, work_task_id=task,
                    date=date(2026, 9, 2), created_by=uid(fixture['accounts']['owner']['id']),
                    status=DailyLogStatus.submitted, revision_number=4, source_kind='synthetic',
                    construction_part='合成接口验收部位', process='合成日报当前修订4', completion='本正文为当前修订，不冒充发布修订3',
                    created_at=datetime(2026, 9, 2), updated_at=datetime(2026, 9, 4),
                    approved_by=actor, approved_at=datetime(2026, 9, 3),
                    output_value_published_at=datetime(2026, 9, 3), output_value_published_by=actor)
                db.add(log); await db.flush()
                db.add(DailyLogImage(daily_log_id=log.id, image_id=uid(fixture['evidence']['discovery']['id'])))
                baseline = await db.get(ActualEntry, uid(fixture['ledger']['baseline_id']))
                assert baseline.project_id == project and baseline.work_task_id == task and baseline.source_kind == SourceKind.synthetic
                baseline.quantity = Decimal('7.25')
                baseline.source_log_id = log.id; baseline.source_revision = 3
                baseline.evidence_image_ids = json.dumps([fixture['evidence']['discovery']['id']])
                for index in range(51):
                    db.add(ActualEntry(project_id=project, work_task_id=task, metric_code='quantity', quantity=Decimal('.25'), unit='m',
                        occurrence_date=date(2026, 9, 2), released_at=datetime(2026, 9, 3) + timedelta(minutes=index + 1), released_by=actor,
                        release_key='r17-' + token + '-' + str(index), source_kind=SourceKind.synthetic,
                        source_log_id=log.id, source_revision=3, evidence_image_ids=json.dumps([fixture['evidence']['discovery']['id']])))
                warnings = []
                for index, sufficient in enumerate([True, False]):
                    warning = Warning(project_id=project, rule_code='P6_TASK_OVERDUE', rule_version='synthetic-r17',
                        plan_version=fixture['import_id'], as_of=datetime(2026, 10, 1), fact_cutoff=datetime(2026, 10, 1, 23, 59, 59, 123456),
                        subject_type='p6_task', subject_id=fixture['p6_task']['id'], subject_label=fixture['p6_task']['name'],
                        title=['R17合成节点跟进', 'R17合成缺证跟进'][index], detail='仅合成实际接口验收，不是规则实际命中或现场判断',
                        severity=WarningSeverity.warning, evidence_sufficient=sufficient, dedup_key='r17-' + token + '-' + str(index),
                        status=WarningStatus.open, owner_id=uid(fixture['accounts']['owner']['id']), owner_name='合成责任人',
                        evidence_refs=json.dumps(dict(import_id=fixture['import_id'], p6_task_id=fixture['p6_task']['id'], workpoint_id=str(wp),
                            risk_context=dict(import_id=fixture['import_id'], p6_task_id=fixture['p6_task']['id'], as_of='2026-10-01', fact_cutoff='2026-10-01T23:59:59.123456Z'))),
                        created_at=datetime(2026, 10, 1), updated_at=datetime(2026, 10, 1))
                    db.add(warning); warnings.append(warning)
                await db.flush()
                fixture['r17'] = dict(log_id=str(log.id), warning_id=str(warnings[0].id), insufficient_warning_id=str(warnings[1].id),
                    source_rows=52, source_revision=3, current_revision=4, baseline_net='20', fact_cutoff='2026-10-01T23:59:59.123456Z')
        (root / 'r17-fixture.json').write_text(json.dumps(fixture, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print('R17 owned synthetic sources prepared;52 baseline rows,20m;no decisions/issues created')
    finally:
        await engine.dispose()

asyncio.run(main())
