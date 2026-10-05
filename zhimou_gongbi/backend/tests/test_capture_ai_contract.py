"""Synthetic adversarial contract checks, not a real business accuracy evaluation."""
import asyncio
import json
import uuid
from datetime import date
import pytest
import httpx
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.ai.base_provider import TextCompletion
from app.models.ai_run import AIRun
from app.models import DailyLog,ActualEntry
from app.schemas.ai_run import CaptureAIRequest,AIBudgetUpdate
from app.services.capture_ai_validation import validate_capture_output
from app.services.ai_run_service import AIRunService
from app.services.ai_run_scheduler import execute,claim,finish
from app.core.exceptions import ForbiddenException,ConflictException,AppException
from tests.test_capture_contract import scenario


def snapshot(raw,tasks=None):
    return {'raw_text':raw,'occurrence_date':'2026-10-01','tasks':tasks or []}


def payload(raw,quantity='80',unit='m3',kind='quantity_report',quantity_text=None,candidates=None):
    text=quantity_text or raw
    start=raw.index(text)
    return {'schema_version':'capture-ai-v1','items':[{'kind':kind,'description':'model paraphrase',
        'quantity':quantity,'unit':unit,'quantity_span':{'start':start,'end':start+len(text),'text':text} if quantity is not None else None,
        'text_span':{'start':0,'end':len(raw),'text':raw},'task_candidates':candidates or []}]}


def validated(raw,data=None,tasks=None):
    return validate_capture_output(json.dumps(data or payload(raw)),snapshot(raw,tasks))


@pytest.mark.parametrize('raw,quantity,unit',[('完成80方','80','方'),('完成八十方','80','方'),('完成十八方','18','方'),
    ('完成0 m3','0','m3'),('完成80.125 m³','80.125','m³'),('completed 80 tons','80','t')])
def test_quantity_is_literal_and_zero_is_known(raw,quantity,unit):
    result=validated(raw,payload(raw,quantity,unit))
    assert result['items'][0]['quantity']==quantity
    assert result['items'][0]['description']==raw


def test_ambiguous_amount_shared_total_and_date_are_not_invented():
    raw='今天大概八十还是十八方'
    item=validated(raw,payload(raw,'80','方'))['items'][0]
    assert item['quantity'] is None and item['reliability']=='insufficient'
    raw='挖运共80方'
    data=payload(raw,'80','方');data['items'].append(data['items'][0].copy())
    assert all(item['quantity'] is None for item in validated(raw,data)['items'])
    assert validated('昨天完成80方',payload('昨天完成80方','80','方'))['occurrence_date']=='2026-09-30'
    assert validated('9月30日和10月1日完成80方',payload('9月30日和10月1日完成80方','80','方',quantity_text='80方'))['date_ambiguous']
    for raw,expected in [('2026-09-30 完成80方','2026-09-30'),('2026/09/30 完成80方','2026-09-30'),
        ('编号 abc-12-34-def 完成80方','2026-10-01')]:
        assert validated(raw,payload(raw,'80','方',quantity_text='80方'))['occurrence_date']==expected


@pytest.mark.parametrize('change',[{'quantity':'81'},{'unit':'t'},{'quantity_span':None},{'confidence':.99},
    {'text_span':{'start':1,'end':4,'text':'80方'}},{'location_text':'fictional K100'},
    {'task_candidates':[{'task_id':str(uuid.uuid4()),'reason_codes':['assigned']}]}])
def test_model_cannot_forge_amount_unit_scope_or_schema(change):
    raw='完成80方';data=payload(raw,'80','方');data['items'][0].update(change)
    with pytest.raises(ValueError): validated(raw,data)


def test_only_unique_assigned_location_process_unit_match_can_prefill():
    raw='K1+200 填筑80方'
    task={'id':str(uuid.uuid4()),'assigned':True,'unit':'m3','location':'K1+200','process':'填筑'}
    data=payload(raw,'80','方',quantity_text='80方',candidates=[{'task_id':task['id'],'reason_codes':[]}])
    assert validated(raw,data,[task])['items'][0]['work_task_id']==task['id']
    assert validated(raw,data,[task,task|{'id':str(uuid.uuid4())}])['items'][0]['work_task_id'] is None
    assert validated(raw,data,[task|{'assigned':False}])['items'][0]['work_task_id'] is None
    raw='K1+200 填筑80 tons'
    data=payload(raw,'80','t',quantity_text='80 tons',candidates=[{'task_id':task['id'],'reason_codes':['unit_match']}])
    assert validated(raw,data,[task])['items'][0]['work_task_id'] is None
    assert validated(raw,data,[task])['items'][0]['quantity']=='80'


def request(project,**changes):
    return CaptureAIRequest(project_id=project.id,request_id=uuid.uuid4().hex,raw_text='完成80方',occurrence_date=date(2026,10,1),**changes)


def test_receipts_cache_quota_scope_and_no_facts(monkeypatch):
    from app.ai.factory import AIServiceFactory,AIServiceUnavailable
    def unavailable(): raise AIServiceUnavailable()
    monkeypatch.setattr(AIServiceFactory,'create_provider',unavailable)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            data=request(project)
            first=await AIRunService.create_capture(db,data,author)
            assert first.state=='queued' and first.input_snapshot['tasks'][0]['id']==str(task.id)
            assert 'price' not in json.dumps(first.input_snapshot)
            assert (await AIRunService.create_capture(db,data,author)).id==first.id
            with pytest.raises(ConflictException): await AIRunService.create_capture(db,data.model_copy(update={'raw_text':'another'}),author)
            alias=await AIRunService.create_capture(db,data.model_copy(update={'request_id':uuid.uuid4().hex}),author)
            assert alias.reused_run_id==first.id and alias.calls_reserved==alias.tokens_reserved==0
            with pytest.raises(ForbiddenException): await AIRunService.create_capture(db,data,viewer)
            with pytest.raises(ForbiddenException): await AIRunService.load(db,first.id,viewer)
            assert (await AIRunService.load(db,first.id,manager)).id==first.id
            with pytest.raises(ForbiddenException): await AIRunService.create_capture(db,request(project,workpoint_id=foreign.workpoint_id),author)
            budget=await AIRunService.update_budget(db,project.id,AIBudgetUpdate(expected_version=0,enabled=True,daily_calls=2,daily_reserved_tokens=100000),manager)
            assert budget['version']==1
            with pytest.raises(AppException) as rejected:
                await AIRunService.create_capture(db,data.model_copy(update={'request_id':uuid.uuid4().hex,'raw_text':'new input'}),author)
            assert rejected.value.data['error_code']=='quota_exceeded'
            with pytest.raises(ConflictException): await AIRunService.update_budget(db,project.id,AIBudgetUpdate(expected_version=0,enabled=False,daily_calls=0,daily_reserved_tokens=0),manager)
            assert await db.scalar(select(func.count()).select_from(DailyLog))==0
            assert await db.scalar(select(func.count()).select_from(ActualEntry))==0
            await db.commit()
            sessions=async_sessionmaker(db.bind,expire_on_commit=False)
            await execute(first.id,sessions,unavailable)
            await db.refresh(first)
            assert first.state=='failed' and first.error_code=='provider_unavailable'
            assert first.attempts==first.calls_reserved==first.tokens_reserved==0 and first.usage is None
            assert (await AIRunService.refreshed(db,alias))['state']=='failed'
    asyncio.run(run())


@pytest.mark.parametrize('failure',['timeout','invalid_output','permanent_error'])
def test_timeout_schema_and_permanent_errors_preserve_manual_path_without_retries(monkeypatch,failure):
    from app.ai.factory import AIServiceFactory
    import app.services.ai_run_scheduler as scheduler
    class Provider:
        model='test-only'
        calls=0
        def get_provider_name(self): return 'test-only'
        async def complete_text_result(self,*args,**kwargs):
            self.calls+=1
            if failure=='timeout': await asyncio.sleep(1)
            if failure=='permanent_error':
                request=httpx.Request('POST','http://synthetic.invalid')
                raise httpx.HTTPStatusError('synthetic nonretry',request=request,response=httpx.Response(401,request=request))
            return TextCompletion('{"fabricated":"schema"}',None,self.model,'stop')
    provider=Provider()
    monkeypatch.setattr(AIServiceFactory,'create_provider',lambda:provider)
    monkeypatch.setattr(scheduler,'HARD_TIMEOUT_SECONDS',.2 if failure=='timeout' else 30)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            original=await AIRunService.create_capture(db,request(project),author)
            await db.commit()
            await execute(original.id,async_sessionmaker(db.bind,expire_on_commit=False),lambda:provider)
            await db.refresh(original)
            assert original.state=='failed' and original.output is None and original.usage is None
            assert original.error_code=={'timeout':'timeout','invalid_output':'invalid_output','permanent_error':'provider_error'}[failure]
            assert original.attempts==provider.calls==1
            assert original.input_snapshot['raw_text']=='完成80方'
            assert await db.scalar(select(func.count()).select_from(ActualEntry))==0
    asyncio.run(run())


def test_bounded_retry_actual_usage_terminal_immutability_and_concurrency(monkeypatch):
    from app.ai.factory import AIServiceFactory
    class Provider:
        model='test-only'
        calls=0
        def get_provider_name(self): return 'test-only'
        async def complete_text_result(self,*args,**kwargs):
            self.calls+=1
            if self.calls==1: raise httpx.ConnectError('synthetic transient')
            return TextCompletion(json.dumps(payload('完成80方','80','方')),{'total_tokens':123},self.model,'stop')
    provider=Provider()
    monkeypatch.setattr(AIServiceFactory,'create_provider',lambda:provider)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            first=await AIRunService.create_capture(db,request(project),author)
            second_data=request(project).model_copy(update={'raw_text':'another input'})
            second=await AIRunService.create_capture(db,second_data,author)
            claimed=await claim(db,first.id)
            assert claimed and await claim(db,second.id) is None
            first.state='queued';first.started_at=None
            await db.commit()
            sessions=async_sessionmaker(db.bind,expire_on_commit=False)
            await execute(first.id,sessions,lambda:provider)
            await db.refresh(first)
            assert first.state=='succeeded' and first.attempts==first.calls_reserved==2
            assert first.usage is None # first transient attempt's billed usage is unknown
            assert first.output['items'][0]['quantity']=='80' and provider.calls==2
            assert not await finish(db,first.id,state='failed',error_code='late',output=None,usage=None,attempts=1,elapsed_ms=1)
            assert first.state=='succeeded' and first.output
            cached=await AIRunService.create_capture(db,request(project),author)
            assert cached.reused_run_id==first.id and (await AIRunService.refreshed(db,cached))['output']==first.output
            third=await AIRunService.create_capture(db,request(project).model_copy(update={'raw_text':'完成80方 '}),manager)
            await db.commit()
            await execute(third.id,sessions,lambda:provider)
            await db.refresh(third)
            assert third.attempts==1 and third.usage=={'total_tokens':123} and third.tokens_reserved==123
    asyncio.run(run())


def test_ai_draft_human_changes_and_single_submit_preserve_versions(monkeypatch):
    from app.ai.factory import AIServiceFactory
    from app.schemas.capture_record import CaptureCreate,CaptureItemInput,CaptureAction
    from app.services.capture_service import CaptureService
    from app.models.capture_record import CaptureRevision
    class Provider:
        model='test-only'
        def get_provider_name(self): return 'test-only'
        async def complete_text_result(self,*args,**kwargs):
            return TextCompletion(json.dumps(payload('完成80方','80','方')),None,self.model,'stop')
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,foreign):
            ai=await AIRunService.create_capture(db,request(project),author)
            await db.commit()
            await execute(ai.id,async_sessionmaker(db.bind,expire_on_commit=False),Provider)
            await db.refresh(ai)
            data=CaptureCreate(project_id=project.id,client_record_id=uuid.uuid4().hex,raw_text='完成80方',
                occurrence_date='2026-10-01',input_channel='keyboard_voice',parse_run_id=ai.id,
                items=[dict(kind='quantity_report',description='完成80方',quantity='70',unit='m3',work_task_id=task.id)])
            original=await CaptureService.create(db,data,author)
            fields=original['items'][0]['field_origins']['fields']
            assert fields['quantity']=={'origin':'human_edit','proposed':'80','accepted':'70'}
            assert fields['description']['origin']=='ai_proposal'
            assert str(original['parse_run_id'])==str(ai.id)
            submitted=await CaptureService.act(db,original['id'],CaptureAction(expected_version=1,request_id=uuid.uuid4().hex,
                selected_item_ids=[original['items'][0]['id']],items=[CaptureItemInput(id=original['items'][0]['id'],**data.items[0].model_dump(exclude={'id'}))]),author)
            assert submitted['items'][0]['state']=='pending_review'
            assert submitted['items'][0]['confirmation_snapshot']['field_origins']['fields']['quantity']==fields['quantity']
            log=await db.get(DailyLog,submitted['items'][0]['daily_log_id'])
            assert log.quantity_done==70 and log.field_origin_snapshot['origin']=='human'
            assert log.field_origin_snapshot['ai_proposal']['fields']['quantity']==fields['quantity']
            assert await db.scalar(select(func.count()).select_from(ActualEntry))==0
            assert ai.output['items'][0]['quantity']=='80' # cited model result never overwritten
            from app.services.report_upgrade_sources_service import capture_upgrade_sources
            from app.core.time_utils import utcnow_naive
            sources=await capture_upgrade_sources(db,project_id=project.id,as_of=date(2026,10,1),fact_cutoff=utcnow_naive(),
                value_snapshot={'opening_ids':[]},physical_snapshot={},source_logs=[log])
            ai_source=next(source for source in sources if source['source_kind']=='ai_run')
            assert ai_source['source_id']==str(ai.id) and ai_source['data']['output']['items'][0]['quantity']=='80'
            assert ai_source['data']['usage'] is None
            assert next(source for source in sources if source['source_kind']=='capture_revision')['data']['snapshot']['items'][0]['quantity']=='70'
            duplicate=await AIRunService.create_capture(db,request(project),author)
            assert duplicate.input_snapshot['duplicate_suspects']==[original['id']]
            current_revision=(await db.execute(select(CaptureRevision).where(CaptureRevision.version==2))).scalar_one()
            saved_snapshot=current_revision.snapshot
            current_revision.snapshot={**saved_snapshot,'parse_run_id':str(uuid.uuid4())}
            await db.flush()
            from app.core.exceptions import ValidationException
            with pytest.raises(ValidationException,match='缺失、跨项目或超出截点'):
                await capture_upgrade_sources(db,project_id=project.id,as_of=date(2026,10,1),fact_cutoff=utcnow_naive(),
                    value_snapshot={'opening_ids':[]},physical_snapshot={},source_logs=[log])
            current_revision.snapshot=saved_snapshot;await db.flush()
            revision=(await db.execute(select(CaptureRevision).where(CaptureRevision.version==1))).scalar_one()
            assert revision.snapshot['items'][0]['quantity']=='70'
            summary=await CaptureService.view(db,await CaptureService.load(db,original['id'],viewer),summary=True)
            assert 'parse_run_id' not in summary and all('field_origins' not in item for item in summary['items'])
    asyncio.run(run())
