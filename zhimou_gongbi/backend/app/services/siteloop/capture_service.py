"""现场快报：草稿 → 人工确认 → 转为既有日报并提交复核。

量值只走一条链：快报提交后生成 daily_logs（pending_review），由独立审批人批准后经
DailyFactService.publish 写入只追加账本（release_key 唯一）。本模块不直接写账本。

防重复
1. 同一草稿（project, user, client_draft_id）只能提交一次；弱网重放返回原日报。
2. 同任务同日同数量的有效日报视为"疑似重复"，须显式说明理由才能继续。
3. 账本层仍有 release_key 唯一约束兜底。
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import WorkTask, WorkTaskStatus
from app.models.image import SiteImage
from app.models.siteloop import CaptureDraft, CaptureDraftStatus
from app.models.workpoint import Workpoint
from app.schemas.daily_log import DailyLogCreate
from app.services.siteloop import capture_agent
from app.services.siteloop.agent_runtime import AgentContext, record_run
from app.services.standard_vocabulary_service import normalize_unit


def draft_to_dict(d: CaptureDraft) -> dict:
    return {
        "id": normalize_uuid(d.id), "project_id": normalize_uuid(d.project_id),
        "client_draft_id": d.client_draft_id, "channel": d.channel, "raw_text": d.raw_text,
        "occurrence_date": d.occurrence_date.isoformat() if d.occurrence_date else None,
        "image_ids": d.image_ids or [], "parse": d.parse, "agent_run_id": normalize_uuid(d.agent_run_id) or None,
        "confirmed": d.confirmed, "corrections": d.corrections or [], "status": d.status,
        "daily_log_id": normalize_uuid(d.daily_log_id) or None, "source_kind": d.source_kind,
        "created_by": normalize_uuid(d.created_by),
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "submitted_at": d.submitted_at.isoformat() if d.submitted_at else None,
    }


async def _validate_images(db: AsyncSession, project_id: str, image_ids: List[str]) -> List[str]:
    ids = []
    for raw in image_ids or []:
        image = await db.get(SiteImage, normalize_uuid(raw))
        if image is None:
            raise ValidationException("佐证影像不存在或尚未上传完成")
        if normalize_uuid(image.project_id) != normalize_uuid(project_id):
            raise ForbiddenException("佐证影像不属于当前项目")
        ids.append(normalize_uuid(image.id))
    return sorted(set(ids))


async def _analyze(db: AsyncSession, draft: CaptureDraft, *, user_id: str, today: date, trigger: str = "manual") -> None:
    ctx = AgentContext(db=db, project_id=normalize_uuid(draft.project_id), agent_code="capture", actor_id=user_id,
                       trigger=trigger, subject_type="capture_draft", subject_id=normalize_uuid(draft.id))
    try:
        parse = await capture_agent.analyze(ctx, text=draft.raw_text or "", today=today, user_id=user_id,
                                            image_count=len(draft.image_ids or []))
        run = await record_run(ctx, output={"attribution_confidence": parse["attribution_confidence"],
                                            "top": parse["candidates"][0]["label"] if parse["candidates"] else None,
                                            "questions": [q["key"] for q in parse["questions"]]},
                               input_digest={"text_len": len(draft.raw_text or ""), "images": len(draft.image_ids or [])})
    except Exception as exc:  # 整理失败保留原话，人工继续填写
        run = await record_run(ctx, status="failed", error=str(exc)[:500])
        parse = {"fields": {}, "candidates": [], "attribution_confidence": "none", "questions": [],
                 "error": "整理失败，原话已保留，请手工补全"}
    parse["engine"] = ctx.engine
    draft.parse = parse
    draft.agent_run_id = run.id
    occ = (parse.get("fields") or {}).get("occurrence_date", {}).get("value")
    if occ and draft.occurrence_date is None:
        draft.occurrence_date = date.fromisoformat(occ)


async def upsert_draft(db: AsyncSession, *, project_id: str, user_id: str, client_draft_id: str,
                       text: str, channel: str = "text", image_ids: Optional[List[str]] = None,
                       occurrence_date: Optional[date] = None, today: Optional[date] = None,
                       source_kind: str = "real_capture") -> CaptureDraft:
    if not (client_draft_id or "").strip():
        raise ValidationException("缺少客户端草稿ID")
    if channel not in ("voice", "text", "photo"):
        raise ValidationException("channel 只能是 voice/text/photo")
    if not (text or "").strip() and not image_ids:
        raise ValidationException("请说一句话、输入短文本或拍照")
    today = today or date.today()
    existing = (await db.execute(select(CaptureDraft).where(
        CaptureDraft.project_id == project_id, CaptureDraft.created_by == user_id,
        CaptureDraft.client_draft_id == client_draft_id))).scalar_one_or_none()
    images = await _validate_images(db, project_id, image_ids or [])
    if existing is not None:
        if existing.status != CaptureDraftStatus.draft.value:
            return existing  # 弱网重放：已提交/已作废的草稿原样返回
        changed = (existing.raw_text or "") != (text or "") or sorted(existing.image_ids or []) != images
        existing.raw_text, existing.image_ids, existing.channel = text, images, channel
        if occurrence_date:
            existing.occurrence_date = occurrence_date
        if changed or existing.parse is None:
            await _analyze(db, existing, user_id=user_id, today=today)
        await db.flush()
        return existing
    draft = CaptureDraft(project_id=project_id, client_draft_id=client_draft_id, channel=channel,
                         raw_text=text, image_ids=images, occurrence_date=occurrence_date,
                         created_by=user_id, status=CaptureDraftStatus.draft.value, source_kind=source_kind)
    try:
        async with db.begin_nested():
            db.add(draft)
            await db.flush()
    except IntegrityError:
        # 并发重放：另一请求已创建同一草稿
        return (await db.execute(select(CaptureDraft).where(
            CaptureDraft.project_id == project_id, CaptureDraft.created_by == user_id,
            CaptureDraft.client_draft_id == client_draft_id))).scalar_one()
    await _analyze(db, draft, user_id=user_id, today=today)
    await db.flush()
    return draft


async def get_draft(db: AsyncSession, draft_id: str) -> CaptureDraft:
    draft = await db.get(CaptureDraft, normalize_uuid(draft_id))
    if draft is None:
        raise NotFoundException("快报草稿不存在")
    return draft


def _decimal(value: Any, label: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationException(f"{label}不是有效数字")
    if result < 0:
        raise ValidationException(f"{label}不能为负数")
    return result


def _int(value: Any, label: str) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValidationException(f"{label}须为整数")
    if result < 0:
        raise ValidationException(f"{label}不能为负数")
    return result


def _corrections(parse: dict, confirmed: dict) -> List[dict]:
    """记录人工对AI建议的修正（只记有建议值且不同的字段）。"""
    out = []
    fields = (parse or {}).get("fields") or {}
    cands = (parse or {}).get("candidates") or []
    if cands and cands[0]["work_task_id"] != confirmed["work_task_id"]:
        out.append({"field": "work_task_id", "ai": cands[0]["work_task_id"], "ai_label": cands[0]["label"],
                    "human": confirmed["work_task_id"]})
    q = fields.get("quantity")
    if q and (Decimal(q["value"]) != Decimal(confirmed["quantity"]) or normalize_unit(q["unit"]) != normalize_unit(confirmed["unit"])):
        out.append({"field": "quantity", "ai": f"{q['value']} {q['unit']}", "human": f"{confirmed['quantity']} {confirmed['unit']}"})
    for key in ("personnel_count", "machinery_count"):
        if key in fields and fields[key]["value"] != confirmed.get(key):
            out.append({"field": key, "ai": fields[key]["value"], "human": confirmed.get(key)})
    if fields.get("occurrence_date") and fields["occurrence_date"]["value"] != confirmed["occurrence_date"]:
        out.append({"field": "occurrence_date", "ai": fields["occurrence_date"]["value"], "human": confirmed["occurrence_date"]})
    return out


async def find_duplicates(db: AsyncSession, *, project_id: str, work_task_id: str, occurrence: date,
                          quantity: Decimal, exclude_log_id: Optional[str] = None) -> List[dict]:
    rows = (await db.execute(select(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.work_task_id == work_task_id, DailyLog.date == occurrence,
        DailyLog.status != DailyLogStatus.returned))).scalars().all()
    out = []
    for log in rows:
        if exclude_log_id and normalize_uuid(log.id) == normalize_uuid(exclude_log_id):
            continue
        if log.quantity_done is not None and Decimal(log.quantity_done) == quantity:
            out.append({"daily_log_id": normalize_uuid(log.id), "status": log.status.value,
                        "quantity": str(log.quantity_done), "unit": log.quantity_unit,
                        "created_by": normalize_uuid(log.created_by)})
    return out


async def submit_draft(db: AsyncSession, draft: CaptureDraft, *, user_id: str, confirmed_in: Dict[str, Any],
                       allow_duplicate: bool = False, duplicate_reason: Optional[str] = None,
                       today: Optional[date] = None) -> dict:
    from app.services.daily_log_service import DailyLogService

    if normalize_uuid(draft.created_by) != normalize_uuid(user_id):
        raise ForbiddenException("只能提交本人的快报草稿")
    if draft.status == CaptureDraftStatus.submitted.value:
        return {"draft": draft_to_dict(draft), "replayed": True}
    if draft.status == CaptureDraftStatus.discarded.value:
        raise ConflictException("草稿已作废，不能提交")
    today = today or date.today()
    project_id = normalize_uuid(draft.project_id)

    if confirmed_in.get("confirm_quantity") is not True:
        raise ValidationException("请勾选“我确认数量和归属无误”；AI整理值不会自动作为工程量")
    task = await db.get(WorkTask, normalize_uuid(confirmed_in.get("work_task_id")))
    if task is None:
        raise ValidationException("请选择施工任务")
    if normalize_uuid(task.project_id) != project_id:
        raise ForbiddenException("施工任务不属于当前项目")
    if task.status != WorkTaskStatus.open:
        raise ConflictException("施工任务已关闭")
    if not task.unit:
        raise ValidationException("该施工任务尚未配置计量单位，请联系商务/工程配置后再报量")
    unit = normalize_unit(confirmed_in.get("unit") or task.unit)
    if unit != normalize_unit(task.unit):
        raise ValidationException(f"任务按 {task.unit} 计量，请按该单位填写；系统不自动换算")
    quantity = _decimal(confirmed_in.get("quantity"), "完成数量")
    occ_raw = confirmed_in.get("occurrence_date") or (draft.occurrence_date.isoformat() if draft.occurrence_date else today.isoformat())
    try:
        occurrence = date.fromisoformat(str(occ_raw))
    except ValueError:
        raise ValidationException("施工日期格式不正确")
    if occurrence > today:
        raise ValidationException("施工日期不能晚于今天")
    missing = []
    if confirmed_in.get("personnel_count") in (None, ""):
        missing.append("现场人数")
    if confirmed_in.get("machinery_count") in (None, ""):
        missing.append("机械台数")
    images = await _validate_images(db, project_id, confirmed_in.get("image_ids") or draft.image_ids or [])
    if not images:
        missing.append("至少1张现场照片")
    if missing:
        raise ValidationException("还缺：" + "、".join(missing), data={"missing": missing})
    personnel = _int(confirmed_in["personnel_count"], "现场人数")
    machinery = _int(confirmed_in["machinery_count"], "机械台数")

    duplicates = await find_duplicates(db, project_id=project_id, work_task_id=normalize_uuid(task.id),
                                       occurrence=occurrence, quantity=quantity)
    if duplicates and not allow_duplicate:
        raise ConflictException("疑似重复报量：同一任务同一天已有相同数量的记录。如确属另一班次/另一作业面，请注明理由后再提交",
                                data={"duplicates": duplicates})
    if duplicates and not (duplicate_reason or "").strip():
        raise ValidationException("确认非重复时须写明理由（如夜班、另一作业面）")

    # CAS：同一草稿只有一次提交能赢
    cas = await db.execute(update(CaptureDraft).where(
        CaptureDraft.id == draft.id, CaptureDraft.status == CaptureDraftStatus.draft.value,
    ).values(status=CaptureDraftStatus.submitted.value, submitted_at=utcnow_naive()))
    if cas.rowcount == 0:
        await db.refresh(draft)
        if draft.status == CaptureDraftStatus.submitted.value:
            return {"draft": draft_to_dict(draft), "replayed": True}
        raise ConflictException("草稿状态已变化，请刷新")

    wp = await db.get(Workpoint, task.workpoint_id)
    parse = draft.parse or {}
    fields = parse.get("fields") or {}
    machinery_list = confirmed_in.get("machinery") or (fields.get("machinery") or {}).get("value") or []
    machinery_text = "、".join(f"{m['name']}{m['count']}台" for m in machinery_list if isinstance(m, dict)) or f"机械{machinery}台"
    chain = (fields.get("chainage") or {}).get("span")
    process = task.process_name or task.process_code
    completion = confirmed_in.get("completion") or f"{process}完成 {quantity} {task.unit}" + (f"（{chain}）" if chain else "")
    cues = [*(fields.get("safety_cues") or {}).get("value", []), *(fields.get("quality_cues") or {}).get("value", [])]
    issues_text = confirmed_in.get("issues") or (f"现场原话提及：{'、'.join(cues)}，待安全/质量复核" if cues else None)

    confirmed = {
        "work_task_id": normalize_uuid(task.id), "quantity": str(quantity), "unit": task.unit,
        "occurrence_date": occurrence.isoformat(), "personnel_count": personnel, "machinery_count": machinery,
        "machinery": machinery_list, "image_ids": images, "confirmed_by": normalize_uuid(user_id),
        "confirmed_at": utcnow_naive().isoformat(), "duplicate_reason": duplicate_reason if duplicates else None,
    }
    data = DailyLogCreate(
        date=occurrence, workpoint_id=normalize_uuid(task.workpoint_id), work_task_id=normalize_uuid(task.id),
        weather=confirmed_in.get("weather") or (fields.get("weather") or {}).get("value"),
        crew=confirmed_in.get("crew"),
        construction_part=f"{wp.name}" + (f" {chain}" if chain else ""),
        process=process, personnel=f"{personnel}人", machinery=machinery_text,
        completion=completion + (f"\n现场原话：{draft.raw_text}" if draft.raw_text else ""),
        issues=issues_text, personnel_count=personnel, machinery_count=machinery,
        quantity_done=quantity, quantity_unit=task.unit, image_ids=images,
    )
    created = await DailyLogService.create_daily_log(data, normalize_uuid(user_id), db)
    log = await db.get(DailyLog, normalize_uuid(created["id"]))
    log.source_kind = draft.source_kind
    log.ai_generated = True
    log.ai_draft_snapshot = {
        "source": "capture_agent", "capture_draft_id": normalize_uuid(draft.id),
        "agent_run_id": normalize_uuid(draft.agent_run_id) or None, "engine": parse.get("engine"),
        "process": process, "completion": completion,
        "personnel": f"{fields['personnel_count']['value']}人" if fields.get("personnel_count") else None,
        "machinery": (fields.get("machinery") or {}).get("span"),
        "suggested_task": (parse.get("candidates") or [{}])[0].get("work_task_id"),
        "suggested_quantity": (fields.get("quantity") or {}).get("value"),
    }
    await db.flush()
    submitted = await DailyLogService.submit_daily_log(normalize_uuid(log.id), normalize_uuid(user_id), db)

    draft.confirmed = confirmed
    draft.corrections = _corrections(parse, confirmed)
    draft.daily_log_id = log.id
    draft.occurrence_date = occurrence
    draft.image_ids = images
    await db.flush()

    # 提交即触发数据审核员对该条做审批前检查（建议，不阻断）
    audit = None
    try:
        from app.services.siteloop import data_audit_agent
        audit = await data_audit_agent.audit_logs(db, project_id=project_id, actor_id=normalize_uuid(user_id),
                                                  log_ids=[normalize_uuid(log.id)], trigger="event")
    except Exception as exc:  # 审核建议失败不影响提交，但如实返回
        audit = {"error": f"数据审核员未完成：{exc}"}
    hint_runs = []
    if fields.get("safety_cues"):
        try:
            from app.services.siteloop import safety_agent
            hint_runs.append(await safety_agent.from_text(db, project_id=project_id, actor_id=normalize_uuid(user_id),
                                                          log=log, cues=fields["safety_cues"]["value"], text=draft.raw_text or ""))
        except Exception as exc:
            hint_runs.append({"error": str(exc)})
    return {"draft": draft_to_dict(draft), "daily_log": submitted, "replayed": False,
            "duplicates_acknowledged": duplicates, "audit": audit, "hints": hint_runs}


async def discard(db: AsyncSession, draft: CaptureDraft, *, user_id: str) -> CaptureDraft:
    if normalize_uuid(draft.created_by) != normalize_uuid(user_id):
        raise ForbiddenException("只能作废本人的草稿")
    cas = await db.execute(update(CaptureDraft).where(
        CaptureDraft.id == draft.id, CaptureDraft.status == CaptureDraftStatus.draft.value,
    ).values(status=CaptureDraftStatus.discarded.value))
    if cas.rowcount == 0:
        raise ConflictException("草稿已提交或已作废")
    await db.refresh(draft)
    return draft
