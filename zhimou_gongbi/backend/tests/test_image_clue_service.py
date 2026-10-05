"""Selected synthetic image through actual bounded worker; never treats model output as approval."""
import asyncio
import hashlib
import json
from uuid import uuid4
import pytest
from PIL import Image
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.ai.base_provider import TextCompletion,prepare_multimodal_images,MultimodalInputError
from app.ai.factory import AIServiceFactory
from app.config import settings
from app.core.exceptions import ForbiddenException,ConflictException,ValidationException,AppException
from app.models import SiteImage,DailyLog,ActualEntry,RecognitionJob,AIObservation,User,UserRole,UserProjectLink
from app.models.issue import Issue
from app.models.image_clue import ImageClueDecision
from app.models.ai_run import AIProjectBudget
from app.schemas.image_clue import ImageClueRequest,ImageClueDecisionRequest
from app.services.image_clue_service import ImageClueService,validate_image_output
from app.services.ai_run_scheduler import execute
from tests.test_capture_contract import scenario

class Provider:
    model='synthetic-vision-protocol'
    supports_joint_images=True
    calls=0
    def get_provider_name(self):return 'synthetic-vision-protocol'
    async def complete_multimodal_result(self,images,prompt,system,**kwargs):
        type(self).calls+=1
        assert len(images)==1 and images[0]['expected_sha256']
        assert prepare_multimodal_images(images)
        snapshot=json.loads(prompt)
        assert snapshot['image']['time_verified'] is False and snapshot['image']['location_verified'] is False
        assert '台班' in system and kwargs['max_tokens']==2000
        image_id=snapshot['image']['id']
        clue=dict(category='quality',check='visible_crack',description='合成画面：表面线状痕迹待判断',image_id=image_id,
            region={'x':0.1,'y':0.2,'width':0.5,'height':0.6},evidence_text='合成线状区域',limitations='单图不能判定材料强度',suggested_check='由现有岗位核对接缝或裂纹')
        return TextCompletion(json.dumps({'clues':[clue]},ensure_ascii=False),{'total_tokens':17},self.model,'stop')

async def image_for(db,project,author,tmp_path):
    path=tmp_path/'selected.png'
    Image.new('RGB',(40,30),(40,80,120)).save(path)
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    image=SiteImage(project_id=project.id,uploaded_by=author.id,file_path=str(path),content_sha256=sha,source_kind='synthetic')
    db.add(image);await db.flush()
    return image

def request(project,image,**extra):
    return ImageClueRequest(project_id=project.id,image_id=image.id,request_id=uuid4().hex,checks=['visible_crack'],**extra)

def setup(monkeypatch,tmp_path):
    monkeypatch.setattr(settings,'UPLOAD_DIR',str(tmp_path));monkeypatch.setattr(settings,'UPLOAD_REFERENCE_ROOT',None)
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider);Provider.calls=0

def test_shared_run_observation_cache_and_human_issue_are_separate(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,_):
            image=await image_for(db,project,author,tmp_path);data=request(project,image)
            original=await ImageClueService.create(db,data,author)
            assert original.input_snapshot['vision_input_reservation']==24000
            from app.services.image_service import ImageService
            with pytest.raises(ForbiddenException):await ImageService().delete_image(str(image.id),db)
            assert (tmp_path/'selected.png').is_file()
            assert (await ImageClueService.create(db,data,author)).id==original.id
            with pytest.raises(ConflictException):await ImageClueService.create(db,data.model_copy(update={'checks':['access']}),author)
            alias=await ImageClueService.create(db,request(project,image),author)
            assert alias.reused_run_id==original.id and alias.tokens_reserved==alias.calls_reserved==0
            assert await db.scalar(select(func.count()).select_from(RecognitionJob))==1
            await db.commit();await execute(original.id,async_sessionmaker(db.bind,expire_on_commit=False),Provider)
            await db.refresh(original);assert original.state=='succeeded' and original.usage=={'total_tokens':17} and Provider.calls==1
            result=await ImageClueService.view(db,alias.id,manager)
            assert result['output']['advisory_only'] and result['output']['observation_id'] and result['attempts']==0
            assert 'input_snapshot' not in result and 'file_path' not in json.dumps(result)
            observation=(await db.execute(select(AIObservation))).scalar_one();fields=observation.fields
            assert observation.status.value=='pending' and observation.daily_log_id is None and json.loads(observation.input_image_sha256)=={str(image.id):image.content_sha256}
            for model in (DailyLog,ActualEntry,Issue):assert await db.scalar(select(func.count()).select_from(model))==0
            decision=ImageClueDecisionRequest(request_id=uuid4().hex,decision='confirm',title='人工核对后登记的问题',risk_level='medium')
            done=await ImageClueService.decide(db,alias.id,0,decision,manager)
            assert done['actor_id']==str(manager.id) and done['issue_id']
            assert await ImageClueService.decide(db,original.id,0,decision,manager)==done
            with pytest.raises(ConflictException):await ImageClueService.decide(db,original.id,0,decision.model_copy(update={'request_id':uuid4().hex}),manager)
            issue=await db.get(Issue,done['issue_id'])
            assert issue.status.value=='open' and issue.created_by==manager.id and issue.owner_id is None and issue.deadline is None
            assert issue.discovery_image_id==image.id and observation.fields==fields and observation.status.value=='pending'
            for model in (DailyLog,ActualEntry):assert await db.scalar(select(func.count()).select_from(model))==0
            assert await db.scalar(select(func.count()).select_from(ImageClueDecision))==1
    asyncio.run(run())

def test_human_rejection_never_changes_ai_observation_or_creates_issue(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,_):
            image=await image_for(db,project,author,tmp_path);original=await ImageClueService.create(db,request(project,image),author)
            await db.commit();await execute(original.id,async_sessionmaker(db.bind,expire_on_commit=False),Provider)
            await db.refresh(original);before=dict(original.output)
            action=ImageClueDecisionRequest(request_id=uuid4().hex,decision='reject',reason='现有岗位核对为接缝，本条不登记')
            done=await ImageClueService.decide(db,original.id,0,action,author)
            assert done['reason']==action.reason and done['issue_id'] is None and done['at'].endswith('Z')
            assert await ImageClueService.decide(db,original.id,0,action,author)==done and original.output==before
            assert await db.scalar(select(func.count()).select_from(Issue))==0
    asyncio.run(run())

def test_scope_and_missing_or_changed_original_stop_before_model(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            image=await image_for(db,project,author,tmp_path)
            with pytest.raises(ForbiddenException):await ImageClueService.create(db,request(project,image),viewer)
            with pytest.raises(ForbiddenException):await ImageClueService.create(db,request(project,image).model_copy(update={'project_id':foreign.project_id}),author)
            image.project_id=foreign.project_id;await db.flush()
            with pytest.raises(ForbiddenException):await ImageClueService.create(db,request(project,image),author)
            image.project_id=project.id;await db.flush()
            original=await ImageClueService.create(db,request(project,image),author)
            Image.new('RGB',(40,30),'red').save(image.file_path)
            with pytest.raises(ValidationException):await ImageClueService.create(db,request(project,image),author)
            await db.commit();await execute(original.id,async_sessionmaker(db.bind,expire_on_commit=False),Provider)
            await db.refresh(original);assert original.state=='failed' and original.attempts==0 and Provider.calls==0
            observation=(await db.execute(select(AIObservation))).scalar_one()
            assert observation.status.value=='failed' and observation.failure_code
            with pytest.raises(ForbiddenException):await ImageClueService.view(db,original.id,viewer)
    asyncio.run(run())

def test_strict_clue_schema_foreign_refs_extra_authority_and_empty_result():
    snapshot={'image':{'id':str(uuid4()),'sha256':'a'*64},'checks':['visible_crack']}
    assert validate_image_output('{"clues":[]}',snapshot)['result_label']=='未发现可判线索'
    assert validate_image_output('{"clues":[]}',snapshot)['advisory_only']
    clue={'category':'quality','image_id':snapshot['image']['id'],'check':'visible_crack','description':'待核','evidence_text':'痕迹','limitations':'无法判强度','suggested_check':'人工核对'}
    for change in ({'image_id':str(uuid4())},{'check':'access'},{'quantity':'80'},{'approved':True},{'risk_level':'high'},
        {'limitations':' '},{'region':{'x':.7,'y':0,'width':.6,'height':.2}}):
        with pytest.raises(ValueError):validate_image_output(json.dumps({'clues':[clue|change]}),snapshot)

def test_budget_disabled_and_execution_disabled_preserve_failed_observation(monkeypatch,tmp_path):
    setup(monkeypatch,tmp_path)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,_):
            image=await image_for(db,project,author,tmp_path)
            original=await ImageClueService.create(db,request(project,image),author)
            db.add(AIProjectBudget(project_id=project.id,enabled=False,daily_calls=40,daily_reserved_tokens=100000,changed_by=manager.id));await db.flush()
            # Identical queued input is free reuse; new image metadata produces a new paid reservation and is refused.
            image.capture_time=image.created_at;await db.flush()
            with pytest.raises(AppException) as denied:await ImageClueService.create(db,request(project,image),author)
            assert denied.value.code==429
            await db.commit();await execute(original.id,async_sessionmaker(db.bind,expire_on_commit=False),Provider)
            await db.refresh(original);assert original.state=='failed' and original.error_code=='quota_exceeded'
            assert original.calls_reserved==original.tokens_reserved==original.attempts==0 and Provider.calls==0
            observation=(await db.execute(select(AIObservation))).scalar_one()
            assert observation.status.value=='failed' and observation.failure_code=='quota_exceeded'
    asyncio.run(run())

def test_same_bytes_are_checked_again_by_provider(tmp_path):
    path=tmp_path/'input.png';Image.new('RGB',(10,10),'blue').save(path)
    with pytest.raises(MultimodalInputError):prepare_multimodal_images([{'source_image_id':'chosen','path':str(path),'expected_sha256':'0'*64}])
