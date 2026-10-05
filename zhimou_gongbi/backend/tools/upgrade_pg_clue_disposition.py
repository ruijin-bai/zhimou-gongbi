"""053 append-column preservation, true same-key concurrency and protected rollback in pinned isolated PG."""
import asyncio
import json
from pathlib import Path
from uuid import uuid4
from datetime import date
from upgrade_pg_capture import prepare,old_fixture,DSN,TEST_DB
from sqlalchemy import text,select,func
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from alembic import command
from alembic.config import Config
from app.models import User,DailyLog,ActualEntry,WeeklyReport
from app.models.capture_record import CaptureRecord,CaptureItem,CaptureRevision
from app.schemas.capture_record import CaptureClueReject
from app.services.capture_clue_service import CaptureClueService
from app.core.exceptions import ConflictException

async def old_capture(project,author):
    engine=create_async_engine(DSN)
    record,item,revision=[uuid4() for _ in range(3)]
    async with engine.begin() as db:
        await db.execute(CaptureRecord.__table__.insert().values(id=record,project_id=project,created_by=author,client_record_id=uuid4().hex,
            version=2,status='accepted',raw_text='isolated original human text',input_channel='text',input_sha256='a'*64,creation_sha256='b'*64,
            occurrence_date=date(2026,10,1),timezone='Africa/Lagos',source_kind='synthetic'))
        await db.execute(CaptureItem.__table__.insert().values(id=item,record_id=record,item_index=0,kind='safety_clue',state='pending_clue',
            description='isolated pending human clue',confirmation_snapshot={'original':'unchanged'}))
        await db.execute(CaptureRevision.__table__.insert().values(id=revision,record_id=record,version=2,actor_id=author,action='submit',
            snapshot={'frozen':'old accepted revision unchanged'}))
    await engine.dispose()
    return str(record),str(item)

async def snapshot():
    engine=create_async_engine(DSN)
    async with engine.connect() as db:
        tables=(await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' ORDER BY tablename"))).scalars().all()
        result={}
        for table in tables:
            rows=[dict(row) for row in (await db.execute(text(f'SELECT * FROM "{table}"'))).mappings()]
            if table=='capture_items':
                for row in rows:row.pop('clue_disposition',None)
            result[table]=sorted(json.dumps(row,sort_keys=True,default=str) for row in rows)
    await engine.dispose()
    return result

async def concurrent(item,author):
    engine=create_async_engine(DSN);sessions=async_sessionmaker(engine,expire_on_commit=False)
    data=CaptureClueReject(expected_record_version=2,request_id=uuid4().hex,reason='isolated human review: duplicate clue')
    async def reject(body):
        async with sessions() as db:
            try:
                result=await CaptureClueService.reject(db,item,body,await db.get(User,author));await db.commit();return result
            except ConflictException:await db.rollback();return 'conflict'
    values=await asyncio.gather(reject(data),reject(data))
    assert values[0]==values[1] and values[0]!='conflict'
    assert await reject(data.model_copy(update={'request_id':uuid4().hex,'expected_record_version':3}))=='conflict'
    async with sessions() as db:
        revisions=(await db.execute(select(CaptureRevision).order_by(CaptureRevision.version))).scalars().all()
        assert len(revisions)==2 and revisions[0].snapshot=={'frozen':'old accepted revision unchanged'}
        assert revisions[-1].snapshot['items'][0]['clue_disposition']['reason']==data.reason
        for model in (DailyLog,ActualEntry,WeeklyReport):assert await db.scalar(select(func.count()).select_from(model))==1
    await engine.dispose()
    return {'same_key_concurrent':'same durable receipt; one revision','different_second_key':'409','original_revision_and_fact_counts':'unchanged'}

if __name__=='__main__':
    asyncio.run(prepare());config=Config('alembic.ini');command.upgrade(config,'052_ai_runs')
    fixture=asyncio.run(old_fixture());record,item=asyncio.run(old_capture(fixture[0],fixture[1]));before=asyncio.run(snapshot())
    command.upgrade(config,'053_clue_disposition');assert asyncio.run(snapshot())==before
    command.downgrade(config,'052_ai_runs');assert asyncio.run(snapshot())==before
    command.upgrade(config,'053_clue_disposition');result=asyncio.run(concurrent(item,fixture[1]))
    try:command.downgrade(config,'052_ai_runs');raise AssertionError('must retain used clue disposition')
    except RuntimeError as error:assert '线索办理出处' in str(error)
    result.update(database=TEST_DB,port=55439,old_rows_identical=True,empty_downgrade='passed',used_downgrade='refused',business_database_modified=False)
    output=Path('../../output/upgrade/u09b-clue-disposition-pg.json');output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
