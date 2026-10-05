"""On-demand management proposals and reader privacy; isolated, synthetic provider."""
import asyncio
import json
from uuid import uuid4
from datetime import timedelta
import pytest
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.ai.factory import AIServiceFactory
from app.ai.base_provider import TextCompletion
from app.core.exceptions import ForbiddenException,ValidationException,ConflictException,NotFoundException
from app.models import User,UserRole,UserProjectLink
from app.models.report import WeeklyReport
from app.models.fact_ledger import ActualEntry
from app.models.issue import Issue
from app.schemas.ai_run import ManagementAIRequest
from app.services.management_ai_service import ManagementAIService,validate_management_output
from app.services.ai_run_scheduler import execute
from app.services.report_ledger_service import content_digest
from app.core.time_utils import utcnow_naive
from tests.test_report_narrative_evidence import world,END,CUTOFF


def request(w,**changes):
    return ManagementAIRequest(project_id=w.project.id,request_id=uuid4().hex,as_of=END,fact_cutoff=CUTOFF).model_copy(update=changes)


class Provider:
    model='test-only'
    def get_provider_name(self): return 'test-only'
    async def complete_text_result(self,prompt,system,**kwargs):
        wire=json.loads(prompt.split('===== 冻结上下文 =====',1)[1])
        assert wire['context_id'] and 'report_id' not in wire and '改变计划' in system
        measure=wire['measurements'][0]['measurement_id']
        return TextCompletion(json.dumps({'claims':[dict(section='summary',kind='fact',text='',fact_ids=[],measurement_ids=[measure]),
            dict(section='next_plan',kind='proposal',text='建议核对剩余工作和交接安排。',fact_ids=[],measurement_ids=[measure])]}),None,self.model,'stop')


def test_frozen_management_run_has_no_report_or_fact_write_and_reader_redaction(monkeypatch):
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider)
    async def scenario():
        async with world() as w:
            viewer=User(username=uuid4().hex,password_hash='test-only',full_name='合成领导',role=UserRole.viewer)
            w.db.add(viewer);await w.db.flush();w.db.add(UserProjectLink(user_id=viewer.id,project_id=w.project.id));await w.db.flush()
            original_reports=await w.db.scalar(select(func.count()).select_from(WeeklyReport))
            original_entries=await w.db.scalar(select(func.count()).select_from(ActualEntry))
            data=request(w);run=await ManagementAIService.create(w.db,data,w.pm)
            assert (await ManagementAIService.create(w.db,data,w.pm)).id==run.id
            with pytest.raises(ConflictException): await ManagementAIService.create(w.db,data.model_copy(update={'as_of':END-timedelta(days=1)}),w.pm)
            alias=await ManagementAIService.create(w.db,request(w),w.pm)
            assert alias.reused_run_id==run.id and alias.calls_reserved==0
            ledger=dict(run.input_snapshot['frozen_ledger']);sha=ledger.pop('content_sha256')
            assert content_digest(ledger)==sha
            await w.db.commit();await execute(run.id,async_sessionmaker(w.db.bind,expire_on_commit=False),Provider)
            await w.db.refresh(run);assert run.state=='succeeded' and run.usage is None
            manager=await ManagementAIService.view(w.db,alias.id,w.pm)
            reader=await ManagementAIService.view(w.db,alias.id,viewer)
            assert reader['context_kind']=='management_snapshot' and reader['output']['grounding']['advisory_only']
            assert '待确认措施' in reader['output']['next_plan']
            assert all('value' not in ref for claim in reader['output']['claims'] for ref in claim['references'])
            assert all('input_snapshot' not in value for value in (manager,reader))
            assert reader['output']['raw_model_output'] is None
            assert (await ManagementAIService.list(w.db,w.project.id,END,viewer))[0]['id']==str(run.id)
            assert await ManagementAIService.list(w.db,w.project.id,END-timedelta(days=1),viewer)==[]
            assert await w.db.scalar(select(func.count()).select_from(WeeklyReport))==original_reports
            assert await w.db.scalar(select(func.count()).select_from(ActualEntry))==original_entries
    asyncio.run(scenario())


def test_selected_issue_keeps_version_and_refuses_later_state(monkeypatch):
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider)
    async def scenario():
        async with world() as w:
            issue=Issue(project_id=w.project.id,created_by=w.tech.id,title='合成文字线索',risk_level='high',
                created_at=CUTOFF-timedelta(days=2),updated_at=CUTOFF-timedelta(days=1),version=3)
            w.db.add(issue);await w.db.flush()
            run=await ManagementAIService.create(w.db,request(w,issue_id=issue.id),w.pm)
            frozen=[row for row in run.input_snapshot['frozen_ledger']['records'] if row['source_kind']=='issue']
            assert len(frozen)==1 and frozen[0]['data']['version']==3
            assert issue.version==3 and issue.status.value=='open'
            issue.updated_at=CUTOFF+timedelta(seconds=1);await w.db.flush()
            with pytest.raises(ConflictException): await ManagementAIService.create(w.db,request(w,issue_id=issue.id),w.pm)
            unselected=await ManagementAIService.create(w.db,request(w),w.pm)
            assert not [row for row in unselected.input_snapshot['frozen_ledger']['records'] if row['source_kind']=='issue']
            assert '事项历史状态缺少截点依据' in unselected.input_snapshot['context']['unknowns']
    asyncio.run(scenario())


def test_selected_p6_keeps_original_batch_paths_and_calendar_unknowns(monkeypatch):
    from tests.test_p6_risk_explanations import risk_world,AS_OF,CUTOFF as P6_CUTOFF
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider)
    async def scenario(w):
        w['project'].timezone='Africa/Lagos';await w['db'].flush()
        data=ManagementAIRequest(project_id=w['project'].id,request_id=uuid4().hex,as_of=AS_OF,fact_cutoff=P6_CUTOFF,
            p6_import_id=w['plan'].id,p6_task_id=w['a'].id)
        run=await ManagementAIService.create(w['db'],data,w['reviewer'])
        selected=run.input_snapshot['p6_assessment']
        assert selected['import_id']==str(w['plan'].id) and selected['p6_task_id']==str(w['a'].id)
        assert selected['evidence_refs']['source_sha256']=='a'*64 and selected['network']
        assert run.input_snapshot['context']['unknowns']
        assert not [row for row in run.input_snapshot['frozen_ledger']['records'] if row['source_kind'] in ('p6_task','p6_import')]
        refs=[row for row in run.input_snapshot['context']['facts'] if row['source_kind']=='p6_assessment']
        assert refs and all(row['source_sha256']==content_digest(selected) for row in refs)
        with pytest.raises(NotFoundException) as missing:
            await ManagementAIService.create(w['db'],data.model_copy(update={'request_id':uuid4().hex,'p6_task_id':w['later'].id}),w['reviewer'])
        assert '不属于所选批次' in str(missing.value)
    asyncio.run(risk_world(scenario))


def test_permission_scope_future_and_partial_plan_selection_refused(monkeypatch):
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider)
    async def scenario():
        async with world() as w:
            with pytest.raises(ForbiddenException): await ManagementAIService.create(w.db,request(w),w.tech)
            with pytest.raises(ForbiddenException): await ManagementAIService.create(w.db,request(w,project_id=w.other.id),w.pm)
            with pytest.raises(ValidationException): await ManagementAIService.create(w.db,request(w,fact_cutoff=utcnow_naive()+timedelta(days=1)),w.pm)
            with pytest.raises(ValidationException): await ManagementAIService.create(w.db,request(w,p6_task_id=uuid4()),w.pm)
            with pytest.raises(ForbiddenException): await ManagementAIService.create(w.db,request(w,issue_id=uuid4()),w.pm)
    asyncio.run(scenario())


def test_free_prose_forecast_and_false_numeric_fact_rejected(monkeypatch):
    monkeypatch.setattr(AIServiceFactory,'create_provider',Provider)
    async def scenario():
        async with world() as w:
            run=await ManagementAIService.create(w.db,request(w),w.pm)
            measure=run.input_snapshot['context']['measurements'][0]['measurement_id']
            for text in ('必须延误十四天','预计完工下月','进度64%','增加两台设备'):
                raw={'claims':[dict(section='summary',kind='proposal',text=text,fact_ids=[],measurement_ids=[measure])]}
                with pytest.raises(ValueError): validate_management_output(json.dumps(raw),run.input_snapshot)
    asyncio.run(scenario())
