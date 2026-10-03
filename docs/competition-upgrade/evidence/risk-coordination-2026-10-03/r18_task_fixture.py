"""Add explicit task choices only to the new owned R17 synthetic target."""
from pathlib import Path
import os, json, asyncio
from datetime import datetime
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import NullPool
root = Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve()
repo = Path(__file__).resolve().parents[1]
assert root.parent == (repo / '.runtime').resolve() and root.name.startswith('mainline-pg-')
assert os.environ['ZHIMOU_TEST_SYNTHETIC_FIXTURES'] == '1'
assert os.environ['SEED_DEMO_DATA'] == os.environ['OUTBOX_DISPATCH_ENABLED'] == 'false'
token = root.name.rsplit('-', 1)[1]
url = make_url(os.environ['DATABASE_URL'])
assert url.host == '127.0.0.1' and url.username == url.database == 'm11_' + token
assert not (root / 'r18-fixture.json').exists()
fixture = json.loads((root / 'r17-fixture.json').read_text(encoding='utf-8'))
assert fixture['owned'] and fixture['synthetic'] and Path(fixture['owned_root']).resolve() == root
from app.config import settings
assert make_url(settings.DATABASE_URL) == url
from app.models.fact_ledger import WorkTask, SourceKind
from app.models.workpoint import Workpoint
async def main():
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            assert tuple((await conn.execute(text('SELECT current_database(),current_user'))).one()) == (url.database,url.username)
            assert (await conn.execute(text('SELECT version_num FROM alembic_version'))).scalars().all() == ['046_measure_decisions']
            assert await conn.scalar(text('SELECT count(*) FROM work_tasks')) == 1
            assert await conn.scalar(text('SELECT count(*) FROM issues')) == 0
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                task1 = await db.get(WorkTask, UUID(fixture['work_task']['id']))
                other_wp = Workpoint(project_id=task1.project_id, name='R18合成另一施工部位')
                db.add(other_wp); await db.flush()
                extra=[]
                for code, name, wp in [('R18-ALTERNATE','合成附属排水施工',task1.workpoint_id),('R18-OTHER','合成另一部位排水施工',other_wp.id)]:
                    row=WorkTask(project_id=task1.project_id, workpoint_id=wp, process_code=code, process_name=name,
                        metric_code='quantity', unit='m', target_quantity=Decimal('100'), source_kind=SourceKind.synthetic,
                        owner_id=task1.owner_id, created_by=task1.created_by, created_at=datetime(2026,9,1))
                    db.add(row); extra.append(row)
                await db.flush()
                fixture['r18'] = dict(task_code=task1.process_code, alternative_id=str(extra[0].id), alternative_code=extra[0].process_code,
                    alternative_name=extra[0].process_name, other_task_id=str(extra[1].id), other_workpoint_id=str(other_wp.id))
        (root / 'r18-fixture.json').write_text(json.dumps(fixture,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print('R18 explicit synthetic choices added:two same-workpoint tasks and one other-workpoint task')
    finally: await engine.dispose()
asyncio.run(main())
