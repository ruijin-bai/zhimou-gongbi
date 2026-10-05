"""Add explicit synthetic P6 context to the owned isolated UI DB. No business migration/seed."""
import asyncio
import hashlib
import json
import os
import re
import sys
import uuid
from datetime import date,datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
saved=json.loads(Path('../../.runtime/upgrade-ui.json').read_text(encoding='utf-8'))
assert saved['db_port']==55439 and re.fullmatch(r'upgrade_ui_[a-f0-9]{32}',saved['database'])
url='postgresql+asyncpg://postgres@127.0.0.1:55439/'+saved['database']
os.environ.update(DATABASE_URL=url,ZHIMOU_JWT_SECRET=uuid.uuid4().hex,ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex,
    SEED_DEMO_DATA='false',AI_PROVIDER='unconfigured',AI_API_KEY='',ZHIMOU_AI_API_KEY='')
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from app.models import Project,WorkTask
from app.models.p6 import P6Import,P6Task,P6SourceRelation,P6SourceCalendar
from app.models.fact_ledger import ActualEntry,TaskPlanMapping
from app.models.report import WeeklyReport
OLD=datetime(2026,9,1,8)
SHA=hashlib.sha256(b'explicit synthetic management P6 V1 fixture; not an actual project file').hexdigest()

async def main():
    engine=create_async_engine(url)
    async with async_sessionmaker(engine,expire_on_commit=False)() as db:
        project=await db.get(Project,saved['project_id']);task=await db.get(WorkTask,saved['task_id'])
        assert project.code=='UPGRADE-ISOLATED' and task.source_kind.value=='synthetic'
        before={kind:await db.scalar(select(func.count()).select_from(model)) for kind,model in [('actuals',ActualEntry),('reports',WeeklyReport)]}
        plan=(await db.execute(select(P6Import).where(P6Import.project_id==project.id,P6Import.sha256==SHA))).scalar_one_or_none()
        if not plan:
            plan=P6Import(project_id=project.id,file_name='synthetic-management-v1.xer',sha256=SHA,data_date=OLD.date(),
                imported_at=OLD,created_at=OLD,updated_at=OLD,task_count=2,has_calendar_data=True,has_relation_data=True,has_float_data=True,
                network_metadata={'synthetic':True,'calendar_worktimes_not_decoded':True})
            later=P6Import(project_id=project.id,file_name='synthetic-management-v2.xer',sha256=hashlib.sha256(b'explicit synthetic management V2').hexdigest(),
                imported_at=datetime(2026,10,5),task_count=1)
            db.add_all([plan,later]);await db.flush()
            a=P6Task(project_id=project.id,import_id=plan.id,task_id='1',task_code='SYN-A',task_name='隔离旧版填筑作业',
                planned_start=OLD.date(),planned_end=date(2026,10,2),baseline_end=date(2026,9,30),target_end=date(2026,10,2),
                calendar_id='c',total_float_hours=4,is_critical=True,excluded=False,
                source_snapshot={'sha256':SHA,'synthetic':True,'row':{'table_row_number':1,'field_names':['task_type'],'fields':{'task_type':'TT_Task'}}})
            b=P6Task(project_id=project.id,import_id=plan.id,task_id='2',task_code='SYN-MILE',task_name='隔离旧版交接节点',calendar_id='c',excluded=False,
                source_snapshot={'sha256':SHA,'synthetic':True,'row':{'table_row_number':2,'field_names':['task_type'],'fields':{'task_type':'TT_FinMile'}}})
            newer=P6Task(project_id=project.id,import_id=later.id,task_id='1',task_code='SYN-A',task_name='隔离新版同编号',excluded=False)
            db.add_all([a,b,newer]);await db.flush()
            db.add(TaskPlanMapping(project_id=project.id,import_id=plan.id,p6_task_id=a.id,work_task_id=task.id,allocation_ratio=1,
                confirmed_by=saved['users']['manager'],confirmed_at=OLD))
            db.add(P6SourceRelation(project_id=project.id,import_id=plan.id,source_row_number=1,predecessor_task_id=a.id,successor_task_id=b.id,
                predecessor_source_id='1',successor_source_id='2',relation_type='FS',relation_type_raw='PR_FS',lag_hours=0,lag_raw='0',parse_status='resolved',reasons=[],raw_fields={'synthetic':True}))
            db.add(P6SourceCalendar(project_id=project.id,import_id=plan.id,source_row_number=1,source_calendar_id='c',name='隔离原文日历',
                day_hours=12,parse_status='raw_only',reasons=['calendar_worktimes_not_decoded'],raw_fields={'synthetic':True},calendar_data_raw='synthetic exception=off'))
            await db.commit()
        else: a=(await db.execute(select(P6Task).where(P6Task.import_id==plan.id,P6Task.task_id=='1'))).scalar_one()
        after={kind:await db.scalar(select(func.count()).select_from(model)) for kind,model in [('actuals',ActualEntry),('reports',WeeklyReport)]}
        assert before==after
        receipt=dict(database=saved['database'],db_port=55439,project_id=str(project.id),import_id=str(plan.id),p6_task_id=str(a.id),
            source_sha256=SHA,before=before,after=after,synthetic=True,business_database_modified=False)
        Path('../../.runtime/upgrade-management-p6.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(receipt,ensure_ascii=False))
    await engine.dispose()
if __name__=='__main__':asyncio.run(main())
