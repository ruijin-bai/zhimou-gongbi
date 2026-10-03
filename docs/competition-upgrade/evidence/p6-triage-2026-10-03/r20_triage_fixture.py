"""Declared P6 priority fields in a fresh owned synthetic046 target only."""
from pathlib import Path
import os,json,asyncio
from datetime import date
from decimal import Decimal
from uuid import UUID
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine,AsyncSession
from sqlalchemy.pool import NullPool
root=Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve();repo=Path(__file__).resolve().parents[1]
assert root.parent==(repo/'.runtime').resolve() and root.name.startswith('mainline-pg-')
assert os.environ['ZHIMOU_TEST_SYNTHETIC_FIXTURES']=='1' and os.environ['SEED_DEMO_DATA']==os.environ['OUTBOX_DISPATCH_ENABLED']=='false'
token=root.name.rsplit('-',1)[1];url=make_url(os.environ['DATABASE_URL'])
assert url.host=='127.0.0.1' and url.username==url.database=='m11_'+token
assert not(root/'r20-fixture.json').exists()
fixture=json.loads((root/'r18-fixture.json').read_text(encoding='utf-8'));assert fixture['owned'] and fixture['synthetic'] and Path(fixture['owned_root']).resolve()==root
from app.config import settings
from app.models.p6 import P6Task,P6Import
assert make_url(settings.DATABASE_URL)==url
async def main():
 engine=create_async_engine(url,poolclass=NullPool)
 try:
  async with engine.begin() as conn:
   assert tuple((await conn.execute(text('SELECT current_database(),current_user'))).one())==(url.database,url.username)
   assert(await conn.execute(text('SELECT version_num FROM alembic_version'))).scalars().all()==['046_measure_decisions']
   assert await conn.scalar(text('SELECT count(*) FROM p6_tasks'))==1 and await conn.scalar(text('SELECT count(*) FROM issues'))==0
   async with AsyncSession(bind=conn,expire_on_commit=False) as db:
    original=await db.get(P6Task,UUID(fixture['p6_task']['id']));assert str(original.project_id)==fixture['project']['id'] and str(original.import_id)==fixture['import_id']
    original.is_critical=True;original.total_float_hours=Decimal('0');original.planned_end=date(2026,9,28)
    original.source_snapshot={**original.source_snapshot,'synthetic_triage_fields':{'critical':'Y','total_float_hr_cnt':'0','planned_finish':'2026-09-28'}}
    added=[]
    for code,name,excluded,critical in [('R20-B','合成未确认任务映射',False,False),('R20-X','合成已排除作业',True,True)]:
     row=P6Task(project_id=original.project_id,import_id=original.import_id,task_id=code,task_code=code,task_name=name,wbs_path='合成优先核查',planned_start=date(2026,9,1),planned_end=date(2026,9,29),planned_quantity=Decimal('100'),quantity_unit='m',workpoint_id=original.workpoint_id,is_critical=critical,total_float_hours=Decimal('24'),source_snapshot={'synthetic':True,'synthetic_triage_fields':{'critical':'Y' if critical else 'N','total_float_hr_cnt':'24'}},excluded=excluded,created_at=original.created_at)
     db.add(row);added.append(row)
    plan=await db.get(P6Import,original.import_id);plan.task_count=3
    await db.flush()
    fixture['r20']=dict(critical_id=str(original.id),critical_code=original.task_code,unmapped_id=str(added[0].id),unmapped_code=added[0].task_code,excluded_id=str(added[1].id),excluded_code=added[1].task_code,all_declared_synthetic=True)
  (root/'r20-fixture.json').write_text(json.dumps(fixture,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
  print('R20 three P6 rows with declared synthetic critical/float/overdue/unmapped/excluded evidence')
 finally:await engine.dispose()
asyncio.run(main())
