"""Upgrade only the owned isolated upgrade_ui DB, keeping every old cell identical."""
import asyncio
import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
saved=json.loads((ROOT/'.runtime/upgrade-ui.json').read_text(encoding='utf-8'))
assert saved['db_port']==55439 and re.fullmatch(r'upgrade_ui_[a-f0-9]{32}',saved['database'])
DSN='postgresql+asyncpg://postgres@127.0.0.1:55439/'+saved['database']
os.environ.update(DATABASE_URL=DSN,ZHIMOU_JWT_SECRET=uuid.uuid4().hex,ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex,SEED_DEMO_DATA='false')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


async def snapshot():
    engine=create_async_engine(DSN)
    async with engine.connect() as db:
        head=await db.scalar(text('SELECT version_num FROM alembic_version'))
        names=list((await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' ORDER BY tablename"))).scalars())
        result={}
        for name in names:
            rows=[dict(row) for row in (await db.execute(text(f'SELECT * FROM "{name}"'))).mappings()]
            if name=='projects':
                for row in rows: row.pop('weekly_report_end_weekday',None)
            result[name]=sorted(json.dumps(row,sort_keys=True,default=str) for row in rows)
    await engine.dispose();return head,result


if __name__=='__main__':
    before_head,before=asyncio.run(snapshot());assert before_head=='055_automatic_scans'
    command.upgrade(Config('alembic.ini'),'056_report_calendar')
    after_head,after=asyncio.run(snapshot());assert after_head=='056_report_calendar' and before==after
    output=ROOT/'output/upgrade'/('ui-calendar-migration-'+uuid.uuid4().hex+'.json')
    result={'passed':True,'database':saved['database'],'port':55439,'before_head':before_head,'after_head':after_head,
        'all_old_columns_rows_preserved':True,'tables':len(before),'rows':sum(map(len,before.values())),
        'old_cells_sha256':hashlib.sha256(json.dumps(before,sort_keys=True).encode()).hexdigest(),'business_database_modified':False}
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps({'output':str(output),**result}))
