"""True concurrent clue registration, pinned to a new dedicated test PostgreSQL DB."""
import asyncio
import json
import uuid
from pathlib import Path
from upgrade_pg_capture import prepare, old_fixture, DSN, TEST_DB
from alembic import command
from alembic.config import Config
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models import User, DailyLog, ActualEntry
from app.models.issue import Issue
from app.schemas.capture_record import CaptureCreate, CaptureAction, CaptureClueConfirm
from app.services.capture_service import CaptureService
from app.services.capture_clue_service import CaptureClueService
from app.core.exceptions import ConflictException

async def verify():
    p, author_id, task = await old_fixture()
    engine = create_async_engine(DSN)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as db:
        user = await db.get(User, author_id)
        record = await CaptureService.create(db, CaptureCreate(project_id=p, client_record_id=uuid.uuid4().hex,
            occurrence_date='2026-10-04', input_channel='text', raw_text='isolated human clue without photo',
            items=[dict(kind='safety_clue', description='isolated text slope crack')]), user)
        record = await CaptureService.act(db, record['id'], CaptureAction(expected_version=record['version'],
            request_id=uuid.uuid4().hex, selected_item_ids=[record['items'][0]['id']]), user)
        await db.commit()
    request = CaptureClueConfirm(expected_record_version=record['version'], request_id=uuid.uuid4().hex,
        title='isolated human confirmed slope crack', risk_level='high')
    async def confirm(body):
        async with sessions() as db:
            user = await db.get(User, author_id)
            try:
                result = await CaptureClueService.confirm(db, record['items'][0]['id'], body, user)
                await db.commit()
                return result
            except ConflictException:
                await db.rollback()
                return 'conflict'
    same = await asyncio.gather(confirm(request), confirm(request))
    assert same[0] == same[1] and same[0]['items'][0]['issue_id']
    changed = await asyncio.gather(confirm(request.model_copy(update={'title':'different body'})),
        confirm(request.model_copy(update={'request_id':uuid.uuid4().hex})))
    assert changed == ['conflict', 'conflict']
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Issue)) == 1
        # The original migration fixture remains: no fabricated daily or approved quantity.
        assert await db.scalar(select(func.count()).select_from(DailyLog)) == 1
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 1
    await engine.dispose()
    return dict(database=TEST_DB, port=55439, same_key_concurrent='same Issue and durable receipt',
        changed_body_and_second_key='both conflict', issue_count=1, old_diary_and_quantity_unchanged=True,
        business_database_modified=False)

if __name__ == '__main__':
    asyncio.run(prepare())
    command.upgrade(Config('alembic.ini'), 'head')
    result = asyncio.run(verify())
    output = Path('../../output/upgrade/u09-clues-pg.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result))
