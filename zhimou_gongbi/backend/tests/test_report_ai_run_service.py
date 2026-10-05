"""Shared durable report runs, synthetic provider, isolated DB; no true AI accuracy."""
import asyncio
import json
from uuid import uuid4
import pytest
from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import async_sessionmaker
from app.ai.base_provider import TextCompletion
from app.core.exceptions import ConflictException,ForbiddenException,AppException,ValidationException
from app.models.ai_run import AIRun
from app.models.fact_ledger import ActualEntry
from app.models.report import ReportStatus
from app.schemas.ai_run import ReportAIRequest,AIBudgetUpdate
from app.services.ai_run_service import AIRunService
from app.services.ai_run_scheduler import execute
from app.services.report_ai_run_service import ReportAIRunService,validate_report_output
from app.services.ai_narrative_service import prompt_context
from tests.test_report_narrative_evidence import world,context_for,valid,install,Provider


def request(w,**changes):
    return ReportAIRequest(project_id=w.project.id,report_id=w.report.id,report_kind=w.kind,
        expected_version=w.report.version,request_id=uuid4().hex).model_copy(update=changes)


class ProtocolProvider(Provider):
    async def complete_text_result(self,prompt,system,**kwargs):
        assert kwargs['max_tokens']==2400 and kwargs['json_object'] is True
        assert '内部产值' in prompt and '冻结' in system
        content=await self.complete_text(prompt)
        return TextCompletion(content,{'total_tokens':168},self.model,'stop')


def test_bounded_model_catalogue_cannot_cite_unprovided_record_and_preserves_full_context():
    import copy
    context=dict(schema_version=2,context_sha256='frozen',report_id='report',revision_number=1,period_label='周',as_of='2026-10-04',fact_cutoff='2026-10-05',limits=[],measurements=[],
        facts=[dict(fact_id=f'issue:{index}#description',field='description',source_kind='issue',value='合成长原文'*1000,source_sha256='retained') for index in range(100)])
    original=copy.deepcopy(context)
    wire=prompt_context(context)
    assert len(json.dumps(wire,ensure_ascii=False,separators=(',',':')).encode('utf-8'))<=20000
    assert len(wire['facts'])<100 and context==original
    omitted=next(row['fact_id'] for row in context['facts'] if row['fact_id'] not in {row['fact_id'] for row in wire['facts']})
    with pytest.raises(ValueError,match='unprovided_reference'):
        validate_report_output(json.dumps({'claims':[dict(section='summary',kind='fact',text='',fact_ids=[omitted],measurement_ids=[])]}),{'context':context})


@pytest.mark.parametrize('kind',['weekly','monthly'])
def test_stable_receipts_no_automatic_attach_usage_and_idempotent_attach(monkeypatch,kind):
    async def scenario():
        async with world(kind) as w:
            original=w.report.progress
            provider=ProtocolProvider(valid(context_for(w)))
            install(monkeypatch,provider)
            data=request(w)
            first=await ReportAIRunService.create(w.db,data,w.pm)
            assert (await ReportAIRunService.create(w.db,data,w.pm)).id==first.id
            with pytest.raises(ConflictException):
                await ReportAIRunService.create(w.db,data.model_copy(update={'expected_version':99}),w.pm)
            alias=await ReportAIRunService.create(w.db,request(w),w.pm)
            assert alias.reused_run_id==first.id and alias.calls_reserved==alias.tokens_reserved==0
            await w.db.commit()
            await execute(first.id,async_sessionmaker(w.db.bind,expire_on_commit=False),lambda:provider)
            await w.db.refresh(first); await w.db.refresh(w.report)
            assert first.state=='succeeded' and first.usage=={'total_tokens':168} and len(provider.prompts)==1
            assert w.report.ai_narrative is None and w.report.progress==original and w.report.version==1
            attached=await ReportAIRunService.attach(w.db,alias.id,1,w.pm)
            assert attached['report_version']==2 and attached['narrative']['run_id']==str(first.id)
            assert attached['narrative']['ai_trace']['input_sha256']==first.input_sha256
            assert (await ReportAIRunService.attach(w.db,first.id,1,w.pm))==attached
            assert w.report.version==2 and w.report.progress==original
            # Manual body changes do not cause a second paid call for identical model input.
            w.report.progress='新人工段落'; w.report.version+=1; await w.db.flush()
            reused=await ReportAIRunService.create(w.db,request(w),w.pm)
            assert reused.reused_run_id==first.id and reused.calls_reserved==0
            assert await w.db.scalar(select(func.count()).select_from(ActualEntry))==1
    asyncio.run(scenario())


@pytest.mark.parametrize('case',['invalid','stale_version','changed_facts','submitted','cross_actor'])
def test_failures_keep_original_ai_and_manual_body(monkeypatch,case):
    async def scenario():
        async with world() as w:
            output=valid(context_for(w)) if case!='invalid' else {'claims':[{'section':'summary','kind':'fact','text':'新增999USD','fact_ids':[]}]}
            provider=ProtocolProvider(output); install(monkeypatch,provider)
            old=json.dumps({'summary':'保留旧建议'},ensure_ascii=False); w.report.ai_narrative=old
            run=await ReportAIRunService.create(w.db,request(w),w.pm)
            await w.db.commit()
            await execute(run.id,async_sessionmaker(w.db.bind,expire_on_commit=False),lambda:provider)
            await w.db.refresh(run)
            if case=='invalid': assert run.state=='failed' and run.error_code=='invalid_output' and run.attempts==1
            else: assert run.state=='succeeded'
            if case=='stale_version': w.report.version+=1
            if case=='submitted': w.report.status=ReportStatus.submitted
            if case=='changed_facts': w.report.revision_number+=1
            if case=='cross_actor': w.tech.role=w.pm.role
            await w.db.flush()
            with pytest.raises((ConflictException,ForbiddenException)):
                await ReportAIRunService.attach(w.db,run.id,1,w.tech if case=='cross_actor' else w.pm)
            assert w.report.ai_narrative==old and w.report.progress=='人工进展原稿'
    asyncio.run(scenario())


@pytest.mark.parametrize('timezone',[None,'INVALID/Timezone'])
def test_unknown_timezone_reports_configuration_gap_without_guess_or_model_call(monkeypatch,timezone):
    async def scenario():
        async with world() as w:
            provider=ProtocolProvider(valid(context_for(w))); install(monkeypatch,provider)
            w.project.timezone=timezone; await w.db.flush()
            with pytest.raises(ValidationException,match='时区'):
                await ReportAIRunService.create(w.db,request(w),w.pm)
            assert provider.prompts==[] and w.report.progress=='人工进展原稿'
    asyncio.run(scenario())


def test_scope_permission_and_disabled_quota_keep_manual_report(monkeypatch):
    async def scenario():
        async with world() as w:
            install(monkeypatch,ProtocolProvider(valid(context_for(w))))
            with pytest.raises(ForbiddenException): await ReportAIRunService.create(w.db,request(w),w.tech)
            with pytest.raises(ForbiddenException):
                await ReportAIRunService.create(w.db,request(w,project_id=w.other.id),w.pm)
            await AIRunService.update_budget(w.db,w.project.id,AIBudgetUpdate(expected_version=0,enabled=False,
                daily_calls=0,daily_reserved_tokens=0),w.pm)
            with pytest.raises(AppException) as failed: await ReportAIRunService.create(w.db,request(w),w.pm)
            assert failed.value.code==429 and failed.value.data['error_code']=='quota_exceeded'
            assert await w.db.scalar(select(func.count()).select_from(AIRun))==0
            assert w.report.progress=='人工进展原稿'
    asyncio.run(scenario())
