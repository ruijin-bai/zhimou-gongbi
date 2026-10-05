"""现场闭环 API：工作台、现场快报、Agent运行与建议、进度分析、固定模板报告、周产值台账。"""
from datetime import date
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.permission_codes import Permissions
from app.core.permissions import assert_project_access, check_permission, require_permission
from app.database import get_db
from app.models.siteloop import AgentRun, AgentSuggestion, CaptureDraft, ReportEdition
from app.models.user import User
from app.schemas.common import ApiResponse
from app.services.siteloop import (
    capture_service, commercial_agent, data_audit_agent, progress_agent, progress_engine, quality_agent,
    report_template_service, safety_agent, value_records_service, workbench_service,
)
from app.services.siteloop.agent_runtime import (
    AGENT_CATALOG, decide, get_suggestion, llm_available, run_to_dict, suggestion_to_dict,
)

router = APIRouter()


# ---------------------------------------------------------------- 工作台

@router.get("/workbench")
async def workbench(project_id: UUID, view: Optional[str] = None, as_of: Optional[date] = None,
                    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.WORKBENCH_VIEW))):
    await assert_project_access(user, project_id, db)
    return ApiResponse.success(data=await workbench_service.summary(db, project_id=str(project_id), user=user, view=view, as_of=as_of))


class WorkbenchRoleBody(BaseModel):
    workbench_role: Optional[str] = Field(default=None, pattern="^(leader|engineering|commercial|safety|field)$")


@router.post("/workbench/my-view")
async def set_my_view(body: WorkbenchRoleBody, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_permission(Permissions.WORKBENCH_VIEW))):
    """本人默认工作台视角（只影响展示顺序，不改变权限）。"""
    row = await db.get(User, user.id)
    row.workbench_role = body.workbench_role
    await db.flush()
    return ApiResponse.success(data={"workbench_role": row.workbench_role})


# ---------------------------------------------------------------- 现场快报

class CaptureBody(BaseModel):
    project_id: UUID
    client_draft_id: str = Field(min_length=6, max_length=80)
    text: str = Field(default="", max_length=4000)
    channel: str = "text"
    image_ids: List[str] = Field(default_factory=list, max_length=12)
    occurrence_date: Optional[date] = None


class ConfirmBody(BaseModel):
    work_task_id: str
    quantity: str
    unit: Optional[str] = None
    occurrence_date: Optional[date] = None
    personnel_count: Optional[int] = None
    machinery_count: Optional[int] = None
    machinery: Optional[List[Dict[str, Any]]] = None
    image_ids: Optional[List[str]] = None
    weather: Optional[str] = None
    crew: Optional[str] = None
    completion: Optional[str] = None
    issues: Optional[str] = None
    confirm_quantity: bool = False


class SubmitBody(BaseModel):
    confirmed: ConfirmBody
    allow_duplicate: bool = False
    duplicate_reason: Optional[str] = Field(default=None, max_length=500)


class OneShotBody(CaptureBody):
    confirmed: ConfirmBody
    allow_duplicate: bool = False
    duplicate_reason: Optional[str] = Field(default=None, max_length=500)


def _confirmed(c: ConfirmBody) -> dict:
    d = c.model_dump()
    if d.get("occurrence_date"):
        d["occurrence_date"] = d["occurrence_date"].isoformat()
    return d


@router.post("/capture/drafts")
async def capture_draft(body: CaptureBody, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    """语音/短文本/照片 → 结构化草稿（同一 client_draft_id 重放返回同一草稿）。"""
    await assert_project_access(user, body.project_id, db)
    draft = await capture_service.upsert_draft(db, project_id=normalize_uuid(body.project_id), user_id=normalize_uuid(user.id),
                                               client_draft_id=body.client_draft_id, text=body.text, channel=body.channel,
                                               image_ids=body.image_ids, occurrence_date=body.occurrence_date)
    return ApiResponse.success(data=capture_service.draft_to_dict(draft))


@router.get("/capture/drafts")
async def list_drafts(project_id: UUID, status: Optional[str] = None, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    await assert_project_access(user, project_id, db)
    q = select(CaptureDraft).where(CaptureDraft.project_id == project_id, CaptureDraft.created_by == user.id)
    if status:
        q = q.where(CaptureDraft.status == status)
    rows = (await db.execute(q.order_by(CaptureDraft.created_at.desc()).limit(50))).scalars().all()
    return ApiResponse.success(data=[capture_service.draft_to_dict(r) for r in rows])


async def _own_draft(db, draft_id, user) -> CaptureDraft:
    draft = await capture_service.get_draft(db, draft_id)
    await assert_project_access(user, draft.project_id, db)
    if normalize_uuid(draft.created_by) != normalize_uuid(user.id):
        raise ForbiddenException("只能操作本人的快报草稿")
    return draft


@router.get("/capture/drafts/{draft_id}")
async def get_draft(draft_id: UUID, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_permission(Permissions.DAILY_LOGS_VIEW))):
    return ApiResponse.success(data=capture_service.draft_to_dict(await _own_draft(db, draft_id, user)))


@router.post("/capture/drafts/{draft_id}/submit")
async def submit_draft(draft_id: UUID, body: SubmitBody, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_permission(Permissions.DAILY_LOGS_SUBMIT))):
    """人工确认数量与归属 → 生成日报并提交复核（不直接入账）。"""
    draft = await _own_draft(db, draft_id, user)
    result = await capture_service.submit_draft(db, draft, user_id=normalize_uuid(user.id), confirmed_in=_confirmed(body.confirmed),
                                                allow_duplicate=body.allow_duplicate, duplicate_reason=body.duplicate_reason)
    return ApiResponse.success(data=result, message="已提交复核" if not result.get("replayed") else "该快报已提交过，返回原记录")


@router.post("/capture/submit")
async def capture_one_shot(body: OneShotBody, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.DAILY_LOGS_SUBMIT))):
    """弱网离线队列回放：草稿创建+确认提交一步完成，按 client_draft_id 幂等。"""
    await assert_project_access(user, body.project_id, db)
    if not check_permission(user.role, Permissions.DAILY_LOGS_CREATE):
        raise ForbiddenException("无日报创建权限")
    draft = await capture_service.upsert_draft(db, project_id=normalize_uuid(body.project_id), user_id=normalize_uuid(user.id),
                                               client_draft_id=body.client_draft_id, text=body.text, channel=body.channel,
                                               image_ids=body.image_ids or body.confirmed.image_ids, occurrence_date=body.occurrence_date)
    result = await capture_service.submit_draft(db, draft, user_id=normalize_uuid(user.id), confirmed_in=_confirmed(body.confirmed),
                                                allow_duplicate=body.allow_duplicate, duplicate_reason=body.duplicate_reason)
    return ApiResponse.success(data=result)


@router.post("/capture/drafts/{draft_id}/discard")
async def discard_draft(draft_id: UUID, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.DAILY_LOGS_CREATE))):
    draft = await _own_draft(db, draft_id, user)
    return ApiResponse.success(data=capture_service.draft_to_dict(await capture_service.discard(db, draft, user_id=normalize_uuid(user.id))))


# ---------------------------------------------------------------- Agent

@router.get("/agents")
async def agent_catalog(project_id: UUID, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.AGENTS_VIEW))):
    await assert_project_access(user, project_id, db)
    from sqlalchemy import func
    stats = (await db.execute(select(AgentSuggestion.agent_code, AgentSuggestion.status, func.count()).where(
        AgentSuggestion.project_id == project_id).group_by(AgentSuggestion.agent_code, AgentSuggestion.status))).all()
    last = (await db.execute(select(AgentRun).where(AgentRun.project_id == project_id).order_by(AgentRun.started_at.desc()).limit(200))).scalars().all()
    by_agent: Dict[str, dict] = {}
    for code, status, n in stats:
        by_agent.setdefault(code, {})[status] = n
    last_run = {}
    for r in last:
        last_run.setdefault(r.agent_code, run_to_dict(r))
    agents = [{"code": code, **meta, "suggestion_stats": by_agent.get(code, {}), "last_run": last_run.get(code)}
              for code, meta in AGENT_CATALOG.items()]
    return ApiResponse.success(data={"agents": agents, "llm_configured": llm_available(),
                                     "engine_note": "未配置语言/视觉模型时：数值计算与规则检查照常运行，解释文字使用规则模板，照片隐患识别仅对仿真照片读取预置标注；所有输出均标注引擎。"})


class RunBody(BaseModel):
    project_id: UUID
    as_of: Optional[date] = None
    image_id: Optional[str] = None
    log_ids: Optional[List[str]] = None


@router.post("/agents/{agent_code}/run")
async def run_agent(agent_code: str, body: RunBody, db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_permission(Permissions.AGENTS_RUN))):
    await assert_project_access(user, body.project_id, db)
    pid, uid = normalize_uuid(body.project_id), normalize_uuid(user.id)
    if agent_code == "progress":
        data = await progress_agent.run(db, project_id=pid, actor_id=uid, as_of=body.as_of)
        data.pop("analysis", None)
    elif agent_code == "data_audit":
        data = await data_audit_agent.audit_logs(db, project_id=pid, actor_id=uid, log_ids=body.log_ids)
    elif agent_code == "safety":
        if not body.image_id:
            raise ValidationException("请指定要分析的照片")
        data = await safety_agent.analyze_image(db, project_id=pid, image_id=body.image_id, actor_id=uid)
    elif agent_code == "quality":
        data = await quality_agent.run(db, project_id=pid, actor_id=uid, as_of=body.as_of)
    elif agent_code == "commercial":
        data = await commercial_agent.run(db, project_id=pid, actor_id=uid)
    else:
        raise NotFoundException("该Agent不支持手动运行（采集整理/报告编写由对应业务动作触发）")
    return ApiResponse.success(data=data)


@router.get("/agents/runs")
async def list_runs(project_id: UUID, agent_code: Optional[str] = None, limit: int = Query(30, le=100),
                    db: AsyncSession = Depends(get_db), user: User = Depends(require_permission(Permissions.AGENTS_VIEW))):
    await assert_project_access(user, project_id, db)
    q = select(AgentRun).where(AgentRun.project_id == project_id)
    if agent_code:
        q = q.where(AgentRun.agent_code == agent_code)
    rows = (await db.execute(q.order_by(AgentRun.started_at.desc()).limit(limit))).scalars().all()
    return ApiResponse.success(data=[run_to_dict(r) for r in rows])


@router.get("/agents/suggestions")
async def list_suggestions(project_id: UUID, status: Optional[str] = "open", agent_code: Optional[str] = None,
                           kind: Optional[str] = None, audience: Optional[str] = None, subject_id: Optional[str] = None,
                           limit: int = Query(50, le=200), db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_permission(Permissions.AGENTS_VIEW))):
    await assert_project_access(user, project_id, db)
    q = select(AgentSuggestion).where(AgentSuggestion.project_id == project_id)
    if status and status != "all":
        q = q.where(AgentSuggestion.status == status)
    for col, val in ((AgentSuggestion.agent_code, agent_code), (AgentSuggestion.kind, kind),
                     (AgentSuggestion.audience, audience), (AgentSuggestion.subject_id, subject_id)):
        if val:
            q = q.where(col == val)
    rows = (await db.execute(q.order_by(AgentSuggestion.created_at.desc()).limit(limit))).scalars().all()
    from app.services.siteloop.agent_runtime import SEVERITY_ORDER
    rows.sort(key=lambda r: (SEVERITY_ORDER.get(r.severity, 9), -(r.created_at.timestamp())))
    return ApiResponse.success(data=[suggestion_to_dict(r) for r in rows])


class DecideBody(BaseModel):
    decision: str = Field(pattern="^(accepted|rejected|corrected|resolved)$")
    note: Optional[str] = Field(default=None, max_length=2000)
    correction: Optional[Dict[str, Any]] = None


async def _scoped_suggestion(db, suggestion_id, user, *, lock=False) -> AgentSuggestion:
    row = await get_suggestion(db, str(suggestion_id), lock=lock)
    await assert_project_access(user, row.project_id, db)
    return row


@router.post("/agents/suggestions/{suggestion_id}/decide")
async def decide_suggestion(suggestion_id: UUID, body: DecideBody, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_permission(Permissions.AGENTS_DECIDE))):
    """通用处置：采纳/驳回/修正（不直接改业务事实；需落到业务对象的用专用确认接口）。"""
    row = await _scoped_suggestion(db, suggestion_id, user)
    row = await decide(db, row, decision=body.decision, actor_id=str(user.id), note=body.note, correction=body.correction)
    return ApiResponse.success(data=suggestion_to_dict(row))


class HazardConfirmBody(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)
    risk_level: Optional[str] = Field(default=None, pattern="^(low|medium|high|critical)$")
    owner_id: Optional[str] = None
    deadline: Optional[date] = None
    workpoint_id: Optional[str] = None
    control_measures: Optional[str] = Field(default=None, max_length=2000)
    responsibility: Optional[str] = Field(default=None, max_length=100)
    note: Optional[str] = Field(default=None, max_length=2000)


@router.post("/agents/suggestions/{suggestion_id}/confirm-issue")
async def confirm_issue(suggestion_id: UUID, body: HazardConfirmBody, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.ISSUES_DISCOVER))):
    """安全/质量建议经人确认 → 生成整改单（可同时派发）；后续整改/复查沿用问题闭环。"""
    row = await _scoped_suggestion(db, suggestion_id, user, lock=True)
    data = body.model_dump()
    if data.get("deadline"):
        data["deadline"] = data["deadline"].isoformat()
    return ApiResponse.success(data=await safety_agent.confirm_hazard(db, suggestion=row, actor=user, overrides=data),
                               message="已生成整改单")


class PriceBody(BaseModel):
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    unit_price: Optional[str] = None
    price_basis: Optional[str] = Field(default=None, max_length=500)
    note: Optional[str] = None


@router.post("/agents/suggestions/{suggestion_id}/apply-price")
async def apply_price(suggestion_id: UUID, body: PriceBody, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_permission(Permissions.WORKPOINTS_EDIT))):
    row = await _scoped_suggestion(db, suggestion_id, user, lock=True)
    return ApiResponse.success(data=await commercial_agent.apply_price(db, suggestion=row, actor_id=str(user.id), currency=body.currency,
                                                                       unit_price=body.unit_price, price_basis=body.price_basis, note=body.note))


# ---------------------------------------------------------------- 进度分析

@router.get("/progress")
async def progress(project_id: UUID, as_of: Optional[date] = None, db: AsyncSession = Depends(get_db),
                   user: User = Depends(require_permission(Permissions.WORKBENCH_VIEW))):
    await assert_project_access(user, project_id, db)
    return ApiResponse.success(data=await progress_engine.compute(db, str(project_id), as_of))


# ---------------------------------------------------------------- 固定模板报告

@router.get("/reports/templates")
async def report_templates(user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    return ApiResponse.success(data={"templates": report_template_service.TEMPLATES, "metrics": report_template_service.METRIC_DEFS})


@router.get("/reports")
async def list_reports(project_id: UUID, template_code: Optional[str] = None, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    await assert_project_access(user, project_id, db)
    q = select(ReportEdition).where(ReportEdition.project_id == project_id)
    if template_code:
        q = q.where(ReportEdition.template_code == template_code)
    rows = (await db.execute(q.order_by(ReportEdition.period_start.desc(), ReportEdition.revision.desc()).limit(100))).scalars().all()
    return ApiResponse.success(data=[report_template_service.edition_to_dict(r, include_content=False) for r in rows])


class GenerateBody(BaseModel):
    project_id: UUID
    template_code: str = Field(pattern="^(weekly_v1|monthly_v1)$")
    any_day: date


@router.post("/reports/generate")
async def generate_report(body: GenerateBody, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_permission(Permissions.REPORTS_GENERATE))):
    await assert_project_access(user, body.project_id, db)
    e = await report_template_service.generate(db, project_id=str(body.project_id), template_code=body.template_code,
                                               any_day=body.any_day, actor_id=str(user.id))
    return ApiResponse.success(data=report_template_service.edition_to_dict(e))


async def _edition(db, edition_id, user) -> ReportEdition:
    e = await db.get(ReportEdition, normalize_uuid(edition_id))
    if e is None:
        raise NotFoundException("报告不存在")
    await assert_project_access(user, e.project_id, db)
    return e


@router.get("/reports/{edition_id}")
async def get_report(edition_id: UUID, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    return ApiResponse.success(data=report_template_service.edition_to_dict(await _edition(db, edition_id, user)))


@router.get("/reports/{edition_id}/trace/{metric_key}")
async def trace_metric(edition_id: UUID, metric_key: str, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_permission(Permissions.REPORTS_VIEW))):
    return ApiResponse.success(data=await report_template_service.trace(db, await _edition(db, edition_id, user), metric_key))


class NarrativeBody(BaseModel):
    section_key: str
    text: str = Field(min_length=1, max_length=2000)


@router.post("/reports/{edition_id}/narrative")
async def edit_narrative(edition_id: UUID, body: NarrativeBody, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_permission(Permissions.REPORTS_EDIT))):
    e = await report_template_service.edit_narrative(db, await _edition(db, edition_id, user), section_key=body.section_key,
                                                     text=body.text, actor_id=str(user.id))
    return ApiResponse.success(data=report_template_service.edition_to_dict(e))


@router.post("/reports/{edition_id}/publish")
async def publish_report(edition_id: UUID, db: AsyncSession = Depends(get_db),
                         user: User = Depends(require_permission(Permissions.REPORTS_SUBMIT))):
    e = await report_template_service.publish(db, await _edition(db, edition_id, user), actor_id=str(user.id))
    return ApiResponse.success(data=report_template_service.edition_to_dict(e), message="已发布；后续变化请生成修订版")


# ---------------------------------------------------------------- 周产值台账

@router.get("/value-records")
async def value_records(project_id: UUID, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_permission(Permissions.WORKBENCH_VIEW))):
    await assert_project_access(user, project_id, db)
    return ApiResponse.success(data=await value_records_service.list_records(db, str(project_id)))


@router.get("/value-records/template", response_class=PlainTextResponse)
async def value_records_template(user: User = Depends(require_permission(Permissions.WORKBENCH_VIEW))):
    return PlainTextResponse(value_records_service.TEMPLATE_CSV, media_type="text/csv; charset=utf-8")


@router.post("/value-records/import")
async def import_value_records(project_id: str = Form(...), source_kind: str = Form("real_import"), replace: bool = Form(False),
                               file: UploadFile = File(...), db: AsyncSession = Depends(get_db),
                               user: User = Depends(require_permission(Permissions.VALUE_RECORDS_IMPORT))):
    await assert_project_access(user, project_id, db)
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise ValidationException("文件过大")
    return ApiResponse.success(data=await value_records_service.import_records(
        db, project_id=normalize_uuid(project_id), content=content, filename=file.filename or "upload.csv",
        source_kind=source_kind, actor_id=str(user.id), replace=replace))
