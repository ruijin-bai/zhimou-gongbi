from uuid import UUID
import pytest
from app.models.user import User
from app.models.mobile_membership import MobilePreference
from app.api.mobile_settings import my_membership, maintain_membership, MembershipInput, Assignment, my_preferences, save_preferences, PreferenceInput
from app.core.exceptions import ForbiddenException, ValidationException, ConflictException
from app.services.notification_service import enqueue, list_personal
from tests.test_issue_warning_closure import _run

def test_membership_real_assignments_and_contact_authorization():
    async def case(db, ids):
        user = await db.get(User, ids['tech']); admin = await db.get(User, ids['admin'])
        result = await my_membership(UUID(ids['project']), db, user)
        assert result.data['assignments'] == [] and result.data['team'] is None
        data = MembershipInput(version=0, unit='合成单位', team='合成班组', leader_id=UUID(ids['reviewer']), contact_phone='13800000000', assignments=[Assignment(id=UUID(ids['wp']), duty='现场留证')])
        await maintain_membership(UUID(ids['tech']), UUID(ids['project']), data, db, admin)
        result = (await my_membership(UUID(ids['project']), db, user)).data
        assert result['team']=='合成班组' and result['leader']['phone'] is None
        assert result['assignments'][0]['id']==ids['wp']
        with pytest.raises(ConflictException): await maintain_membership(UUID(ids['tech']), UUID(ids['project']), data, db, admin)
        data.version=1; data.contact_authorized=True
        await maintain_membership(UUID(ids['tech']), UUID(ids['project']), data, db, admin)
        assert (await my_membership(UUID(ids['project']), db, user)).data['leader']['phone']=='13800000000'
        with pytest.raises(ForbiddenException): await my_membership(UUID(ids['other']), db, user)
        data.version=2;data.assignments=[Assignment(id=UUID(ids['other_wp']),duty='错误范围')]
        with pytest.raises(ValidationException): await maintain_membership(UUID(ids['tech']),UUID(ids['project']),data,db,admin)
        data.assignments=[];data.leader_id=UUID(ids['outsider'])
        with pytest.raises(ForbiddenException): await maintain_membership(UUID(ids['tech']),UUID(ids['project']),data,db,admin)
    _run(case)

def test_preferences_persist_personal_scope_and_actual_optional_delivery():
    async def case(db,ids):
        user=await db.get(User,ids['tech']); reviewer=await db.get(User,ids['reviewer'])
        assert (await my_preferences(UUID(ids['project']),db,user)).data['likes'] is False
        data=PreferenceInput(version=0,result=False,comments=False,likes=True)
        await save_preferences(UUID(ids['project']),data,db,user)
        db.expire_all()
        stored=await db.get(MobilePreference,(ids['tech'],ids['project']))
        assert stored.version==1 and stored.likes and not stored.result
        user=await db.get(User,ids['tech']); reviewer=await db.get(User,ids['reviewer'])
        assert (await my_preferences(UUID(ids['project']),db,reviewer)).data['result'] is True
        with pytest.raises(ConflictException): await save_preferences(UUID(ids['project']),data,db,user)
        with pytest.raises(ForbiddenException): await save_preferences(UUID(ids['other']),data,db,user)
        for category in ['result','comments','likes','mandatory']:
            await enqueue(db,project_id=ids['project'],event_key=category,recipient_ref=ids['tech'],payload={'preference_category':category},deliver_in_app=True)
        await db.commit()
        messages=await list_personal(db,project_id=ids['project'],user_id=ids['tech'])
        assert {i['payload']['preference_category'] for i in messages['items']}=={'likes','mandatory'}
        data.version=1;data.result=True;data.comments=True;data.likes=False
        await save_preferences(UUID(ids['project']),data,db,user)
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['tech']))['total']==2
        assert await enqueue(db,project_id=ids['project'],event_key='new-like',recipient_ref=ids['tech'],payload={'preference_category':'likes'},deliver_in_app=True) is None
    _run(case)

def test_settings_http_self_only_and_admin_maintenance():
    import httpx
    from fastapi import FastAPI
    from app.api.mobile_settings import router
    from app.dependencies import get_db,get_current_user
    from app.core.exceptions import AppException,app_exception_handler
    async def case(db,ids):
        app=FastAPI();app.add_exception_handler(AppException,app_exception_handler);app.include_router(router,prefix='/mobile-settings')
        async def isolated(): yield db
        app.dependency_overrides[get_db]=isolated
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://synthetic') as client:
            assert (await client.get('/mobile-settings/preferences',params={'project_id':ids['project']})).status_code==401
            async def actor(): return await db.get(User,ids['tech'])
            app.dependency_overrides[get_current_user]=actor
            data={'version':0,'result':False,'comments':True,'likes':False}
            assert (await client.put('/mobile-settings/preferences',params={'project_id':ids['project']},json={**data,'user_id':ids['reviewer']})).status_code==422
            assert (await client.put('/mobile-settings/preferences',params={'project_id':ids['other']},json=data)).status_code==403
            assert (await client.put('/mobile-settings/membership/'+ids['tech'],params={'project_id':ids['project']},json={'version':0})).status_code==403
            assert (await client.put('/mobile-settings/preferences',params={'project_id':ids['project']},json=data)).status_code==200
            assert (await client.get('/mobile-settings/preferences',params={'project_id':ids['project']})).json()['data']['result'] is False
    _run(case)

def test_social_messages_follow_preferences_and_keep_comment_retry_idempotent():
    import uuid
    from app.api.image_social import like,comment,LikeInput,CommentInput
    async def case(db,ids):
        owner=await db.get(User,ids['admin']); actor=await db.get(User,ids['tech'])
        image=UUID(ids['images'][0]); project=UUID(ids['project'])
        await save_preferences(project,PreferenceInput(version=0,result=True,comments=False,likes=True),db,owner)
        await like(image,LikeInput(liked=True),db,actor)
        await like(image,LikeInput(liked=True),db,actor)
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['admin']))['total']==1
        first=CommentInput(id=uuid.uuid4(),body='合成评论')
        await comment(image,first,db,actor)
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['admin']))['total']==1
        await save_preferences(project,PreferenceInput(version=1,result=True,comments=True,likes=False),db,owner)
        second=CommentInput(id=uuid.uuid4(),body='新的合成评论')
        await comment(image,second,db,actor);await comment(image,second,db,actor)
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['admin']))['total']==2
        peer=await db.get(User,ids['reviewer'])
        await like(image,LikeInput(liked=True),db,peer)
        assert (await list_personal(db,project_id=ids['project'],user_id=ids['admin']))['total']==2
    _run(case)
