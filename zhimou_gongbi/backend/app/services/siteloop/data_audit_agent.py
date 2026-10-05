"""数据审核员：审批前对待审报量做可解释检查，结果作为建议附在审核队列，不替审批人决定。"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.fact_ledger import ActualEntry, WorkTask
from app.models.image import SiteImage
from app.services.siteloop.agent_runtime import AgentContext, record_run, run_to_dict
from app.services.siteloop.capture_agent import format_decimal


async def audit_logs(db: AsyncSession, *, project_id: str, actor_id: Optional[str], log_ids: Optional[List[str]] = None,
                     trigger: str = "manual") -> dict:
    ctx = AgentContext(db=db, project_id=project_id, agent_code="data_audit", actor_id=actor_id, trigger=trigger)
    q = select(DailyLog).where(DailyLog.project_id == project_id)
    if log_ids:
        q = q.where(DailyLog.id.in_([normalize_uuid(i) for i in log_ids]))
    else:
        q = q.where(DailyLog.status == DailyLogStatus.pending_review)
    logs = (await db.execute(q)).scalars().all()
    ctx.tool("pending_daily_logs", {"explicit": bool(log_ids)}, {"count": len(logs)})
    flags_by_log = defaultdict(list)
    task_ids = {normalize_uuid(l.work_task_id) for l in logs if l.work_task_id}
    tasks = {normalize_uuid(t.id): t for t in (await db.execute(select(WorkTask).where(WorkTask.id.in_(task_ids)))).scalars().all()} if task_ids else {}
    ledger = (await db.execute(select(ActualEntry).where(ActualEntry.work_task_id.in_(task_ids)))).scalars().all() if task_ids else []
    ctx.tool("ledger_history", {"tasks": len(task_ids)}, {"rows": len(ledger)})
    net, daily = defaultdict(Decimal), defaultdict(lambda: defaultdict(Decimal))
    for e in ledger:
        k = normalize_uuid(e.work_task_id)
        net[k] += Decimal(e.quantity)
        daily[k][e.occurrence_date] += Decimal(e.quantity)

    for log in logs:
        lid = normalize_uuid(log.id)
        tid = normalize_uuid(log.work_task_id) if log.work_task_id else None
        task = tasks.get(tid) if tid else None
        qty_txt = format_decimal(Decimal(log.quantity_done)) if log.quantity_done is not None else ""
        label = f"{log.date.isoformat()} {log.process or ''} {qty_txt}{log.quantity_unit or ''}"
        base_ev = {"type": "daily_log", "id": lid, "label": label,
                   "value": {"quantity": str(log.quantity_done) if log.quantity_done is not None else None, "unit": log.quantity_unit}}
        if task is None:
            continue
        q = Decimal(log.quantity_done) if log.quantity_done is not None else None
        # 1 疑似重复
        if q is not None:
            dups = (await db.execute(select(DailyLog).where(
                DailyLog.project_id == project_id, DailyLog.work_task_id == log.work_task_id, DailyLog.date == log.date,
                DailyLog.id != log.id, DailyLog.status != DailyLogStatus.returned,
                DailyLog.quantity_done == log.quantity_done))).scalars().all()
            if dups:
                ctx.suggest(kind="duplicate_report", severity="high", title=f"疑似重复报量：{label}",
                            body="同一施工任务同一天存在相同数量的另一份有效日报；若属不同班次/作业面，请在审核意见中说明，否则退回。",
                            evidence=[base_ev] + [{"type": "daily_log", "id": normalize_uuid(d.id), "label": f"同日同量 {d.status.value}", "value": None} for d in dups],
                            proposed_action={"type": "return_or_explain"}, subject_type="daily_log", subject_id=lid,
                            dedupe_key=f"dup:{lid}", audience="engineering")
                flags_by_log[lid].append("duplicate")
        # 2 超目标累计
        if q is not None and task.target_quantity:
            after = net[tid] + q
            if after > Decimal(task.target_quantity) * Decimal("1.05"):
                ctx.suggest(kind="exceeds_target", severity="high", title=f"批准后累计将超目标量：{label}",
                            body=f"已入账净量{format_decimal(net[tid])}，本次{format_decimal(q)}，合计{format_decimal(after)}，超过目标量{format_decimal(Decimal(task.target_quantity))}{task.unit}的105%。请核实是否计量重复或目标量需变更。",
                            evidence=[base_ev, {"type": "work_task", "id": tid, "label": "任务目标量", "value": {"target": str(task.target_quantity), "net": str(net[tid])}}],
                            proposed_action={"type": "verify_quantity"}, subject_type="daily_log", subject_id=lid,
                            dedupe_key=f"exceed:{lid}", audience="engineering")
                flags_by_log[lid].append("exceeds_target")
        # 3 异常产量
        hist = [v for d, v in daily[tid].items() if d < log.date and v > 0]
        if q is not None and len(hist) >= 5:
            med = Decimal(str(statistics.median(hist)))
            if med > 0 and q > med * 3:
                ctx.suggest(kind="outlier_quantity", severity="medium", title=f"单日产量异常偏高：{label}",
                            body=f"本次{format_decimal(q)}{task.unit}，该任务历史日产量中位数{format_decimal(med.quantize(Decimal('0.1')))}，超过3倍。请核对是否为多日累计或单位错误。",
                            evidence=[base_ev, {"type": "metric", "id": "median_daily", "label": f"历史{len(hist)}个有效日中位数", "value": str(med)}],
                            proposed_action={"type": "verify_quantity"}, subject_type="daily_log", subject_id=lid,
                            dedupe_key=f"outlier:{lid}", audience="engineering")
                flags_by_log[lid].append("outlier")
        # 4 证据照片日期 / 复用
        image_rows = (await db.execute(select(SiteImage).join(DailyLogImage, DailyLogImage.image_id == SiteImage.id)
                                       .where(DailyLogImage.daily_log_id == log.id))).scalars().all()
        ctx.tool("image_metadata", {"daily_log_id": lid}, {"images": len(image_rows)})
        for img in image_rows:
            shot = img.capture_time or img.created_at
            if shot and abs((shot.date() - log.date).days) > 1:
                ctx.suggest(kind="evidence_date_mismatch", severity="medium", title=f"佐证照片拍摄日期与施工日期不符：{label}",
                            body=f"照片时间{shot.date()}，日报日期{log.date}。请确认是否使用了旧照片。",
                            evidence=[base_ev, {"type": "site_image", "id": normalize_uuid(img.id), "label": img.original_filename or "照片", "value": shot.isoformat()}],
                            proposed_action={"type": "verify_evidence"}, subject_type="daily_log", subject_id=lid,
                            dedupe_key=f"imgdate:{lid}:{normalize_uuid(img.id)}", audience="engineering")
                flags_by_log[lid].append("evidence_date")
            if img.content_sha256:
                reused = (await db.execute(select(DailyLogImage.daily_log_id).join(SiteImage, SiteImage.id == DailyLogImage.image_id)
                                           .where(SiteImage.project_id == project_id, SiteImage.content_sha256 == img.content_sha256,
                                                  DailyLogImage.daily_log_id != log.id))).scalars().all()
                if reused:
                    ctx.suggest(kind="evidence_reused", severity="medium", title=f"同一照片被多份日报引用：{label}",
                                body="相同内容的照片已作为其他日报的佐证，可能重复报量。",
                                evidence=[base_ev] + [{"type": "daily_log", "id": normalize_uuid(r), "label": "另一份引用该照片的日报", "value": None} for r in reused[:5]],
                                proposed_action={"type": "verify_evidence"}, subject_type="daily_log", subject_id=lid,
                                dedupe_key=f"imgreuse:{lid}", audience="engineering")
                    flags_by_log[lid].append("evidence_reused")
        # 5 价格依据缺失（不影响审批数量，影响产值）
        if task.unit_price is None or not task.currency:
            ctx.suggest(kind="missing_price", severity="low", title=f"施工任务缺少单价依据，批准后不计产值：{task.process_name or task.process_code}",
                        body="数量可正常审批入账；产值需商务配置清单单价及币种后才计算。",
                        evidence=[{"type": "work_task", "id": tid, "label": task.process_name or task.process_code, "value": None}],
                        proposed_action={"type": "configure_price"}, subject_type="work_task", subject_id=tid,
                        dedupe_key=f"price:{tid}", audience="commercial")
    run = await record_run(ctx, output={"checked": len(logs), "flags": {k: v for k, v in flags_by_log.items()}})
    return {"run": run_to_dict(run), "checked": len(logs), "flags": dict(flags_by_log)}
