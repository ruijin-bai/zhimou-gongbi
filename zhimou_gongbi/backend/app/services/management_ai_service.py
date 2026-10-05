"""On-demand frozen management explanations; no report/issue/plan write or forecast."""
import copy
import json
from datetime import timezone,timedelta
from types import SimpleNamespace
from uuid import uuid5,NAMESPACE_URL
from sqlalchemy import select

from app.ai.factory import AIServiceFactory,AIServiceUnavailable
from app.core.permissions import assert_project_access,check_permission
from app.core.permission_codes import Permissions
from app.core.exceptions import ForbiddenException,NotFoundException,ConflictException,ValidationException
from app.core.time_utils import utcnow_naive
from app.models.ai_run import AIRun
from app.models.project import Project
from app.models.issue import Issue
from app.services.ai_run_service import AIRunService,run_view
from app.services.ai_narrative_service import SYSTEM_PROMPT,prompt_context
from app.services.capture_service import same,digest
from app.services.report_ledger_service import ReportLedgerService,content_digest,json_value
from app.services.report_narrative_evidence_service import build_context,validate_claims

PROMPT_VERSION='management-explanation-v1'
SCHEMA_VERSION='management-claims-v1'
MAX_OUTPUT_TOKENS=2400
SYSTEM=SYSTEM_PROMPT+'\n当前是管理事项解释，不是报告或审批。只能提出待核措施；不能指派责任、改变计划、量价、实绩、状态或生成完工预测。无记录或无照片不等于安全；没有照片不能告警、降级或产生补证任务。'


def prompt_for_management(snapshot):
    wire=prompt_context(snapshot['context'])
    wire['context_id']=wire.pop('report_id')
    return ('仅输出{"claims":[{"section":"summary|risks|next_plan","kind":"fact|proposal","text":"","fact_ids":[],"measurement_ids":[]}]}。'
        'summary至少一项；next_plan只能是有依据的待确认措施。fact文字留空，由程序显示冻结事实；量化事实必须选择完整measurement_id。'
        '以内部产值和已计算的物理偏差为主，必要时引用当前选择事项及计划来源。proposal不得写数量、币种、日期、天数或未经证实的因果结论。'
        '\n===== 冻结上下文 =====\n'+json.dumps(wire,ensure_ascii=False,separators=(',',':')))


def validate_management_output(content,snapshot):
    raw=json.loads(content)
    if not isinstance(raw,dict) or set(raw)!={'claims'} or not isinstance(raw['claims'],list): raise ValueError('invalid_claims')
    context=snapshot['context'];wire=prompt_context(context)
    facts={row['fact_id'] for row in wire['facts']};measures={row['measurement_id'] for row in wire['measurements']}
    for claim in raw['claims']:
        if (not isinstance(claim,dict) or not isinstance(claim.get('fact_ids',[]),list) or not isinstance(claim.get('measurement_ids',[]),list)
            or any(not isinstance(key,str) or key not in facts for key in claim.get('fact_ids',[]))
            or any(not isinstance(key,str) or key not in measures for key in claim.get('measurement_ids',[]))): raise ValueError('unprovided_reference')
    try: result=validate_claims(raw,context)
    except AIServiceUnavailable: raise ValueError('invalid_claims') from None
    result.pop('raw_model_output',None)
    result['grounding']={key:context[key] for key in ('context_sha256','ledger_sha256','as_of','fact_cutoff','limits')}
    result['grounding'].update(context_kind='management_snapshot',context_id=context['report_id'],
        reference_validation='passed',quantitative_validation='passed',advisory_only=True)
    result['unknowns']=context['unknowns']
    return result


class ManagementAIService:
    @staticmethod
    async def create(db,data,user):
        if not check_permission(user.role,Permissions.COCKPIT_MANAGE): raise ForbiddenException('仅管理岗位可生成管理解释')
        await assert_project_access(user,str(data.project_id),db)
        project=(await db.execute(select(Project).where(Project.id==str(data.project_id)).with_for_update())).scalar_one_or_none()
        if not project: raise NotFoundException('项目不存在')
        request_hash=digest(data.model_dump(mode='json',exclude={'request_id'}))
        previous=(await db.execute(select(AIRun).where(AIRun.project_id==project.id,AIRun.actor_id==user.id,
            AIRun.capability=='management_explain',AIRun.request_id==data.request_id))).scalar_one_or_none()
        if previous:
            if previous.request_sha256!=request_hash: raise ConflictException('同一AI请求标识已用于不同输入')
            return previous
        cutoff=data.fact_cutoff or utcnow_naive()
        if cutoff.tzinfo: cutoff=cutoff.astimezone(timezone.utc).replace(tzinfo=None)
        if cutoff>utcnow_naive()+timedelta(seconds=1): raise ValidationException('事实截点不能晚于当前已知时间')
        if bool(data.p6_import_id)!=bool(data.p6_task_id): raise ValidationException('P6解释须同时指定来源批次与内部作业')
        selected_issue=None
        if data.issue_id:
            selected_issue=await db.get(Issue,str(data.issue_id))
            if not selected_issue or not same(selected_issue.project_id,project.id): raise ForbiddenException('事项不属于当前项目')
            if selected_issue.created_at>cutoff or selected_issue.updated_at>cutoff:
                raise ConflictException('事项在所选截点之后有办理变化，请使用当前事项截点，不猜历史状态')
            if selected_issue.created_at.date()>data.as_of:
                raise ValidationException('所选事项在发生截点之后才被发现，请调整事项解释截点')
        ledger=await ReportLedgerService.capture(db,project_id=str(project.id),workpoint_id=None,
            start_date=data.as_of-timedelta(days=data.as_of.weekday()),as_of=data.as_of,fact_cutoff=cutoff)
        # Current issue states cannot masquerade as their state at an older cutoff.
        unknown_issue_states=[row['source_id'] for row in ledger['records'] if row['source_kind']=='issue' and str(row['data'].get('updated_at') or '')>cutoff.isoformat()]
        ledger['records']=[row for row in ledger['records'] if row['source_kind']!='issue' or (
            (not selected_issue or row['source_id']==str(selected_issue.id)) and
            str(row['data'].get('updated_at') or '')<=cutoff.isoformat())]
        if data.p6_import_id:
            ledger['records']=[row for row in ledger['records'] if row['source_kind'] not in ('p6_task','p6_import')]
        ledger['management_issue_state_gaps']=unknown_issue_states
        ledger.pop('content_sha256');ledger['content_sha256']=content_digest(ledger)
        identity=str(uuid5(NAMESPACE_URL,'management:'+ledger['content_sha256']+':'+str(data.issue_id)+':'+str(data.p6_import_id)+':'+str(data.p6_task_id)))
        context=build_context(SimpleNamespace(id=identity,project_id=project.id,workpoint_id=None,
            as_of=data.as_of,fact_cutoff=cutoff,revision_number=1,ledger_snapshot=ledger),'管理截点')
        context['context_kind']='management_snapshot'
        context['unknowns']=list(ledger.get('physical_progress',{}).get('data_gaps',[]))
        if unknown_issue_states:
            context['unknowns'].append('事项历史状态缺少截点依据')
            sha=ledger['content_sha256']
            context['facts'].append(dict(fact_id=f'management_gap:{sha}#issue_state_unknown',source_kind='management_gap',source_id=sha,
                field='issue_state_unknown',value='部分事项的办理状态晚于截点，历史状态不可判断；不等于已关闭或现场安全。',source_sha256=sha))
        assessment=None
        if data.p6_import_id:
            from app.services.p6_risk_service import assess
            assessment=json_value((await assess(db,project_id=str(project.id),import_id=str(data.p6_import_id),p6_task_id=str(data.p6_task_id),
                as_of=data.as_of,fact_cutoff=cutoff,limit=20)).model_dump(mode='json'))
            sha=content_digest(assessment)
            for field in ('task_code','task_name','headline','missing_inputs','manager_actions','evidence_refs','network','authority'):
                context['facts'].append(dict(fact_id=f'p6_assessment:{sha}#{field}',source_kind='p6_assessment',
                    source_id=sha,field=field,value=assessment[field],source_sha256=sha))
            context['unknowns'].extend(item for item in assessment['missing_inputs'] if not any(word in item for word in ('照片','影像','附件')))
        context.pop('context_sha256');context['context_sha256']=content_digest(context)
        try:
            provider=AIServiceFactory.create_provider();name,model=provider.get_provider_name(),provider.model
        except AIServiceUnavailable: name=model=None
        snapshot=dict(project_id=str(project.id),provider=name,model=model,prompt_version=PROMPT_VERSION,schema_version=SCHEMA_VERSION,
            context=context,frozen_ledger=ledger,p6_assessment=assessment,selection=data.model_dump(mode='json',exclude={'request_id'}))
        return await AIRunService.enqueue(db,project,user,data.request_id,request_hash,'management_explain',snapshot,
            SYSTEM,prompt_for_management(snapshot),PROMPT_VERSION,SCHEMA_VERSION,MAX_OUTPUT_TOKENS)

    @staticmethod
    async def list(db,project_id,as_of,user):
        if not check_permission(user.role,Permissions.COCKPIT_VIEW): raise ForbiddenException('没有管理解释读取权限')
        await assert_project_access(user,str(project_id),db)
        query=select(AIRun.id).where(AIRun.project_id==str(project_id),AIRun.capability=='management_explain',
            AIRun.state=='succeeded',AIRun.reused_run_id.is_(None))
        if as_of: query=query.where(AIRun.input_snapshot['selection']['as_of'].as_string()==as_of.isoformat())
        ids=(await db.execute(query.order_by(AIRun.finished_at.desc()).limit(5))).scalars().all()
        return [await ManagementAIService.view(db,value,user) for value in ids]

    @staticmethod
    async def view(db,run_id,user):
        if not check_permission(user.role,Permissions.COCKPIT_VIEW): raise ForbiddenException('没有管理解释读取权限')
        run=await db.get(AIRun,str(run_id))
        if not run or run.capability!='management_explain': raise NotFoundException('管理解释不存在')
        await assert_project_access(user,str(run.project_id),db)
        source=await db.get(AIRun,run.reused_run_id) if run.reused_run_id else run
        value=run_view(run)
        value.update(state=source.state,error_code=source.error_code,output=copy.deepcopy(source.output),
            finished_at=source.finished_at.isoformat()+'Z' if source.finished_at else None)
        value['source_trace']={key:getattr(source,key) for key in ('model','provider','input_sha256','prompt_version','schema_version','usage','attempts')}
        value['source_trace']['run_id']=str(source.id)
        if value['output']:
            value['output']['raw_model_output']=None
            # Readers receive checked narrative and hashes, never frozen raw inputs.
            if not check_permission(user.role,Permissions.COCKPIT_MANAGE):
                for claim in value['output']['claims']:
                    claim['references']=[{key:ref[key] for key in ('fact_id','source_kind','source_id','field','source_sha256')} for ref in claim['references']]
                    if claim['kind']=='fact' and not claim['measurements']: claim['text']='已冻结事项摘要；原记录由办理岗位查阅。'
                value['output']['summary']='\n'.join(c['text'] for c in value['output']['claims'] if c['section']=='summary')
                value['output']['risks']=[c['text'] for c in value['output']['claims'] if c['section']=='risks']
                value['output']['next_plan']='\n'.join(c['text'] for c in value['output']['claims'] if c['section']=='next_plan')
        value['selection']=run.input_snapshot['selection']
        value['context_kind']='management_snapshot'
        return value
