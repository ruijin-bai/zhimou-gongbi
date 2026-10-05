"""Append new explicitly synthetic P6 date rows to the owned PG55439 fixture only."""
import asyncio
from datetime import date,datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
saved=json.loads(Path('../../.runtime/upgrade-ui.json').read_text(encoding='utf-8'))
assert saved['db_port']==55439 and re.fullmatch(r'upgrade_ui_[a-f0-9]{32}',saved['database'])
assert saved['project_id']=='d33dbc0f-0259-4e7a-ada5-b0a0160d6761'
url='postgresql+asyncpg://postgres@127.0.0.1:55439/'+saved['database']
os.environ.update(DATABASE_URL=url,ZHIMOU_JWT_SECRET=uuid.uuid4().hex,ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex,SEED_DEMO_DATA='false')
from sqlalchemy import select,text
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from app.models import Project
from app.models.p6 import P6Import,P6Task


async def main():
    engine=create_async_engine(url);nonce=uuid.uuid4().hex
    rows=[{'code':code,'type':kind,'actual':actual} for code,kind,actual in [
        ('FINISH-LATE','TT_FinMile','2026-10-04'),('START-LATE','TT_Mile','2026-10-04'),
        ('FINISH-EARLY','TT_FinMile','2026-10-01'),('FINISH-ON-DUE','TT_FinMile','2026-10-02'),
        ('FINISH-UNKNOWN','TT_FinMile',None),('FINISH-FUTURE','TT_FinMile','2026-10-06')]]
    source={'synthetic':True,'scope':'isolated calendar-day contract only','nonce':nonce,'rows':rows}
    source_text=json.dumps(source,sort_keys=True);sha=hashlib.sha256(source_text.encode()).hexdigest()
    root=Path('../..').resolve();output=root/'output'/'upgrade'/('u06-node-'+nonce);output.mkdir()
    (output/'synthetic-source.json').write_text(source_text,encoding='utf-8')
    async with async_sessionmaker(engine,expire_on_commit=False)() as db:
        project=await db.get(Project,saved['project_id']);assert project.code=='UPGRADE-ISOLATED'
        async def untouched():
            return {name: sorted(json.dumps(dict(row),sort_keys=True,default=str) for row in
                    (await db.execute(text(f'SELECT * FROM "{name}"'))).mappings())
                    for name in ['actual_entries','daily_logs','issues','weekly_reports','monthly_reports']}
        before=await untouched()
        plan=P6Import(project_id=project.id,file_name='explicit-synthetic-node-dates-'+nonce+'.json',sha256=sha,
            imported_at=datetime(2026,10,4,18),created_at=datetime(2026,10,4,18),data_date=date(2026,10,4),task_count=len(rows),
            network_metadata={'synthetic':True,'calendar_worktimes_not_decoded':True})
        db.add(plan);await db.flush();ids={}
        for index,row in enumerate(rows):
            start=row['type']=='TT_Mile';actual=date.fromisoformat(row['actual']) if row['actual'] else None
            fields={'task_type':row['type'],'act_start_date' if start else 'act_end_date':row['actual']}
            task=P6Task(project_id=project.id,import_id=plan.id,task_id=str(index),task_code='SYN-'+row['code'],
                task_name='隔离日历日节点 '+row['code'],baseline_start=date(2026,10,2) if start else None,
                baseline_end=None if start else date(2026,10,2),actual_start=actual if start else None,
                actual_end=None if start else actual,excluded=False,
                source_snapshot={'sha256':sha,'synthetic':True,'row':{'table_row_number':index+1,'field_names':list(fields),'fields':fields}})
            db.add(task);await db.flush();ids[row['code']]=str(task.id)
        await db.commit();assert before==await untouched()
        receipt={'database':saved['database'],'db_port':55439,'project_id':str(project.id),'import_id':str(plan.id),
                 'task_ids':ids,'source_sha256':sha,'synthetic':True,'model_calls':0,'business_database_modified':False,
                 'existing_fact_report_issue_sha256':hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest()}
        (output/'fixture.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
        Path('../../.runtime/upgrade-node-latest.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({'output':str(output),'fixture':receipt},ensure_ascii=False))
    await engine.dispose()


if __name__=='__main__':asyncio.run(main())
