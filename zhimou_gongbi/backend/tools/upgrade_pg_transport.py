"""New synthetic source and new dedicated PG55439 databases only; no demo seed."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import uuid
from datetime import date, datetime
from decimal import Decimal

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
RUN_ID = uuid.uuid4().hex
NAME = 'upgrade_transport_' + RUN_ID
BAD_NAME = 'upgrade_transport_rollback_' + RUN_ID
DSN = 'postgresql+asyncpg://postgres@127.0.0.1:55439/'
os.environ.update(DATABASE_URL=DSN+NAME, ZHIMOU_JWT_SECRET=uuid.uuid4().hex,
                  ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex, SEED_DEMO_DATA='false')
from alembic import command
from alembic.config import Config
import asyncpg
from sqlalchemy import create_engine
from app.database import Base
import app.models  # noqa: F401
import migrate_sqlite_to_pg as transport


def source_fixture(path):
    engine = create_engine('sqlite:///'+str(path))
    Base.metadata.create_all(engine)
    project, actor, point, task, log, record, item, old_price, new_price, old_run, new_run = [uuid.uuid4() for _ in range(11)]
    def insert(conn, table_name, **values):
        conn.execute(Base.metadata.tables[table_name].insert().values(**values))
    with engine.begin() as conn:
        conn.exec_driver_sql('PRAGMA defer_foreign_keys=ON')
        insert(conn,'projects',id=project,name='Explicit synthetic transport',code=RUN_ID,timezone='Africa/Lagos',data_environment='synthetic')
        insert(conn,'users',id=actor,username='synthetic-'+RUN_ID,password_hash='unusable',full_name='Synthetic operator',role='manager')
        insert(conn,'workpoints',id=point,project_id=project,name='Synthetic section')
        insert(conn,'work_tasks',id=task,project_id=project,workpoint_id=point,process_code='synthetic',unit='m3',source_kind='synthetic')
        for index in range(transport.EXPECTED_ANCHOR[0]):
            insert(conn,'daily_logs',id=log if index==0 else uuid.uuid4(),project_id=project,workpoint_id=point,work_task_id=task,
                   date=date(2026,10,1),created_by=actor,status='submitted',source_kind='synthetic',
                   capture_item_id=item if index==0 else None,
                   daily_output_value=Decimal('9369801.80') if index==0 else Decimal('0'),output_value_published_at=datetime(2026,10,2))
        insert(conn,'capture_records',id=record,project_id=project,created_by=actor,client_record_id=RUN_ID,
               status='accepted',raw_text='synthetic 80m3 without photo',input_channel='text',input_sha256='1'*64,
               creation_sha256='2'*64,occurrence_date=date(2026,10,1),timezone='Africa/Lagos',source_kind='synthetic')
        insert(conn,'capture_items',id=item,record_id=record,item_index=0,kind='quantity',state='accepted',work_task_id=task,
               workpoint_id=point,description='original synthetic item',quantity=Decimal('80.125'),unit='m3',daily_log_id=log,
               source_spans={'quantity':[10,16]},confirmation_snapshot={'original':True,'unknown':None})
        insert(conn,'capture_revisions',record_id=record,version=1,actor_id=actor,action='accept',snapshot={'item':str(item),'original':'原话'})
        insert(conn,'capture_request_receipts',record_id=record,request_id=RUN_ID,input_sha256='3'*64,result={'accepted':str(log)})
        # Child physically precedes parent in SQLite: no rewritten identifiers or history.
        for ident, parent, version in [(new_price,old_price,2),(old_price,None,1)]:
            insert(conn,'task_pricing_versions',id=ident,project_id=project,work_task_id=task,version_number=version,
                   request_id=str(ident),input_sha256='4'*64,effective_from=date(2026,10,version),supersedes_id=parent,
                   task_unit='m3',currency=None,effective_unit_price=Decimal('12.345678'),basis={'original':version},gaps=['currency'],
                   note='synthetic independent version',confirmed_by=actor)
        for ident,parent in [(new_run,old_run),(old_run,None)]:
            insert(conn,'ai_runs',id=ident,project_id=project,actor_id=actor,capability='capture_extract',request_id=str(ident),
                   request_sha256='5'*64,input_sha256='6'*64,input_snapshot={'synthetic':True},prompt_version='test-only',
                   prompt_sha256='7'*64,schema_version='test-only',state='succeeded',tokens_reserved=100,
                   calls_reserved=0,usage=None,output={'quantity':None},reused_run_id=parent)
        insert(conn,'ai_project_budgets',project_id=project,changed_by=actor,enabled=False)
    engine.dispose()
    return {'log':log,'item':item,'record':record,'old_price':old_price,'new_price':new_price,'old_run':old_run,'new_run':new_run}


async def create_database(name):
    conn = await asyncpg.connect(DSN.replace('postgresql+asyncpg','postgresql')+'postgres')
    try: await conn.execute(f'CREATE DATABASE "{name}"')
    finally: await conn.close()


async def verify(path, ids):
    kinds,pks=transport.load_column_kinds()
    src=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
    conn=await asyncpg.connect(DSN.replace('postgresql+asyncpg','postgresql')+NAME)
    await conn.set_type_codec('json',schema='pg_catalog',encoder=json.dumps,decoder=json.loads)
    counts={}
    try:
        for name in transport.TABLE_ORDER:
            cols=[row[1] for row in src.execute(f'PRAGMA table_info("{name}")')]
            converter=transport.row_converter(kinds,pks,name,cols)
            source=[converter(row) for row in src.execute(f'SELECT * FROM "{name}"')]
            target=[list(row) for row in await conn.fetch('SELECT '+','.join('"'+col+'"' for col in cols)+f' FROM "{name}"')]
            pk_indices=[cols.index(col) for col in pks[name]]
            def stable(rows): return {tuple(row[index] for index in pk_indices): row for row in rows}
            assert stable(source)==stable(target), name+' row/cell preservation'
            counts[name]=len(source)
        assert await conn.fetchval('SELECT capture_item_id FROM daily_logs WHERE id=$1',ids['log'])==ids['item']
        assert await conn.fetchval('SELECT daily_log_id FROM capture_items WHERE id=$1',ids['item'])==ids['log']
        assert await conn.fetchval('SELECT supersedes_id FROM task_pricing_versions WHERE id=$1',ids['new_price'])==ids['old_price']
        assert await conn.fetchval('SELECT reused_run_id FROM ai_runs WHERE id=$1',ids['new_run'])==ids['old_run']
        assert not await transport.verify_fk_integrity(conn)
    finally: src.close();await conn.close()
    return counts


def main():
    folder=Path(tempfile.gettempdir())/('transport-'+RUN_ID[:8]);folder.mkdir()
    source=folder/'synthetic.db';bad=folder/'synthetic-anchor-invalid.db'
    ids=source_fixture(source);original=hashlib.sha256(source.read_bytes()).hexdigest()
    config=Config(str(BACKEND/'alembic.ini'));config.set_main_option('script_location',str(BACKEND/'alembic'))
    asyncio.run(create_database(NAME));command.upgrade(config,'head')
    args=SimpleNamespace(sqlite=str(source),pg_dsn=DSN+NAME,dry_run=True)
    assert asyncio.run(transport.run(args))==0
    args.dry_run=False
    assert asyncio.run(transport.run(args))==0
    counts=asyncio.run(verify(source,ids))
    assert asyncio.run(transport.run(args))==3, 'populated target must be refused before writes'
    assert asyncio.run(verify(source,ids))==counts
    shutil.copyfile(source,bad)
    with sqlite3.connect(bad) as conn: conn.execute('UPDATE daily_logs SET daily_output_value=daily_output_value+1 WHERE id=?',(ids['log'].hex,))
    asyncio.run(create_database(BAD_NAME));os.environ['DATABASE_URL']=DSN+BAD_NAME
    # Alembic env reads current settings singleton, so set its URL explicitly for this new owned target.
    from app.config import settings
    settings.DATABASE_URL=DSN+BAD_NAME
    command.upgrade(config,'head')
    assert asyncio.run(transport.run(SimpleNamespace(sqlite=str(bad),pg_dsn=DSN+BAD_NAME,dry_run=False)))==2
    async def empty():
        conn=await asyncpg.connect(DSN.replace('postgresql+asyncpg','postgresql')+BAD_NAME)
        try:
            for table in transport.TABLE_ORDER: assert await conn.fetchval(f'SELECT COUNT(*) FROM "{table}"')==0, table
        finally: await conn.close()
    asyncio.run(empty())
    assert hashlib.sha256(source.read_bytes()).hexdigest()==original
    receipt={'check':'055 isolated synthetic SQLite transport','port':55439,'database':NAME,'rollback_database':BAD_NAME,
             'source':str(source),'source_sha256':original,'all_tables_original_cells':counts,'capture_bidirectional_links':'exact',
             'forward_price_and_ai_revisions':'exact','populated_target':'refused unchanged','anchor_mismatch':'full transaction rolled back',
             'source_read_only':'unchanged','business_database_modified':False,'model_calls':0}
    output=BACKEND.parents[1]/'output'/'upgrade'/('u18-transport-'+RUN_ID+'.json')
    output.write_text(json.dumps(receipt,indent=2),encoding='utf-8');print(json.dumps(receipt))


if __name__=='__main__': main()
