"""Human rejection is a separate immutable revision, never deletes accepted text or closes an Issue."""
import asyncio
from uuid import uuid4
import pytest
from pydantic import ValidationError
from sqlalchemy import select,func
from app.models import DailyLog,ActualEntry,User,UserRole
from app.models.issue import Issue
from app.models.capture_record import CaptureRevision
from app.schemas.capture_record import CaptureClueReject,CaptureClueConfirm
from app.services.capture_service import CaptureService
from app.services.capture_clue_service import CaptureClueService
from app.core.exceptions import ForbiddenException,ConflictException
from tests.test_capture_contract import scenario,input_for,action

def test_rejection_retains_accepted_revision_and_stable_receipt_without_other_writes():
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            original=await CaptureService.create(db,input_for(project,[{'kind':'safety_clue','description':'原话裂缝待判断'}],raw_text='作者原话'),author)
            accepted=await CaptureService.act(db,original['id'],action(original),author)
            item=accepted['items'][0]
            versions=(await db.execute(select(CaptureRevision).order_by(CaptureRevision.version))).scalars().all()
            old_snapshots=[v.snapshot for v in versions]
            data=CaptureClueReject(expected_record_version=accepted['version'],request_id=uuid4().hex,reason='现场复核为接缝，本条不登记问题')
            with pytest.raises(ForbiddenException):await CaptureClueService.reject(db,item['id'],data,viewer)
            other=User(username=uuid4().hex,full_name='other',password_hash='test',role=UserRole.technician)
            db.add(other);await db.flush()
            with pytest.raises(ForbiddenException):await CaptureClueService.reject(db,item['id'],data,other)
            with pytest.raises(ConflictException):await CaptureClueService.reject(db,item['id'],data.model_copy(update={'expected_record_version':1}),manager)
            rejected=await CaptureClueService.reject(db,item['id'],data,manager)
            assert rejected['version']==accepted['version']+1 and rejected['created_by']==accepted['created_by']
            assert rejected['raw_text']==accepted['raw_text'] and rejected['occurrence_date']==accepted['occurrence_date']
            result=rejected['items'][0]
            assert result['state']=='rejected_clue' and result['issue_id'] is None
            assert result['confirmation_snapshot']==item['confirmation_snapshot'] and result['field_origins']==item['field_origins']
            assert result['clue_disposition']['reason']==data.reason and result['clue_disposition']['actor_id']==str(manager.id)
            assert result['clue_disposition']['at'].endswith('Z')
            assert await CaptureClueService.reject(db,item['id'],data,manager)==rejected
            with pytest.raises(ConflictException):await CaptureClueService.reject(db,item['id'],data.model_copy(update={'reason':'改为另一原因'}),manager)
            with pytest.raises(ConflictException):await CaptureClueService.reject(db,item['id'],data.model_copy(update={'request_id':uuid4().hex,'expected_record_version':rejected['version']}),manager)
            with pytest.raises(ConflictException):await CaptureClueService.confirm(db,item['id'],CaptureClueConfirm(expected_record_version=rejected['version'],request_id=uuid4().hex,title='误重复登记',risk_level='medium'),manager)
            versions=(await db.execute(select(CaptureRevision).order_by(CaptureRevision.version))).scalars().all()
            assert [v.snapshot for v in versions[:-1]]==old_snapshots
            assert versions[-1].action=='reject_clue' and versions[-1].snapshot['items'][0]['clue_disposition']==result['clue_disposition']
            for model in (Issue,DailyLog,ActualEntry):assert await db.scalar(select(func.count()).select_from(model))==0
    asyncio.run(run())

def test_author_may_reject_own_clue_but_linked_and_nonclue_states_refused():
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            original=await CaptureService.create(db,input_for(project,[{'kind':'quality_clue','description':'原质量线索'},{'kind':'activity_note','description':'正常文字情况'}]),author)
            accepted=await CaptureService.act(db,original['id'],action(original),author)
            data=CaptureClueReject(expected_record_version=accepted['version'],request_id=uuid4().hex,reason='重复线索已有记录')
            with pytest.raises(ConflictException):await CaptureClueService.reject(db,accepted['items'][1]['id'],data,author)
            result=await CaptureClueService.reject(db,accepted['items'][0]['id'],data,author)
            assert result['items'][0]['clue_disposition']['actor_id']==str(author.id)
            assert result['items'][1]==accepted['items'][1]
    asyncio.run(run())

def test_empty_rejection_reason_and_client_audit_fields_refused():
    for body in [dict(reason='  '),dict(reason='okay',actor_id=str(uuid4())),dict(reason='okay',decision='safe')]:
        with pytest.raises(ValidationError):CaptureClueReject(expected_record_version=1,request_id='key',**body)
