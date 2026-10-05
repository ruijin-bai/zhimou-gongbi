"""Owned isolated UI scan sources and trigger injection; no business files or actuals."""
import asyncio
import json
import os
import re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from uuid import uuid4
from datetime import timedelta
saved = json.loads(Path('../../.runtime/upgrade-ui.json').read_text(encoding='utf-8'))
assert saved['db_port'] == 55439 and re.fullmatch(r'upgrade_ui_[a-f0-9]{32}', saved['database'])
os.environ.update(DATABASE_URL='postgresql+asyncpg://postgres@127.0.0.1:55439/'+saved['database'],
    ZHIMOU_JWT_SECRET=uuid4().hex, ZHIMOU_ENCRYPTION_KEY=uuid4().hex, SEED_DEMO_DATA='false')
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models import User, UserRole, UserProjectLink
from app.models.p6 import P6Import, P6Task
from app.models.scan_run import ScanRun
from app.services.scan_run_service import ScanRunService
from app.services.scan_scheduler import execute
from app.core.time_utils import utcnow_naive
from app.core.security import hash_password


async def run(kind):
    engine = create_async_engine(os.environ['DATABASE_URL']); factory = async_sessionmaker(engine, expire_on_commit=False)
    path = Path('../../.runtime/upgrade-scan-fixture.json')
    async with factory() as db:
        assert await db.scalar(text('SELECT code FROM projects WHERE id=:id'), {'id':saved['project_id']}) == 'UPGRADE-ISOLATED'
        if kind == 'prepare':
            admin = await db.scalar(select(User).where(User.username == 'upgrade-admin'))
            if not admin:
                admin = User(username='upgrade-admin', full_name='Isolated admin', role=UserRole.admin, password_hash=hash_password('isolated-test-only'))
                db.add(admin); await db.flush(); db.add(UserProjectLink(user_id=admin.id, project_id=saved['project_id']))
            now = utcnow_naive()
            file_name = 'synthetic-scan-' + uuid4().hex[:8] + '.xer'
            plan = P6Import(project_id=saved['project_id'], file_name=file_name, sha256=uuid4().hex*2, imported_at=now-timedelta(days=1))
            db.add(plan); await db.flush()
            task = P6Task(project_id=saved['project_id'], import_id=plan.id, task_id='synthetic-scan-1', task_code='SYN-SCAN-FLOAT',
                task_name='合成扫描浮时作业', total_float_hours=4, excluded=False)
            db.add(task); await db.flush()
            output = {'database':saved['database'], 'port':55439, 'project_id':saved['project_id'], 'plan_id':str(plan.id), 'file_name':file_name,
                'p6_task_id':str(task.id), 'admin_id':str(admin.id), 'fixture':'explicit synthetic plan/task; no actual facts/reports'}
            await db.commit()
            if path.exists():
                previous=json.loads(path.read_text(encoding='utf-8'))
                archive=path.with_name('upgrade-scan-fixture-'+previous['plan_id']+'.json')
                if not archive.exists(): archive.write_text(path.read_text(encoding='utf-8'),encoding='utf-8')
            path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
        elif kind == 'event':
            now = utcnow_naive()-timedelta(seconds=65); stamp=uuid4().hex
            first = await ScanRunService.event(db, saved['project_id'], 'synthetic-plan:'+stamp, 'plan_confirmed', now)
            second = await ScanRunService.event(db, saved['project_id'], 'synthetic-actual:'+stamp, 'actual_published', now+timedelta(seconds=1))
            assert first and str(first.id) == str(second.id)
            await db.commit(); output={'run_id':str(first.id), 'events':['synthetic-plan:'+stamp, 'synthetic-actual:'+stamp], 'synthetic':True}
        elif kind == 'failed':
            row=await ScanRunService.event(db, saved['project_id'], 'synthetic-unavailable-rule:'+uuid4().hex, 'plan_confirmed', utcnow_naive()-timedelta(minutes=5))
            assert row
            # Explicit synthetic unsupported old rule engine: real worker refuses instead of silently rejudging.
            row.rule_version='synthetic-unavailable-rule-engine'; await db.commit()
            for _ in range(3):
                await db.refresh(row)
                await execute(row.id, factory, row.next_attempt_at)
            await db.refresh(row); assert row.state=='failed' and row.attempts==3
            output={'run_id':str(row.id), 'attempts':row.attempts, 'state':row.state, 'synthetic_rule_unavailable':True}
        elif kind == 'interrupted':
            output=json.loads(path.read_text(encoding='utf-8')); row=await ScanRunService.event(db, saved['project_id'], 'synthetic-restart:'+uuid4().hex, 'plan_confirmed', utcnow_naive()-timedelta(minutes=5))
            assert row
            row.state='running'; row.attempts=1; row.started_at=utcnow_naive()-timedelta(minutes=3); row.fact_cutoff=row.started_at
            await db.commit(); output={'run_id':str(row.id), 'synthetic_interruption':True}
        else: raise ValueError('unsupported fixture action')
    await engine.dispose(); print(json.dumps(output,ensure_ascii=False))


if __name__ == '__main__':
    import sys
    asyncio.run(run(sys.argv[1] if len(sys.argv)>1 else 'prepare'))
