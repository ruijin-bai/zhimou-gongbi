"""Recover explicitly queued requests; bounded workers, no automatic new AI requests."""
import asyncio
import logging
import time
from datetime import timedelta
import httpx
from sqlalchemy import select, func, update
from app.database import async_session_factory
from app.models.ai_run import AIRun
from app.models.project import Project
from app.models.user import User
from app.ai.factory import AIServiceFactory, AIServiceUnavailable
from app.services.capture_ai_validation import SYSTEM, prompt_for, validate_capture_output
from app.services.ai_run_service import MAX_OUTPUT_TOKENS,AIRunService
from app.core.time_utils import utcnow_naive,project_date
from app.core.exceptions import AppException
from app.services.capture_service import digest

logger=logging.getLogger(__name__)
_schedulers={}
HARD_TIMEOUT_SECONDS=30


async def claim(db,run_id):
    run=await db.get(AIRun,str(run_id))
    if not run or run.reused_run_id or run.state!='queued': return None
    # Per-user then per-project locks serialize claims across multiple server processes.
    await db.execute(select(User.id).where(User.id==run.actor_id).with_for_update())
    await db.execute(select(Project.id).where(Project.id==run.project_id).with_for_update())
    await db.refresh(run)
    if run.state!='queued': return None
    active=select(AIRun).where(AIRun.state=='running',AIRun.reused_run_id.is_(None))
    actor_count=await db.scalar(select(func.count()).select_from(active.where(AIRun.actor_id==run.actor_id).subquery()))
    project_count=await db.scalar(select(func.count()).select_from(active.where(AIRun.project_id==run.project_id).subquery()))
    if actor_count>=1 or project_count>=2: return None
    now=utcnow_naive()
    project=await db.get(Project,run.project_id)
    try:
        budget=await AIRunService.budget(db,project,now=now)
        allocated_today=project_date(run.created_at,project.timezone)==project_date(now,project.timezone)
        extra_calls=0 if allocated_today else run.calls_reserved
        extra_tokens=0 if allocated_today else run.tokens_reserved
        allowed=budget['enabled'] and budget['used_calls_or_reservations']+extra_calls<=budget['daily_calls'] and budget['reserved_tokens']+extra_tokens<=budget['daily_reserved_tokens']
        reason='quota_exceeded'
    except AppException:
        allowed=False
        reason='quota_context_invalid'
    if not allowed:
        run.state='failed';run.error_code=reason;run.finished_at=now
        run.calls_reserved=run.tokens_reserved=0
        if run.capability=='image_clues':
            from app.services.image_clue_service import ImageClueService
            await ImageClueService.record_result(db,run,state='failed',error_code=reason,output=None,
                attempts=0,elapsed_ms=0,model=None,provider=None)
        await db.flush()
        return None
    run.state='running'
    run.started_at=now
    if run.capability=='image_clues':
        from app.models.recognition_job import RecognitionJob
        job=await db.get(RecognitionJob,run.id)
        if job:job.status='running';job.started_at=now
    await db.flush()
    return run


async def finish(db,run_id,*,state,error_code,output,usage,attempts,elapsed_ms,provider=None,model=None):
    run=(await db.execute(select(AIRun).where(AIRun.id==str(run_id)).with_for_update())).scalar_one()
    if run.state!='running': return False  # late completion cannot replace a terminal result
    if run.capability=='image_clues':
        from app.services.image_clue_service import ImageClueService
        output=await ImageClueService.record_result(db,run,state=state,error_code=error_code,output=output,
            attempts=attempts,elapsed_ms=elapsed_ms,provider=provider,model=model)
    run.state=state
    run.error_code=error_code
    run.output=output
    run.usage=usage
    run.attempts=attempts
    run.elapsed_ms=elapsed_ms
    run.finished_at=utcnow_naive()
    if provider: run.provider=provider
    if model: run.model=model
    run.calls_reserved=attempts
    if attempts==0: run.tokens_reserved=0
    elif usage and type(usage.get('total_tokens')) is int: run.tokens_reserved=usage['total_tokens']
    else: run.tokens_reserved=(run.tokens_reserved//2)*attempts
    await db.flush()
    return True


def transient(error):
    return isinstance(error,(httpx.TransportError,)) or isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (429,502,503,504)


def protocol(capability,snapshot):
    if capability=='image_clues':
        from app.services.image_clue_service import SYSTEM as image_system,prompt_for_image,MAX_OUTPUT_TOKENS as image_tokens,validate_image_output
        return image_system,prompt_for_image(snapshot),image_tokens,validate_image_output
    if capability=='capture_extract': return SYSTEM,prompt_for(snapshot),MAX_OUTPUT_TOKENS,validate_capture_output
    if capability=='report_narrative':
        from app.services.report_ai_run_service import prompt_for_report,validate_report_output,MAX_OUTPUT_TOKENS as report_tokens
        from app.services.ai_narrative_service import SYSTEM_PROMPT
        return SYSTEM_PROMPT,prompt_for_report(snapshot),report_tokens,validate_report_output
    if capability=='management_explain':
        from app.services.management_ai_service import SYSTEM as management_system,prompt_for_management,validate_management_output,MAX_OUTPUT_TOKENS as management_tokens
        return management_system,prompt_for_management(snapshot),management_tokens,validate_management_output
    raise ValueError('unsupported_capability')


async def execute(run_id,session_factory=None,provider_factory=None):
    sessions=session_factory or async_session_factory
    async with sessions() as db:
        run=await claim(db,run_id)
        if not run:
            await db.commit()  # quota/configuration refusals are durable, never paid
            return
        snapshot=run.input_snapshot
        capability=run.capability
        prompt_sha=run.prompt_sha256
        await db.commit()
    began=time.monotonic()
    attempts=0
    usage=None
    output=None
    error_code=None
    state='failed'
    provider_name=model=None
    cancelled=False
    try:
        async with asyncio.timeout(HARD_TIMEOUT_SECONDS):
            system,prompt,max_tokens,validator=protocol(capability,snapshot)
            if digest({'system':system,'prompt':prompt})!=prompt_sha: raise ValueError('prompt_changed')
            provider=(provider_factory or AIServiceFactory.create_provider)()
            provider_name=provider.get_provider_name()
            model=provider.model
            if snapshot.get('provider')!=provider_name or snapshot.get('model')!=model:
                raise ValueError('provider_changed')
            images=None
            if capability=='image_clues':
                from app.services.image_clue_service import ImageClueService
                async with sessions() as db:
                    images=await ImageClueService.inputs(db,run_id,snapshot)
                if not getattr(provider,'supports_joint_images',False):raise AIServiceUnavailable('图像协议不可用')
            for attempt in range(2):
                attempts+=1
                async with sessions() as db:
                    await db.execute(update(AIRun).where(AIRun.id==str(run_id),AIRun.state=='running').values(attempts=attempts))
                    await db.commit()
                try:
                    if images is not None:
                        result=await provider.complete_multimodal_result(images,prompt,system,max_tokens=max_tokens,temperature=0,json_object=True)
                    elif hasattr(provider,'complete_text_result'):
                        result=await provider.complete_text_result(prompt,system,max_tokens=max_tokens,temperature=0,json_object=True)
                    elif capability=='report_narrative':
                        # Older adapters expose text only. Unknown usage remains null.
                        from app.ai.base_provider import TextCompletion
                        result=TextCompletion(await provider.complete_text(prompt,system=system,max_tokens=max_tokens),None,model,None)
                    else: raise AIServiceUnavailable('文本协议不可用')
                    # A failed first attempt has unknown consumption: do not invent a total.
                    usage=result.usage if attempts==1 else None
                    if isinstance(result.model,str) and 0<len(result.model)<=150: model=result.model
                    if result.finish_reason in ('length','content_filter'): raise ValueError('incomplete_output')
                    output=validator(result.content,snapshot)
                    state='succeeded'
                    break
                except Exception as exc:
                    if attempt==0 and transient(exc):
                        await asyncio.sleep(.25)
                        continue
                    raise
    except AIServiceUnavailable: error_code='provider_unavailable'
    except TimeoutError: error_code='timeout'
    except asyncio.CancelledError:
        error_code='interrupted'
        cancelled=True
    except (ValueError,KeyError,TypeError): error_code='invalid_output'
    except Exception: error_code='provider_error'
    async with sessions() as db:
        await finish(db,run_id,state=state,error_code=error_code,output=output,usage=usage,attempts=attempts,
            elapsed_ms=int((time.monotonic()-began)*1000),provider=provider_name,model=model)
        await db.commit()
    if cancelled: raise asyncio.CancelledError


async def scheduler(workers):
    while True:
        try:
            async with async_session_factory() as db:
                # Ambiguous calls after a crash are marked interrupted, never silently paid again.
                cutoff=utcnow_naive()-timedelta(seconds=45)
                stale=(await db.execute(select(AIRun).where(AIRun.state=='running',AIRun.started_at<cutoff,
                    AIRun.reused_run_id.is_(None)))).scalars().all()
                for run in stale:
                    await finish(db,run.id,state='failed',error_code='interrupted',output=None,usage=None,
                        attempts=run.attempts,elapsed_ms=None)
                rows=(await db.execute(select(AIRun.id).where(AIRun.state=='queued',AIRun.reused_run_id.is_(None))
                    .order_by(AIRun.created_at).limit(max(0,8-len(workers))))).scalars().all()
                await db.commit()
            for run_id in rows:
                task=asyncio.create_task(execute(run_id))
                workers.add(task)
                task.add_done_callback(lambda finished: worker_done(finished,workers))
        except asyncio.CancelledError: raise
        except Exception as exc:
            logger.warning('AI请求恢复暂不可用: %s',type(exc).__name__)
        await asyncio.sleep(1)


def worker_done(task,workers):
    workers.discard(task)
    if not task.cancelled() and task.exception():
        logger.warning('AI请求执行失败: %s',type(task.exception()).__name__)


def start_ai_run_scheduler():
    loop=asyncio.get_running_loop()
    for previous in list(_schedulers):
        if previous.is_closed(): _schedulers.pop(previous)
    current=_schedulers.get(loop)
    if current is None or current[0].done():
        workers=set()
        _schedulers[loop]=(asyncio.create_task(scheduler(workers)),workers)


async def stop_ai_run_scheduler():
    current=_schedulers.pop(asyncio.get_running_loop(),None)
    if current is None: return
    scheduler_task,workers=current
    tasks=[task for task in [scheduler_task,*workers] if not task.done()]
    for task in tasks: task.cancel()
    if tasks: await asyncio.gather(*tasks,return_exceptions=True)
