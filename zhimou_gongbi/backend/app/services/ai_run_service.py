"""Project-scoped explicit requests, immutable results and conservative reservations."""
from sqlalchemy import select, func, case
from app.ai.factory import AIServiceFactory, AIServiceUnavailable
from app.models.ai_run import AIRun, AIProjectBudget
from app.models.project import Project
from app.models.workpoint import Workpoint
from app.models.capture_record import CaptureRecord
from app.models.fact_ledger import WorkTask, WorkTaskStatus
from app.core.permissions import assert_project_access, check_permission
from app.core.permission_codes import Permissions
from app.core.exceptions import ForbiddenException, ConflictException, NotFoundException, AppException, ValidationException
from app.core.time_utils import utcnow_naive, project_date, project_day_bounds
from app.services.capture_service import digest, same
from app.services.capture_ai_validation import PROMPT_VERSION, SCHEMA_VERSION, SYSTEM, prompt_for

MAX_OUTPUT_TOKENS = 2000


def run_view(run):
    return {key: (str(getattr(run,key)) if getattr(run,key) is not None else None)
        for key in ('id','project_id','actor_id','reused_run_id')} | {
        key:getattr(run,key) for key in ('capability','request_id','state','error_code','attempts',
            'elapsed_ms','usage','output','provider','model','prompt_version','schema_version','input_sha256')
    } | {'created_at':run.created_at.isoformat(), 'finished_at':run.finished_at.isoformat() if run.finished_at else None}


class AIRunService:
    @staticmethod
    async def load(db, run_id, user):
        run = await db.get(AIRun,str(run_id))
        if not run: raise NotFoundException('AI运行不存在')
        await assert_project_access(user,str(run.project_id),db)
        if not same(run.actor_id,user.id) and not check_permission(user.role,Permissions.DAILY_LOGS_APPROVE):
            raise ForbiddenException('仅本人及本项目复核岗位可读取采集AI运行')
        return run

    @staticmethod
    async def budget(db, project, now=None):
        if not project.timezone:
            raise ValidationException('项目时区待配置，AI日额度暂不可计算；人工流程仍可用')
        policy = await db.get(AIProjectBudget,project.id)
        now = now or utcnow_naive()
        from zoneinfo import ZoneInfoNotFoundError
        try:
            day=project_date(now,project.timezone)
            start,end = project_day_bounds(day,project.timezone)
        except (ZoneInfoNotFoundError,TypeError,ValueError):
            raise ValidationException('项目时区无效，AI日额度暂不可计算；人工流程仍可用') from None
        accounting_time=func.coalesce(AIRun.started_at,AIRun.created_at)
        calls,tokens = (await db.execute(select(func.coalesce(func.sum(AIRun.calls_reserved),0),
            func.coalesce(func.sum(AIRun.tokens_reserved),0)).where(AIRun.project_id==project.id,
                accounting_time>=start,accounting_time<end))).one()
        return {'enabled':policy.enabled if policy else True,'version':policy.version if policy else 0,
            'daily_calls':policy.daily_calls if policy else 40,
            'daily_reserved_tokens':policy.daily_reserved_tokens if policy else 100000,
            'used_calls_or_reservations':calls,'reserved_tokens':tokens,
            'day':day.isoformat(),'timezone':project.timezone,
            'token_basis':'实际usage已知则使用；未知时按提示UTF8字节加输出上限保守预留，不代表实际消费'}

    @staticmethod
    async def update_budget(db,project_id,data,user):
        if not check_permission(user.role,Permissions.COCKPIT_MANAGE): raise ForbiddenException('没有项目AI预算配置权限')
        await assert_project_access(user,str(project_id),db)
        project = (await db.execute(select(Project).where(Project.id==str(project_id)).with_for_update())).scalar_one_or_none()
        if not project: raise NotFoundException('项目不存在')
        policy = await db.get(AIProjectBudget,project.id)
        if data.expected_version != (policy.version if policy else 0): raise ConflictException('AI预算已更新，请刷新')
        if not policy:
            policy=AIProjectBudget(project_id=project.id,changed_by=user.id,version=0)
            db.add(policy)
        policy.enabled=data.enabled
        policy.daily_calls=data.daily_calls
        policy.daily_reserved_tokens=data.daily_reserved_tokens
        policy.version+=1
        policy.changed_by=user.id
        policy.changed_at=utcnow_naive()
        await db.flush()
        return await AIRunService.budget(db,project)

    @staticmethod
    async def create_capture(db,data,user):
        if not check_permission(user.role,Permissions.DAILY_LOGS_CREATE): raise ForbiddenException('没有采集权限')
        await assert_project_access(user,str(data.project_id),db)
        project=(await db.execute(select(Project).where(Project.id==str(data.project_id)).with_for_update())).scalar_one_or_none()
        if not project: raise NotFoundException('项目不存在')
        request_hash=digest(data.model_dump(mode='json',exclude={'request_id'}))
        previous=(await db.execute(select(AIRun).where(AIRun.project_id==project.id,AIRun.actor_id==user.id,
            AIRun.capability=='capture_extract',AIRun.request_id==data.request_id))).scalar_one_or_none()
        if previous:
            if previous.request_sha256!=request_hash: raise ConflictException('同一AI请求标识已用于不同输入')
            return previous
        if data.workpoint_id:
            point=await db.get(Workpoint,str(data.workpoint_id))
            if not point or not same(point.project_id,project.id): raise ForbiddenException('施工部位不属于当前项目')
        query=select(WorkTask,Workpoint.location).join(Workpoint,WorkTask.workpoint_id==Workpoint.id).where(
            WorkTask.project_id==project.id,Workpoint.project_id==project.id,WorkTask.status==WorkTaskStatus.open)
        if data.workpoint_id: query=query.where(WorkTask.workpoint_id==str(data.workpoint_id))
        rows=(await db.execute(query.order_by(case((WorkTask.owner_id==user.id,0),else_=1),
            WorkTask.updated_at.desc(),WorkTask.id).limit(20))).all()
        tasks=[{'id':str(task.id),'workpoint_id':str(task.workpoint_id),'process':task.process_name or task.process_code,
            'unit':task.unit,'location':location,'assigned':same(task.owner_id,user.id),
            'updated_at':task.updated_at.isoformat()} for task,location in rows]
        try:
            provider=AIServiceFactory.create_provider()
            provider_name=provider.get_provider_name()
            model=provider.model
        except AIServiceUnavailable:
            provider_name=model=None
        snapshot={'raw_text':data.raw_text,'occurrence_date':data.occurrence_date.isoformat(),
            'project_id':str(project.id),'timezone':project.timezone,'tasks':tasks,
            'provider':provider_name,'model':model,'prompt_version':PROMPT_VERSION,'schema_version':SCHEMA_VERSION}
        snapshot['duplicate_suspects']=[str(value) for value in (await db.execute(select(CaptureRecord.id).where(
            CaptureRecord.project_id==project.id,CaptureRecord.created_by==user.id,CaptureRecord.status=='committed',
            CaptureRecord.occurrence_date==data.occurrence_date,CaptureRecord.raw_text==data.raw_text)
            .order_by(CaptureRecord.created_at.desc()).limit(3))).scalars()]
        return await AIRunService.enqueue(db,project,user,data.request_id,request_hash,'capture_extract',snapshot,
            SYSTEM,prompt_for(snapshot),PROMPT_VERSION,SCHEMA_VERSION,MAX_OUTPUT_TOKENS)

    @staticmethod
    async def enqueue(db,project,user,request_id,request_hash,capability,snapshot,system,prompt,prompt_version,schema_version,max_output_tokens,*,extra_input_reservation=0):
        """Caller holds the project row lock and validates scope before enqueueing."""
        previous=(await db.execute(select(AIRun).where(AIRun.project_id==project.id,AIRun.actor_id==user.id,
            AIRun.capability==capability,AIRun.request_id==request_id))).scalar_one_or_none()
        if previous:
            if previous.request_sha256!=request_hash: raise ConflictException('同一AI请求标识已用于不同输入')
            return previous
        input_hash=digest(snapshot)
        cached=(await db.execute(select(AIRun).where(AIRun.project_id==project.id,AIRun.actor_id==user.id,
            AIRun.capability==capability,AIRun.input_sha256==input_hash,
            AIRun.state.in_(['queued','running','succeeded']),AIRun.reused_run_id.is_(None)).order_by(AIRun.created_at).limit(1))).scalar_one_or_none()
        reservation=2*(len((system+prompt).encode('utf-8'))+max_output_tokens+extra_input_reservation)
        budget=await AIRunService.budget(db,project)
        if not cached and (not budget['enabled'] or budget['used_calls_or_reservations']+2>budget['daily_calls']
            or budget['reserved_tokens']+reservation>budget['daily_reserved_tokens']):
            raise AppException('项目AI日额度已用完，仍可人工填写',code=429,data={'error_code':'quota_exceeded'})
        run=AIRun(project_id=project.id,actor_id=user.id,capability=capability,request_id=request_id,
            request_sha256=request_hash,input_sha256=input_hash,input_snapshot=snapshot,provider=snapshot.get('provider'),model=snapshot.get('model'),
            prompt_version=prompt_version,prompt_sha256=digest({'system':system,'prompt':prompt}),schema_version=schema_version,
            calls_reserved=0 if cached else 2,tokens_reserved=0 if cached else reservation,
            reused_run_id=cached.id if cached else None,state=cached.state if cached else 'queued',
            output=cached.output if cached else None,finished_at=cached.finished_at if cached else None,attempts=0)
        db.add(run)
        await db.flush()
        return run

    @staticmethod
    async def refreshed(db,run):
        if run.reused_run_id:
            source=await db.get(AIRun,run.reused_run_id)
            return run_view(run) | {key:getattr(source,key) for key in ('state','error_code','output','finished_at') if key!='finished_at'} | {
                'finished_at':source.finished_at.isoformat() if source.finished_at else None}
        return run_view(run)
