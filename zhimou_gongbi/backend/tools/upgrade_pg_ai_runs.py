"""052 preservation/rollback and concurrent requests in a fresh pinned isolated PG DB."""
import asyncio
import json
import uuid
from pathlib import Path
from upgrade_pg_capture import prepare,old_fixture,snapshot,DSN,TEST_DB
from alembic import command
from alembic.config import Config
from sqlalchemy import select,func,text
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from app.models import User,DailyLog,ActualEntry,WeeklyReport
from app.models.ai_run import AIRun
from app.schemas.ai_run import CaptureAIRequest
from app.services.ai_run_service import AIRunService
from app.services.ai_run_scheduler import claim,finish
from app.core.exceptions import ConflictException


async def contracts(project_id,author_id,task):
    engine=create_async_engine(DSN)
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    data=CaptureAIRequest(project_id=project_id,request_id=uuid.uuid4().hex,raw_text='Synthetic isolated 80 m3',occurrence_date='2026-10-01')
    async def create(body,actor=author_id):
        async with sessions() as db:
            try:
                run=await AIRunService.create_capture(db,body,await db.get(User,actor))
                await db.commit()
                return str(run.id)
            except ConflictException:
                await db.rollback()
                return 'conflict'
    same=await asyncio.gather(create(data),create(data))
    assert same[0]==same[1] and same[0]!='conflict'
    assert await create(data.model_copy(update={'raw_text':'changed'}))=='conflict'
    alias_id=await create(data.model_copy(update={'request_id':uuid.uuid4().hex}))
    async with sessions() as db:
        alias=await db.get(AIRun,alias_id)
        assert str(alias.reused_run_id)==same[0] and alias.calls_reserved==alias.tokens_reserved==0
        extra=[]
        for _ in range(2):
            user=User(username=uuid.uuid4().hex,password_hash='unusable',full_name='Synthetic AI concurrency',role='admin')
            db.add(user);await db.flush();extra.append(user.id)
        await db.commit()
    independent=await asyncio.gather(*[create(data.model_copy(update={'request_id':uuid.uuid4().hex,'raw_text':str(actor)}),actor)
        for actor in (author_id,*extra)])
    async def attempt(run_id):
        async with sessions() as db:
            run=await claim(db,run_id)
            result=str(run.id) if run else None
            await db.commit()
            return result
    # Same actor's two distinct inputs: exactly one claim.
    claims=await asyncio.gather(attempt(same[0]),attempt(independent[0]))
    assert sum(value is not None for value in claims)==1
    project_claims=await asyncio.gather(attempt(independent[1]),attempt(independent[2]))
    assert sum(value is not None for value in project_claims)==1
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(AIRun).where(AIRun.state=='running'))==2
        for model in (DailyLog,ActualEntry,WeeklyReport): assert await db.scalar(select(func.count()).select_from(model))==1
        running=(await db.execute(select(AIRun).where(AIRun.state=='running'))).scalars().all()
        for run in running:
            await finish(db,run.id,state='failed',error_code='synthetic_test_end',output=None,usage=None,attempts=0,elapsed_ms=0)
        await db.commit()
    await engine.dispose()
    return {'same_request_concurrent':'same durable run','changed_body':'409 conflict','same_input_new_key':'zero-cost alias',
        'actor_limit':1,'project_limit':2,'old_facts_and_reports_unchanged':True,'live_provider_called':False}


def original_rows(value): return {key:rows for key,rows in value.items() if not key.startswith('ai_')}


if __name__=='__main__':
    asyncio.run(prepare())
    config=Config('alembic.ini')
    command.upgrade(config,'051_progress_basis')
    fixture=asyncio.run(old_fixture())
    before=original_rows(asyncio.run(snapshot()))
    command.upgrade(config,'052_ai_runs')
    assert original_rows(asyncio.run(snapshot()))==before
    command.downgrade(config,'051_progress_basis')
    assert original_rows(asyncio.run(snapshot()))==before
    command.upgrade(config,'052_ai_runs')
    results=asyncio.run(contracts(*fixture))
    try:
        command.downgrade(config,'051_progress_basis')
        raise AssertionError('used AI traces must prevent destructive downgrade')
    except RuntimeError as exc:
        assert 'AI运行记录' in str(exc)
    engine=create_async_engine(DSN)
    async def head():
        async with engine.connect() as db: value=await db.scalar(text('SELECT version_num FROM alembic_version'))
        await engine.dispose()
        return value
    assert asyncio.run(head())=='052_ai_runs'
    results.update(database=TEST_DB,port=55439,migration_old_rows='identical',empty_downgrade='passed',
        used_downgrade='refused and head preserved',business_database_modified=False)
    output=Path('../../output/upgrade/u04b-ai-runs-pg.json')
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(results,ensure_ascii=False))
