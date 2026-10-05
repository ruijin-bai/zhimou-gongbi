"""质量检查员：从近期日报文字与照片观察中找疑似质量问题，提出检查建议（经人确认后形成质量整改单）。"""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.models.ai_observation import AIObservation
from app.models.daily_log import DailyLog
from app.services.siteloop.agent_runtime import AgentContext, record_run, run_to_dict
from app.services.siteloop.capture_agent import QUALITY_CUES

_SEVERE = ("裂缝", "露筋", "沉降", "不合格")


async def run(db: AsyncSession, *, project_id: str, actor_id: Optional[str], as_of: Optional[date] = None,
              days: int = 14, trigger: str = "manual") -> dict:
    as_of = as_of or date.today()
    ctx = AgentContext(db=db, project_id=project_id, agent_code="quality", actor_id=actor_id, trigger=trigger)
    logs = (await db.execute(select(DailyLog).where(
        DailyLog.project_id == project_id, DailyLog.date >= as_of - timedelta(days=days), DailyLog.date <= as_of))).scalars().all()
    ctx.tool("recent_daily_logs", {"days": days}, {"count": len(logs)})
    found = 0
    for log in logs:
        text = " ".join(filter(None, [log.issues, log.completion, log.process]))
        cues = [c for c in QUALITY_CUES if c in text]
        if not cues:
            continue
        found += 1
        sev = "high" if any(c in _SEVERE for c in cues) else "medium"
        ctx.suggest(kind="quality_issue", severity=sev, title=f"日报提及质量情况：{'、'.join(cues)}（{log.date}）",
                    body=f"摘录：{text[:200]}\n建议质检员现场检查并留存检测记录；属实则确认生成质量整改单。",
                    evidence=[{"type": "daily_log", "id": normalize_uuid(log.id), "label": f"{log.date} {log.process or ''}", "value": {"cues": cues}}],
                    proposed_action={"type": "create_issue", "category": "质量", "risk_level": sev,
                                     "title": f"质量检查：{'、'.join(cues)}", "deadline_days": 2 if sev == "high" else 5,
                                     "workpoint_id": normalize_uuid(log.workpoint_id)},
                    subject_type="daily_log", subject_id=normalize_uuid(log.id),
                    dedupe_key=f"quality:{normalize_uuid(log.id)}", audience="safety")
    obs = (await db.execute(select(AIObservation).where(AIObservation.project_id == project_id)
                            .order_by(AIObservation.created_at.desc()).limit(200))).scalars().all()
    ctx.tool("ai_observations", {"limit": 200}, {"count": len(obs)})
    for o in obs:
        try:
            fields = json.loads(o.fields or "{}")
        except (TypeError, ValueError):
            continue
        text = json.dumps(fields, ensure_ascii=False)
        cues = [c for c in QUALITY_CUES if c in text]
        if not cues:
            continue
        found += 1
        ctx.suggest(kind="quality_issue", severity="medium", title=f"照片AI观察提及：{'、'.join(cues)}",
                    body="来自既有照片识别观察（非人工确认）。建议现场复核。",
                    evidence=[{"type": "ai_observation", "id": normalize_uuid(o.id), "label": "照片AI观察", "value": {"cues": cues}}],
                    proposed_action={"type": "create_issue", "category": "质量", "risk_level": "medium",
                                     "title": f"质量复核：{'、'.join(cues)}", "deadline_days": 5},
                    subject_type="ai_observation", subject_id=normalize_uuid(o.id),
                    dedupe_key=f"quality-obs:{normalize_uuid(o.id)}", audience="safety")
    run_row = await record_run(ctx, output={"logs_scanned": len(logs), "found": found})
    return {"run": run_to_dict(run_row), "found": found}
