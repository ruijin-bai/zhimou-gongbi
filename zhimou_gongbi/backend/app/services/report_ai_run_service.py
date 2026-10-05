"""Explicit report proposals with shared quota/receipts; manual body stays human."""
import copy
import json
from sqlalchemy import select

from app.ai.factory import AIServiceFactory, AIServiceUnavailable
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException
from app.core.permissions import assert_project_access, check_permission
from app.core.permission_codes import Permissions
from app.models.ai_run import AIRun
from app.models.project import Project
from app.models.report import WeeklyReport, MonthlyReport, ReportStatus
from app.services.ai_run_service import AIRunService
from app.services.capture_service import same, digest
from app.services.ai_narrative_service import SYSTEM_PROMPT, USER_TEMPLATE, prompt_context
from app.services.report_narrative_evidence_service import build_context, validate_claims, grounding
from app.services.report_service import _assert_submission_sources, _narrative_period

PROMPT_VERSION='value-report-narrative-v3'
SCHEMA_VERSION='report-claims-v3'
MAX_OUTPUT_TOKENS=2400


def prompt_for_report(snapshot):
    return USER_TEMPLATE.format(period='周' if snapshot['report_kind']=='weekly' else '月',
        context_json=json.dumps(prompt_context(snapshot['context']),ensure_ascii=False,separators=(',',':')))


def validate_report_output(content,snapshot):
    raw=json.loads(content)  # strict JSON; no embedded text or model-side authority
    if not isinstance(raw,dict) or set(raw)!={'claims'}: raise ValueError('invalid_claims')
    context=snapshot['context']
    wire=prompt_context(context)
    allowed_facts={row['fact_id'] for row in wire['facts']}
    allowed_measures={row['measurement_id'] for row in wire['measurements']}
    if not isinstance(raw.get('claims'),list): raise ValueError('invalid_claims')
    for claim in raw['claims']:
        if (not isinstance(claim,dict) or not isinstance(claim.get('fact_ids',[]),list) or not isinstance(claim.get('measurement_ids',[]),list)
                or any(not isinstance(key,str) or key not in allowed_facts for key in claim.get('fact_ids',[]))
                or any(not isinstance(key,str) or key not in allowed_measures for key in claim.get('measurement_ids',[]))):
            raise ValueError('unprovided_reference')
    try: result=validate_claims(raw,context)
    except AIServiceUnavailable: raise ValueError('invalid_claims') from None
    result.update(period_label=context['period_label'],daily_log_count=context['daily_log_count'],grounding=grounding(context))
    return result


def model_for(kind):
    return WeeklyReport if kind=='weekly' else MonthlyReport


def require_edit(user):
    if not check_permission(user.role,Permissions.REPORTS_EDIT): raise ForbiddenException('没有报告AI生成权限')


class ReportAIRunService:
    @staticmethod
    async def legacy_generate(db,report_id,kind,user):
        """Retained endpoint shares reservations/locks; new UI uses durable async keys."""
        import asyncio
        import time
        from sqlalchemy.ext.asyncio import async_sessionmaker
        from app.schemas.ai_run import ReportAIRequest
        from app.services.ai_run_scheduler import execute
        from app.core.exceptions import AppException
        report=await db.get(model_for(kind),str(report_id))
        if not report: raise NotFoundException('报告不存在')
        data=ReportAIRequest(project_id=report.project_id,report_id=report.id,report_kind=kind,
            expected_version=report.version,request_id=f'legacy-{kind}-{report.id}-{report.version}')
        run=await ReportAIRunService.create(db,data,user)
        version=report.version
        await db.commit()
        began=time.monotonic()
        await execute(run.reused_run_id or run.id,async_sessionmaker(db.bind,expire_on_commit=False))
        while True:
            source=await db.get(AIRun,run.reused_run_id or run.id)
            await db.refresh(source)
            if source.state in ('succeeded','failed'): break
            if time.monotonic()-began>=30:
                raise AppException('AI仍在排队或处理，请回读原运行；人工稿保留',code=409,data={'run_id':str(run.id)})
            await asyncio.sleep(.25)
        if source.state=='failed':
            raise AIServiceUnavailable('AI生成失败；旧AI与人工稿保留，可从新版入口重试')
        attached=await ReportAIRunService.attach(db,run.id,version,user)
        return attached['narrative']

    @staticmethod
    async def create(db,data,user):
        require_edit(user)
        await assert_project_access(user,str(data.project_id),db)
        project=(await db.execute(select(Project).where(Project.id==str(data.project_id)).with_for_update())).scalar_one_or_none()
        if not project: raise NotFoundException('项目不存在')
        request_hash=digest(data.model_dump(mode='json',exclude={'request_id'}))
        previous=(await db.execute(select(AIRun).where(AIRun.project_id==project.id,AIRun.actor_id==user.id,
            AIRun.capability=='report_narrative',AIRun.request_id==data.request_id))).scalar_one_or_none()
        if previous:
            if previous.request_sha256!=request_hash: raise ConflictException('同一AI请求标识已用于不同输入')
            return previous
        report=await db.get(model_for(data.report_kind),str(data.report_id))
        if not report: raise NotFoundException('报告不存在')
        if not same(report.project_id,project.id): raise ForbiddenException('报告不属于当前项目')
        if report.status!=ReportStatus.draft: raise ConflictException('已提交报告不可生成AI建议，请先创建修订')
        if report.version!=data.expected_version: raise ConflictException('报告版本已变化，请刷新')
        await _assert_submission_sources(db,data.report_kind,str(report.id))
        context=build_context(report,_narrative_period(report,data.report_kind))
        try:
            provider=AIServiceFactory.create_provider()
            provider_name,model=provider.get_provider_name(),provider.model
        except AIServiceUnavailable: provider_name=model=None
        snapshot=dict(project_id=str(project.id),report_id=str(report.id),report_kind=data.report_kind,context=context,
            provider=provider_name,model=model,prompt_version=PROMPT_VERSION,schema_version=SCHEMA_VERSION)
        return await AIRunService.enqueue(db,project,user,data.request_id,request_hash,'report_narrative',snapshot,
            SYSTEM_PROMPT,prompt_for_report(snapshot),PROMPT_VERSION,SCHEMA_VERSION,MAX_OUTPUT_TOKENS)

    @staticmethod
    async def attach(db,run_id,expected_version,user):
        require_edit(user)
        requested=await AIRunService.load(db,run_id,user)
        if requested.capability!='report_narrative' or not same(requested.actor_id,user.id):
            raise ForbiddenException('仅生成本人报告建议可附入报告')
        run=await db.get(AIRun,requested.reused_run_id) if requested.reused_run_id else requested
        if run.state!='succeeded' or not run.output: raise ConflictException('AI建议尚未成功，人工稿仍可用')
        snapshot=run.input_snapshot
        report=(await db.execute(select(model_for(snapshot['report_kind'])).where(model_for(snapshot['report_kind']).id==snapshot['report_id'])
            .execution_options(populate_existing=True).with_for_update())).scalar_one_or_none()
        if not report or not same(report.project_id,run.project_id): raise ForbiddenException('报告不存在或项目不一致')
        if report.status!=ReportStatus.draft: raise ConflictException('已提交报告不可附入新AI建议，请先创建修订')
        context=build_context(report,_narrative_period(report,snapshot['report_kind']))
        if context['context_sha256']!=snapshot['context']['context_sha256']: raise ConflictException('冻结报告依据已变化，原AI结果保留但未附入')
        await _assert_submission_sources(db,snapshot['report_kind'],str(report.id))
        result=copy.deepcopy(run.output)
        result.update(run_id=str(run.id),model=run.model,provider=run.provider,generated_at=run.finished_at.isoformat()+'Z',
            ai_trace=dict(run_id=str(run.id),input_sha256=run.input_sha256,prompt_version=run.prompt_version,
                schema_version=run.schema_version,usage=run.usage,attempts=run.attempts))
        # Lost attach responses are replayable even after their own version increment.
        try: previous=json.loads(report.ai_narrative) if report.ai_narrative else None
        except (ValueError,TypeError): previous=None
        if previous==result:
            return {'narrative':result,'report_version':report.version}
        if report.version!=expected_version: raise ConflictException('生成期间报告已修改，结果保留但未附入，请刷新核对')
        report.ai_narrative=json.dumps(result,ensure_ascii=False)
        report.version+=1
        await db.flush()
        return {'narrative':result,'report_version':report.version}
