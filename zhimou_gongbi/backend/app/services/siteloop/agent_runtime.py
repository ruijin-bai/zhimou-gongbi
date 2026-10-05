"""Agent 运行时：记录"读了什么数据、用什么引擎、给出什么建议、谁怎么处置"。

原则
- Agent 只产出 **建议**（AgentSuggestion），不直接改写日报、账本、审批或计量认证。
- 每条建议必须带可回查依据（evidence：对象类型 + ID + 取值），否则不入库。
- 数值一律由程序计算；语言模型（若已配置）只负责组织解释文字，且输出要经校验，
  未配置模型时使用规则模板文字，并在 engine 字段如实标注 `rules:v1`。
- 处置（采纳/驳回/修正）留痕；修正值与原建议分列保存，便于统计 Agent 的可用性。
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.siteloop import AgentRun, AgentSuggestion

logger = logging.getLogger(__name__)

RULES_ENGINE = "rules:v1"

# Agent 名录：名称、职责、可用工具（工具即对业务数据的只读查询或受控动作）。
AGENT_CATALOG: Dict[str, Dict[str, Any]] = {
    "capture": {
        "name": "现场记录员", "domain": "采集整理",
        "duty": "把语音/短文本/照片整理成结构化快报草稿，推荐施工任务归属，只追问缺失的必要信息。",
        "tools": ["list_open_tasks", "recent_reports_by_user", "p6_window", "unit_vocabulary"],
    },
    "safety": {
        "name": "安全巡检员", "domain": "安全",
        "duty": "从现场照片和文字中发现疑似安全隐患，经人确认后生成整改单并跟踪复查。",
        "tools": ["read_image", "vision_model", "open_safety_issues"],
    },
    "quality": {
        "name": "质量检查员", "domain": "质量",
        "duty": "从日报文字与照片观察中识别疑似质量问题（裂缝、蜂窝、压实不足、返工等），提出检查建议。",
        "tools": ["recent_daily_logs", "ai_observations", "open_quality_issues"],
    },
    "progress": {
        "name": "进度分析师", "domain": "进度",
        "duty": "按P6基线、日历、浮时与逻辑关系计算实物量进度、产值进度与工期风险，解释偏差并提出行动建议。",
        "tools": ["p6_activities", "task_plan_mappings", "ledger_actuals", "p6_calendars", "p6_relations"],
    },
    "data_audit": {
        "name": "数据审核员", "domain": "数据审核",
        "duty": "在审批前检查疑似重复、异常产量、超目标累计、单位与价格缺失、证据日期不符等问题。",
        "tools": ["pending_daily_logs", "ledger_history", "task_targets", "image_metadata"],
    },
    "commercial": {
        "name": "商务核算员", "domain": "产值与清单",
        "duty": "检查施工任务的清单单价依据、P6映射覆盖与产值口径缺口，推荐清单归属供商务确认。",
        "tools": ["work_tasks", "boq_items", "task_plan_mappings", "weekly_value_records"],
    },
    "report": {
        "name": "报告编写员", "domain": "报告",
        "duty": "按固定模板组织周报/月报解释性文字；数值由程序计算，文字只能引用已计算指标。",
        "tools": ["report_metrics", "agent_suggestions", "issues"],
    },
}

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


@dataclass
class AgentContext:
    """一次运行内的工具调用记录器。"""
    db: AsyncSession
    project_id: str
    agent_code: str
    actor_id: Optional[str] = None
    trigger: str = "manual"
    subject_type: Optional[str] = None
    subject_id: Optional[str] = None
    tool_calls: List[dict] = field(default_factory=list)
    suggestions: List[dict] = field(default_factory=list)
    engine: str = RULES_ENGINE
    _t0: float = field(default_factory=time.monotonic)

    def tool(self, name: str, args: Optional[dict] = None, summary: Any = None) -> None:
        self.tool_calls.append({"tool": name, "args": _jsonable(args or {}), "summary": _jsonable(summary)})

    def suggest(self, *, kind: str, title: str, evidence: List[dict], severity: str = "medium",
                body: Optional[str] = None, proposed_action: Optional[dict] = None,
                subject_type: Optional[str] = None, subject_id: Optional[str] = None,
                dedupe_key: Optional[str] = None, audience: Optional[str] = None) -> None:
        if not evidence:
            raise ValueError("建议必须附带可回查依据")
        if severity not in SEVERITY_ORDER:
            raise ValueError(f"未知严重度 {severity}")
        self.suggestions.append({
            "kind": kind, "title": title[:300], "body": body, "severity": severity,
            "evidence": _jsonable(evidence), "proposed_action": _jsonable(proposed_action),
            "subject_type": subject_type, "subject_id": subject_id, "dedupe_key": dedupe_key,
            "audience": audience,
        })


def _jsonable(value):
    return json.loads(json.dumps(value, default=str, ensure_ascii=False)) if value is not None else None


async def record_run(ctx: AgentContext, *, output: Any = None, status: str = "succeeded",
                     error: Optional[str] = None, input_digest: Any = None) -> AgentRun:
    """落库运行与建议。同一项目同一 Agent 的同一 dedupe_key 仍处于 open 时不重复建议。"""
    db = ctx.db
    run = AgentRun(
        project_id=ctx.project_id, agent_code=ctx.agent_code, trigger=ctx.trigger,
        subject_type=ctx.subject_type, subject_id=ctx.subject_id, engine=ctx.engine, status=status,
        input_digest=_jsonable(input_digest), tool_calls=ctx.tool_calls, output=_jsonable(output), error=error,
        started_by=ctx.actor_id, finished_at=utcnow_naive(),
        duration_ms=int((time.monotonic() - ctx._t0) * 1000),
    )
    db.add(run)
    await db.flush()
    created, skipped = [], 0
    for item in ctx.suggestions:
        if item.get("dedupe_key"):
            existing = (await db.execute(select(AgentSuggestion.id).where(
                AgentSuggestion.project_id == ctx.project_id,
                AgentSuggestion.agent_code == ctx.agent_code,
                AgentSuggestion.dedupe_key == item["dedupe_key"],
                AgentSuggestion.status.in_(("open", "accepted", "corrected")),
            ).limit(1))).scalar_one_or_none()
            if existing is not None:
                skipped += 1
                continue
        row = AgentSuggestion(run_id=run.id, project_id=ctx.project_id, agent_code=ctx.agent_code, **item)
        db.add(row)
        created.append(row)
    await db.flush()
    run.output = _jsonable({**(run.output or {}), "suggestions_created": len(created), "suggestions_deduplicated": skipped}) \
        if isinstance(run.output, dict) or run.output is None else run.output
    await db.flush()
    return run


def run_to_dict(run: AgentRun) -> dict:
    meta = AGENT_CATALOG.get(run.agent_code, {})
    return {
        "id": normalize_uuid(run.id), "project_id": normalize_uuid(run.project_id),
        "agent_code": run.agent_code, "agent_name": meta.get("name", run.agent_code),
        "trigger": run.trigger, "subject_type": run.subject_type, "subject_id": run.subject_id,
        "engine": run.engine, "status": run.status, "input_digest": run.input_digest,
        "tool_calls": run.tool_calls or [], "output": run.output, "error": run.error,
        "started_by": normalize_uuid(run.started_by) or None,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_ms": run.duration_ms,
    }


def suggestion_to_dict(row: AgentSuggestion) -> dict:
    meta = AGENT_CATALOG.get(row.agent_code, {})
    return {
        "id": normalize_uuid(row.id), "run_id": normalize_uuid(row.run_id),
        "project_id": normalize_uuid(row.project_id), "agent_code": row.agent_code,
        "agent_name": meta.get("name", row.agent_code), "kind": row.kind, "severity": row.severity,
        "title": row.title, "body": row.body, "evidence": row.evidence or [],
        "proposed_action": row.proposed_action, "subject_type": row.subject_type,
        "subject_id": row.subject_id, "audience": row.audience, "status": row.status,
        "decided_by": normalize_uuid(row.decided_by) or None,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "decision_note": row.decision_note, "correction": row.correction,
        "result_type": row.result_type, "result_id": row.result_id,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def get_suggestion(db: AsyncSession, suggestion_id: str, *, lock: bool = False) -> AgentSuggestion:
    query = select(AgentSuggestion).where(AgentSuggestion.id == normalize_uuid(suggestion_id))
    if lock:
        query = query.with_for_update()
    row = (await db.execute(query)).scalar_one_or_none()
    if row is None:
        raise NotFoundException("建议不存在")
    return row


async def decide(db: AsyncSession, row: AgentSuggestion, *, decision: str, actor_id: str,
                 note: Optional[str] = None, correction: Optional[dict] = None,
                 result_type: Optional[str] = None, result_id: Optional[str] = None) -> AgentSuggestion:
    """处置建议。只有 open 可被处置（CAS），避免两人同时处置产生两张整改单。"""
    if decision not in ("accepted", "rejected", "corrected", "resolved"):
        raise ValidationException("处置结果只能是 accepted/rejected/corrected/resolved")
    if decision == "rejected" and not (note or "").strip():
        raise ValidationException("驳回建议须写明理由，便于改进 Agent")
    if decision == "corrected" and not correction:
        raise ValidationException("修正须给出修正后的内容")
    from sqlalchemy import update
    allowed = ("open",) if decision != "resolved" else ("accepted", "corrected")
    result = await db.execute(update(AgentSuggestion).where(
        AgentSuggestion.id == row.id, AgentSuggestion.status.in_(allowed),
    ).values(status=decision, decided_at=utcnow_naive(), decision_note=note,
             correction=_jsonable(correction), result_type=result_type, result_id=result_id))
    if result.rowcount == 0:
        raise ConflictException("该建议已被处置，请刷新")
    row.decided_by = actor_id
    await db.flush()
    await db.refresh(row)
    return row


# ---------------------------------------------------------------- 语言模型（可选）

def llm_available() -> bool:
    try:
        from app.ai.factory import AIServiceFactory
        return AIServiceFactory.check_api_key()
    except Exception:  # pragma: no cover - 配置异常按不可用处理
        return False


async def llm_json(prompt: str, system: str, *, max_tokens: int = 1200) -> Optional[tuple[dict, str]]:
    """调用已配置的文本模型返回 JSON；未配置或失败返回 None（调用方回退规则文字并如实标注）。"""
    if not llm_available():
        return None
    try:
        from app.ai.factory import AIServiceFactory
        provider = AIServiceFactory.get_active_provider()
        text = await provider.complete_text(prompt, system, max_tokens=max_tokens, temperature=0.2, json_object=True)
        data = json.loads(text)
        if not isinstance(data, dict):
            return None
        return data, f"llm:{getattr(provider, 'model', provider.get_provider_name())}"
    except Exception as exc:  # 模型失败不能伪装成功
        logger.warning("文本模型调用失败，回退规则文字：%s", exc)
        return None
