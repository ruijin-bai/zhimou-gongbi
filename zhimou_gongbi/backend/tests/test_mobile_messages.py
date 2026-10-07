from uuid import UUID
import pytest
from app.api.warnings import read_all_personal_messages
from app.models.user import User
from app.services.notification_service import enqueue,list_personal,mark_read
from app.core.exceptions import ForbiddenException
from tests.test_issue_warning_closure import _run


def test_message_reads_are_personal_project_scoped_and_idempotent():
    async def case(db,ids):
        for who in ['tech','reviewer']:
            await enqueue(db,project_id=ids['project'],event_key='mobile-message-'+who,
                recipient_ref=ids[who],payload={'title':'合成通知'},deliver_in_app=True)
        await db.commit()
        actor=await db.get(User,ids['tech'])
        mine=await list_personal(db,project_id=ids['project'],user_id=ids['tech'])
        other=await list_personal(db,project_id=ids['project'],user_id=ids['reviewer'])
        assert mine['unread']==1 and other['unread']==1
        with pytest.raises(ForbiddenException):
            await mark_read(db,delivery_id=other['items'][0]['id'],project_id=ids['project'],user_id=ids['tech'])
        await read_all_personal_messages(UUID(ids['project']),db,actor)
        await db.commit()
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['tech']))['unread']==0
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['reviewer']))['unread']==1
        await read_all_personal_messages(UUID(ids['project']),db,actor)
        with pytest.raises(ForbiddenException):
            await read_all_personal_messages(UUID(ids['other']),db,actor)
    _run(case)


def test_bulk_read_keeps_other_projects_channels_and_pending_messages():
    from app.models.warning import OutboxDelivery, OutboxStatus
    async def case(db, ids):
        rows = []
        for index, (project, recipient, channel, status) in enumerate([
            (ids['project'], ids['tech'], 'in_app', OutboxStatus.delivered),
            (ids['project'], ids['reviewer'], 'in_app', OutboxStatus.delivered),
            (ids['other'], ids['tech'], 'in_app', OutboxStatus.delivered),
            (ids['project'], ids['tech'], 'email', OutboxStatus.delivered),
            (ids['project'], ids['tech'], 'in_app', OutboxStatus.pending),
        ]):
            row = OutboxDelivery(project_id=project, recipient_ref=recipient,
                event_key=f'synthetic-bulk-{index}', channel=channel, status=status)
            db.add(row)
            rows.append(row)
        await db.commit()
        actor = await db.get(User, ids['tech'])
        await read_all_personal_messages(UUID(ids['project']), db, actor)
        await db.commit()
        for row in rows:
            await db.refresh(row)
        assert rows[0].read_at is not None
        first_read = rows[0].read_at
        assert all(row.read_at is None for row in rows[1:])
        await read_all_personal_messages(UUID(ids['project']), db, actor)
        await db.commit()
        await db.refresh(rows[0])
        assert rows[0].read_at == first_read
        with pytest.raises(ForbiddenException):
            await read_all_personal_messages(UUID(ids['other']), db, actor)
    _run(case)


def test_bulk_read_http_requires_login_and_project_membership():
    import httpx
    from fastapi import FastAPI
    from app.api.warnings import router
    from app.dependencies import get_db, get_current_user
    from app.core.exceptions import AppException, app_exception_handler
    async def case(db, ids):
        app = FastAPI()
        app.add_exception_handler(AppException, app_exception_handler)
        app.include_router(router, prefix='/warnings')
        async def isolated_db():
            yield db
        app.dependency_overrides[get_db] = isolated_db
        actor = await db.get(User, ids['tech'])
        async def current_actor():
            return actor
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://synthetic.invalid') as client:
            path = '/warnings/inbox/read-all'
            assert (await client.post(path, params={'project_id': ids['project']})).status_code == 401
            app.dependency_overrides[get_current_user] = current_actor
            assert (await client.post(path, params={'project_id': ids['project']})).status_code == 200
            assert (await client.post(path, params={'project_id': ids['other']})).status_code == 403
    _run(case)
