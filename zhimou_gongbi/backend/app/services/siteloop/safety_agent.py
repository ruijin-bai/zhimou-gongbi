"""安全巡检员：照片/文字 → 疑似隐患建议 → 人工确认 → 安全整改单（沿用既有问题闭环：派发/整改/复查）。

照片的定位调整
- 照片优先用于发现疑似安全问题、记录整改与复查、作现场佐证。
- 照片里识别到的机械只作"观察信息"返回，不写入机械台数、不跨照片累加（多图会重复计数）。
- 不从照片推断工程量。

识别引擎（如实标注）
- vision:<model>：已配置的多模态模型。
- sim-annotation：仅对明确标识为仿真/演示的照片，读取生成时预置的隐患标注；不是模型识别结果。
- 两者都没有时运行失败并说明原因，可人工登记隐患，不伪造识别结果。
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.models.image import SiteImage
from app.models.siteloop import AgentSuggestion
from app.schemas.issue import IssueCreate, IssueTransitionRequest
from app.services.siteloop.agent_runtime import AgentContext, decide, record_run, run_to_dict, suggestion_to_dict

SAFETY_PROMPT = (
    "你是施工安全巡检员。仔细查看照片，只列出照片中**可见的**疑似安全隐患，不要猜测照片外的情况。"
    "常见类别：未佩戴安全帽/反光衣、高处作业无防护、临边洞口无防护、基坑边坡无支护或堆载过近、"
    "机械作业半径内有人、无人指挥倒车、临时用电不规范、材料堆放不稳、交通导改缺失。\n"
    "输出JSON：{\"hazards\":[{\"category\":\"...\",\"description\":\"...\",\"severity\":\"low|medium|high|critical\","
    "\"confidence\":0-1,\"location_in_image\":\"...\",\"suggested_measure\":\"...\"}],"
    "\"equipment_observed\":[{\"name\":\"...\",\"count_in_this_photo\":n}],\"no_hazard_reason\":\"...\"}。"
    "看不清或没有隐患时 hazards 为空数组并说明原因。"
)

_RISK = {"low": "low", "medium": "medium", "high": "high", "critical": "critical"}
_DEADLINE_DAYS = {"critical": 0, "high": 1, "medium": 3, "low": 7}


def _hazard_suggestion(ctx: AgentContext, image: SiteImage, hz: dict, engine_label: str, idx: int) -> None:
    sev = _RISK.get(str(hz.get("severity", "medium")).lower(), "medium")
    title = f"疑似安全隐患：{hz.get('category') or '未分类'} — {hz.get('description') or ''}"[:290]
    ctx.suggest(
        kind="safety_hazard", severity=sev, title=title,
        body=(f"识别来源：{engine_label}。置信度：{hz.get('confidence', '未给出')}。位置：{hz.get('location_in_image') or '未标注'}。"
              f"\n建议措施：{hz.get('suggested_measure') or '现场核实后制定'}\n须由安全员现场确认后才形成整改单。"),
        evidence=[{"type": "site_image", "id": normalize_uuid(image.id), "label": image.original_filename or "现场照片",
                   "value": {"capture_time": (image.capture_time or image.created_at).isoformat() if (image.capture_time or image.created_at) else None,
                             "source_kind": image.source_kind}}],
        proposed_action={"type": "create_issue", "category": "安全", "risk_level": sev, "title": title.replace("疑似安全隐患：", ""),
                         "control_measures": hz.get("suggested_measure"), "deadline_days": _DEADLINE_DAYS[sev],
                         "workpoint_id": normalize_uuid(image.workpoint_id) or None},
        subject_type="site_image", subject_id=normalize_uuid(image.id),
        dedupe_key=f"hazard:{normalize_uuid(image.id)}:{idx}", audience="safety",
    )


async def analyze_image(db: AsyncSession, *, project_id: str, image_id: str, actor_id: Optional[str],
                        trigger: str = "manual") -> dict:
    image = await db.get(SiteImage, normalize_uuid(image_id))
    if image is None:
        raise NotFoundException("照片不存在")
    if normalize_uuid(image.project_id) != normalize_uuid(project_id):
        raise ForbiddenException("照片不属于当前项目")
    ctx = AgentContext(db=db, project_id=project_id, agent_code="safety", actor_id=actor_id, trigger=trigger,
                       subject_type="site_image", subject_id=normalize_uuid(image.id))
    exif = image.exif_data if isinstance(image.exif_data, dict) else {}
    sim = exif.get("simulation") if isinstance(exif.get("simulation"), dict) else None
    ctx.tool("read_image", {"image_id": normalize_uuid(image.id)}, {"source_kind": image.source_kind, "simulated": bool(sim)})
    hazards: List[dict] = []
    equipment: List[dict] = []
    if sim is not None and image.source_kind in ("synthetic", "demo"):
        ctx.engine = "sim-annotation"
        engine_label = "仿真照片预置标注（演示用，非模型识别）"
        hazards = list(sim.get("hazards") or [])
        equipment = list(sim.get("equipment") or [])
    else:
        from app.services.siteloop.agent_runtime import llm_available
        if not llm_available():
            run = await record_run(ctx, status="failed", error="未配置视觉模型，无法自动识别；可在安全页人工登记隐患")
            return {"run": run_to_dict(run), "hazards": [], "equipment_observed": [], "suggestions": []}
        try:
            from app.ai.factory import AIServiceFactory
            from app.core.upload_paths import upload_reference_path
            provider = AIServiceFactory.get_active_provider()
            path = upload_reference_path(image.file_path)
            text = await provider.complete_multimodal([{"path": path, "source_image_id": normalize_uuid(image.id)}],
                                                      SAFETY_PROMPT, "只输出JSON。", max_tokens=1200, temperature=0.1)
            data = json.loads(text)
            hazards = [h for h in (data.get("hazards") or []) if isinstance(h, dict)]
            equipment = [e for e in (data.get("equipment_observed") or []) if isinstance(e, dict)]
            ctx.engine = f"vision:{getattr(provider, 'model', provider.get_provider_name())}"
            engine_label = f"视觉模型 {ctx.engine}"
            ctx.tool("vision_model", {"engine": ctx.engine}, {"hazards": len(hazards)})
        except Exception as exc:
            run = await record_run(ctx, status="failed", error=f"视觉模型调用失败：{str(exc)[:300]}")
            return {"run": run_to_dict(run), "hazards": [], "equipment_observed": [], "suggestions": []}
    for i, hz in enumerate(hazards):
        _hazard_suggestion(ctx, image, hz, engine_label, i)
    run = await record_run(ctx, output={
        "hazards": len(hazards),
        "equipment_observed": equipment,
        "equipment_policy": "照片中的机械仅作观察信息，不写入机械台数、不跨照片累加",
    })
    rows = (await db.execute(select(AgentSuggestion).where(AgentSuggestion.run_id == run.id))).scalars().all()
    return {"run": run_to_dict(run), "hazards": hazards, "equipment_observed": equipment,
            "suggestions": [suggestion_to_dict(r) for r in rows]}


async def from_text(db: AsyncSession, *, project_id: str, actor_id: Optional[str], log, cues: List[str], text: str) -> dict:
    ctx = AgentContext(db=db, project_id=project_id, agent_code="safety", actor_id=actor_id, trigger="event",
                       subject_type="daily_log", subject_id=normalize_uuid(log.id))
    ctx.tool("read_report_text", {"daily_log_id": normalize_uuid(log.id)}, {"cues": cues})
    ctx.suggest(kind="safety_hazard", severity="medium", title=f"现场报告提及安全情况：{'、'.join(cues)}",
                body=f"原话：{text}\n请安全员核实；属实则确认生成整改单。",
                evidence=[{"type": "daily_log", "id": normalize_uuid(log.id), "label": f"{log.date} 现场快报", "value": {"cues": cues}}],
                proposed_action={"type": "create_issue", "category": "安全", "risk_level": "medium",
                                 "title": f"现场提及：{'、'.join(cues)}", "deadline_days": 3,
                                 "workpoint_id": normalize_uuid(log.workpoint_id)},
                subject_type="daily_log", subject_id=normalize_uuid(log.id),
                dedupe_key=f"hazard-text:{normalize_uuid(log.id)}", audience="safety")
    run = await record_run(ctx, output={"cues": cues})
    return run_to_dict(run)


async def confirm_hazard(db: AsyncSession, *, suggestion: AgentSuggestion, actor, overrides: Dict[str, Any]) -> dict:
    """人工确认隐患 → 创建安全整改单（可同时派发责任人）。修改了AI建议则记为 corrected。"""
    from app.services.issue_service import IssueService
    if suggestion.kind not in ("safety_hazard", "quality_issue", "schedule_risk"):
        raise ValidationException("该建议不能转为整改/跟进事项")
    action = dict(suggestion.proposed_action or {})
    if suggestion.kind == "schedule_risk":
        action.setdefault("category", "进度")
        action.setdefault("title", suggestion.title)
        action.setdefault("risk_level", "high" if suggestion.severity in ("high", "critical") else "medium")
        action.setdefault("control_measures", "；".join(action.get("actions") or []))
        action.setdefault("deadline_days", 7)
    title = (overrides.get("title") or action.get("title") or suggestion.title).strip()
    risk = overrides.get("risk_level") or action.get("risk_level") or "medium"
    deadline = overrides.get("deadline")
    if not deadline:
        deadline = (date.today() + timedelta(days=int(action.get("deadline_days", 3)))).isoformat()
    image_id = suggestion.subject_id if suggestion.subject_type == "site_image" else None
    created = await IssueService.create_issue(IssueCreate(
        project_id=normalize_uuid(suggestion.project_id), workpoint_id=overrides.get("workpoint_id") or action.get("workpoint_id"),
        daily_log_id=suggestion.subject_id if suggestion.subject_type == "daily_log" else None,
        title=title, category=action.get("category") or "安全", risk_level=risk,
        control_measures=overrides.get("control_measures") or action.get("control_measures"),
        responsibility=overrides.get("responsibility"), deadline=date.fromisoformat(str(deadline)),
        discovery_image_id=image_id, owner_id=overrides.get("owner_id"),
    ), str(actor.id), db, deduplicate=False)
    issue_id = created["id"]
    if overrides.get("owner_id"):
        created = await IssueService.transition_issue(issue_id, IssueTransitionRequest(
            action="dispatch", expected_version=created.get("version", 1), owner_id=overrides["owner_id"],
            deadline=date.fromisoformat(str(deadline)), reason="Agent建议经人工确认后派发"), db, user_id=str(actor.id))
    changed = {k: v for k, v in overrides.items() if v not in (None, "") and k in ("title", "risk_level") and v != action.get(k)}
    await decide(db, suggestion, decision="corrected" if changed else "accepted", actor_id=str(actor.id),
                 note=overrides.get("note"), correction=changed or None, result_type="issue", result_id=issue_id)
    return {"issue": created, "suggestion": suggestion_to_dict(suggestion)}
