"""Explicit migrate ONLY the owned isolated UI DB, preserving all pre-existing row values."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import uuid
saved=json.loads(Path('../../.runtime/upgrade-ui.json').read_text(encoding='utf-8'))
assert saved['db_port']==55439 and re.fullmatch(r'upgrade_ui_[a-f0-9]{32}',saved['database'])
url='postgresql+asyncpg://postgres@127.0.0.1:55439/'+saved['database']
os.environ.update(DATABASE_URL=url,ZHIMOU_JWT_SECRET=uuid.uuid4().hex,ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex,SEED_DEMO_DATA='false',AI_PROVIDER='unconfigured',AI_API_KEY='',ZHIMOU_AI_API_KEY='')
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from alembic.config import Config
from alembic import command

async def read(schema=None):
    engine=create_async_engine(url)
    async with engine.connect() as db:
        assert await db.scalar(text("SELECT code FROM projects WHERE id=:id"),{'id':uuid.UUID(saved['project_id'])})=='UPGRADE-ISOLATED'
        columns=(await db.execute(text("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public' AND table_name<>'alembic_version' ORDER BY table_name,ordinal_position"))).all()
        shapes={}
        for table,column in columns:shapes.setdefault(table,[]).append(column)
        result={}
        for table,names in (schema or shapes).items():
            sql='SELECT '+','.join('"'+name+'"' for name in names)+' FROM "'+table+'"'
            rows=sorted(json.dumps(dict(row),sort_keys=True,default=str) for row in (await db.execute(text(sql))).mappings())
            result[table]={'rows':len(rows),'sha256':hashlib.sha256(json.dumps(rows).encode()).hexdigest()}
        head=await db.scalar(text('SELECT version_num FROM alembic_version'))
    await engine.dispose()
    return shapes,result,head

if __name__=='__main__':
    shapes,before,old=asyncio.run(read());command.upgrade(Config('alembic.ini'),'head');_,after,new=asyncio.run(read(shapes))
    assert before==after
    receipt=dict(database=saved['database'],port=55439,from_revision=old,to_revision=new,pre_existing_rows_identical=True,before=before,after=after,business_database_modified=False)
    out=Path('../../output/upgrade/ui-schema-'+new+'.json');out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(receipt,indent=2),encoding='utf-8');print(json.dumps({k:v for k,v in receipt.items() if k not in ('before','after')}))
