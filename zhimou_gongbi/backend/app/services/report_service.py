"""ReportService — 周月报聚合生成 + 编辑提交

重构要点（白总要求"周报月报自动化汇集"）：
- 文本栏目仍保序去重拼接（保留可读性）
- 新增结构化汇总：总人天/总机械台数/累计工程量/累计产值，从日报结构化字段 SUM
- 周月报模型加 total_person_days/total_machinery_days/total_quantity/total_output_value 字段
"""
import json
import logging
import os
import re
from datetime import date, datetime, time, timedelta
from typing import List, Optional, Sequence, Tuple

from sqlalchemy import select, and_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.models.report import WeeklyReport, MonthlyReport, ReportStatus
from app.models.daily_log import DailyLog, DailyLogStatus, DailyLogImage
from app.models.image import SiteImage
from app.schemas.report import WeeklyReportUpdate, MonthlyReportUpdate
from app.utils.date_utils import (
    date_range_list,
    get_month_range,
    get_month_string,
    get_week_range,
    parse_date,
    require_iso_week_start,
)
from app.utils.resource_aggregate import (
    machinery_stats,
)
from app.services.report_ledger_service import ReportLedgerService, METRIC_VERSION
from app.utils.resource_observations import format_observations, material_kind
from app.services.report_text_service import generated_text

logger = logging.getLogger(__name__)
REPORT_METRIC_VERSION = METRIC_VERSION


async def _assert_submission_sources(db: AsyncSession, report_kind: str, report_id: str) -> None:
    """提交只能使用可复现的冻结来源；历史缺摘要不能按校验通过处理。"""
    from app.services.report_source_service import ReportSourceService
    model = WeeklyReport if report_kind == "weekly" else MonthlyReport
    report = (await db.execute(select(model).where(model.id == report_id))).scalar_one()
    uses_value_report = bool((report.ledger_snapshot or {}).get("value_report"))
    integrity = await ReportSourceService.verify_integrity(
        db, report_kind=report_kind, report_id=report_id, include_optional_images=not uses_value_report,
    )
    if integrity["verdict"] == "changed":
        raise ConflictException("报告来源已变化，请查看来源差异并按最新事实重新生成修订后提交")
    if integrity["verdict"] != "intact":
        raise ValidationException("报告计算快照或业务来源无法完整校验，请保留草稿并重试；无需补照片或附件")
    impact = await ReportSourceService.correction_impact(
        db, report_kind=report_kind, report_id=report_id,
    )
    if impact["affected"]:
        raise ConflictException("报告引用实绩已有更正未纳入，请保留人工稿并显式按最新事实重算修订")


def _narrative_period(report, kind):
    return f"{report.week_start.isoformat()} ~ {report.week_end.isoformat()}" if kind == "weekly" else report.month


async def _decorate_narrative(report, payload, kind, db):
    """Do not mutate historical output when source integrity changes after generation."""
    if not payload.get("ai_narrative"):
        return payload
    from app.services.report_narrative_evidence_service import build_context, evaluate
    from app.services.report_source_service import ReportSourceService
    try:
        context = build_context(report, _narrative_period(report, kind))
    except ValidationException:
        context = None
    integrity = await ReportSourceService.verify_integrity(db, report_kind=kind, report_id=str(report.id),
        include_optional_images=not bool((report.ledger_snapshot or {}).get("value_report")))
    impact = await ReportSourceService.correction_impact(db, report_kind=kind, report_id=str(report.id))
    payload["ai_narrative"] = evaluate(payload["ai_narrative"], context,
        source_verdict=integrity["verdict"], correction_affected=impact["affected"])
    return payload


def _source_snapshot(logs: Sequence[DailyLog]) -> str:
    """Store source identities and observed revisions, not a claim of site certification."""
    rows = sorted(
        ({"id": str(log.id), "version": log.version} for log in logs),
        key=lambda item: item["id"],
    )
    return json.dumps({"daily_logs": rows}, ensure_ascii=False, sort_keys=True)


async def _freeze_report_sources(
    db: AsyncSession,
    *,
    report_kind: str,
    report_id,
    project_id: str,
    report_revision: int,
    logs: Sequence[DailyLog],
    start_date,
    end_date,
    workpoint_id=None,
    ledger_snapshot=None,
) -> None:
    """T13：生成报告时把来源逐条冻结到 `report_sources`。

    为什么必须在这里做（而不是只留 `source_snapshot` 那个 JSON 列）：
    - JSON 列无法逐项跳回原记录，也无法在影像**字节**被换掉时检出（R14 要求不能只校验 ID）；
    - JSON 列无法反查"某条实绩被更正后，哪些已发布报告受影响"。

    来源冻结与生成同事务；失败必须向调用方抛出，不能返回 source_state=captured 的假成功。
    当前统计来自日报，不能把未参与计算的实绩账本行标成报表来源。
    """
    from app.services.report_source_service import ReportSourceService
    if ledger_snapshot is not None:
        model = WeeklyReport if report_kind == "weekly" else MonthlyReport
        report = (await db.execute(select(model).where(model.id == report_id))).scalar_one()
        await ReportLedgerService.freeze(db, report_kind, report, ledger_snapshot)
        return

    project_ids = {str(log.project_id) for log in logs if log.project_id}
    scoped_project = project_id or (next(iter(project_ids)) if project_ids else None)
    if not scoped_project:
        raise ValidationException("报告来源冻结必须指定项目")

    images = []
    if logs:
        log_ids = [log.id for log in logs]
        image_rows = (
            await db.execute(
                select(SiteImage)
                .join(DailyLogImage, DailyLogImage.image_id == SiteImage.id)
                .where(DailyLogImage.daily_log_id.in_(log_ids))
            )
        ).scalars().all()
        images = list(image_rows)

    await ReportSourceService.freeze_sources(
        db, report_kind=report_kind, report_id=str(report_id), project_id=scoped_project,
        report_revision=report_revision, daily_logs=list(logs), images=images,
    )
    await db.flush()


async def _create_report_revision(model, report_id: str, reason: str, db: AsyncSession):
    previous = (
        await db.execute(select(model).where(model.id == report_id))
    ).scalar_one_or_none()
    if previous is None:
        raise NotFoundException("报表不存在")
    if previous.status != ReportStatus.submitted:
        raise ConflictException("只有已提交报表可以创建修订")
    period = model.week_start if model is WeeklyReport else model.month
    period_value = previous.week_start if model is WeeklyReport else previous.month
    latest = (
        await db.execute(
            select(model).where(
                model.project_id == previous.project_id,
                period == period_value,
                model.scope_key == previous.scope_key,
            ).order_by(model.revision_number.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if latest is None or latest.id != previous.id:
        raise ConflictException("已有更新的报表修订，请从最新版本继续")

    excluded = {
        "id", "status", "version", "revision_number", "revision_of_id",
        "revision_reason", "created_at", "updated_at",
    }
    values = {
        column.name: getattr(previous, column.name)
        for column in model.__table__.columns if column.name not in excluded
    }
    from app.services.report_narrative_evidence_service import mark_stale
    values["ai_narrative"] = mark_stale(values.get("ai_narrative"), "已创建新报告修订，旧AI仍引用上一报告上下文")
    draft = model(
        **values,
        status=ReportStatus.draft,
        version=1,
        revision_number=previous.revision_number + 1,
        revision_of_id=previous.id,
        revision_reason=reason,
    )
    try:
        async with db.begin_nested():
            db.add(draft)
            await db.flush()
            from app.services.report_source_service import ReportSourceService

            await ReportSourceService.copy_sources(
                db, report_kind="weekly" if model is WeeklyReport else "monthly",
                previous_report_id=str(previous.id), report_id=str(draft.id),
                report_revision=draft.revision_number,
            )
    except IntegrityError as exc:
        raise ConflictException("报表修订序号已存在，请刷新后重试") from exc
    return draft


def _plan_summary_line(plan: dict, period_label: str) -> str:
    """把计划兑现压缩成一行人话，前置到进度文本里（导出与人工阅读都要看得见）。"""
    if plan.get("plan_status") == "no_plan":
        return f"【计划兑现】未录入{period_label}计划，无法评估（请先在「计划兑现」页录入计划量与计划产值）"
    parts: List[str] = []
    if plan.get("plan_quantity_rate") is not None:
        parts.append(f"工程量计划完成率 {plan['plan_quantity_rate']}%")
    if plan.get("plan_output_rate") is not None:
        parts.append(f"产值计划完成率 {plan['plan_output_rate']}%")
    behind = [i for i in plan.get("plan_items", []) if i["status"] == "behind"]
    if behind:
        names = "、".join(i["task_name"] for i in behind[:3])
        parts.append(f"{len(behind)} 项滞后：{names}")
    if not parts:
        return f"【计划兑现】{period_label}已录入计划但无实际完成数据，完成率无法计算"
    return "【计划兑现】" + "；".join(parts)


ISSUE_STATUS_LABELS = {
    "open": "待整改",
    "dispatched": "已派发",
    "rectifying": "整改中",
    "resolved": "已整改待复查",
    "closed": "已销项",
    "voided": "已作废",
}

RISK_LABELS = {"critical": "重大", "high": "高", "medium": "中", "low": "低"}


def _issue_summary_line(bd: dict, period_label: str) -> str:
    """问题台账汇总行。只给「新增6/销项1/遗留4」没有行动价值，必须能追到具体哪一条。"""
    if not bd or not (bd["new_count"] or bd["closed_count"] or bd["open_count"]):
        return "【问题台账】本项目问题台账无记录（现场问题尚未登记）"
    parts = [
        f"本期新增 {bd['new_count']}",
        f"本期销项 {bd['closed_count']}",
        f"期末遗留 {bd['open_count']}",
    ]
    if bd["overdue_count"]:
        parts.append(f"其中逾期 {bd['overdue_count']}")
    if bd["ageing_count"]:
        parts.append(f"挂账超 7 天 {bd['ageing_count']}")
    return "【问题台账】" + " / ".join(parts)


def _issue_items_text(bd: dict, limit: int = 20) -> str:
    """遗留问题逐条清单：标题 / 风险 / 责任人 / 状态 / 已挂天数 / 期限。"""
    items = (bd or {}).get("items") or []
    if not items:
        return ""
    lines = []
    for it in items[:limit]:
        bits = [
            RISK_LABELS.get(it.get("risk_level") or "", it.get("risk_level") or "-") + "风险",
            it.get("responsibility") or "未指定责任人",
            it.get("status_label") or "未知",
        ]
        if it.get("age_days") is not None:
            bits.append(f"已挂 {it['age_days']} 天")
        if it.get("deadline"):
            due = f"期限 {it['deadline'][5:]}"
            if it.get("overdue_days"):
                due += f"（逾期 {it['overdue_days']} 天）"
            bits.append(due)
        lines.append(f"· {it['title']}（{'｜'.join(bits)}）")
    if len(items) > limit:
        lines.append(f"· …另有 {len(items) - limit} 条遗留问题，详见问题台账")
    return "\n".join(lines)


def _compose_issues(bd: dict, daily_parts: List[str]) -> Optional[str]:
    """问题汇总 = 台账汇总行 + 遗留问题逐条清单 + 日报现场问题原文（保留原始记录）。"""
    sections = [_issue_summary_line(bd, "本期")]
    items_text = _issue_items_text(bd)
    if items_text:
        sections.append("期末遗留清单：")
        sections.append(items_text)
    if daily_parts:
        sections.append("日报现场问题原文：")
        sections.append("\n".join(daily_parts))
    text = "\n".join(s for s in sections if s)
    return text or None


def _compose_progress(head_lines: List[str], body: str) -> str:
    """进度文本 = 摘要行（计划兑现/进度增量）+ 日报明细。摘要永远在最前，管理层一眼看到。"""
    heads = [line for line in head_lines if line]
    return ("\n".join(heads) + "\n" + body) if heads else body


async def _cross_month_note(
    db: AsyncSession, project_id, workpoint_id: Optional[str], start_date: date, end_date: date,
) -> str:
    """跨月对账说明：月报按自然月、周报按整周，跨月周会让「周报相加 ≠ 月报」。

    实测：四周周报合计 1,264 人天 / ¥1,554,663.60，月报 1,142 人天 / ¥1,413,697.20，
    差 122 人天 / ¥140,966（恰为 8-31 当天）。口径本没错，但系统一个字不说，
    管理层只会当成算错——这种"无声的口径差异"比算错更伤信任。
    """
    if not (start_date and end_date) or start_date.day != 1:
        return ""
    first_monday = start_date - timedelta(days=start_date.weekday())
    weeks = []
    cursor = first_monday
    while cursor <= end_date:
        weeks.append((cursor, cursor + timedelta(days=6)))
        cursor += timedelta(days=7)
    crossing = [(s, e) for s, e in weeks if s < start_date or e > end_date]
    if not crossing:
        return ""

    where = [
        DailyLog.status == DailyLogStatus.submitted,
        DailyLog.date >= start_date,
        DailyLog.date <= end_date,
    ]
    if workpoint_id:
        where.append(DailyLog.workpoint_id == workpoint_id)
    else:
        where.append(DailyLog.project_id == project_id)
    rows = (
        await db.execute(
            select(DailyLog.date, DailyLog.personnel_count, DailyLog.daily_output_value).where(and_(*where))
        )
    ).all()
    per_week: dict = {}
    for log_date, personnel, output in rows:
        for ws, _we in weeks:
            if ws <= log_date <= ws + timedelta(days=6):
                slot = per_week.setdefault(ws, {"days": 0, "person_days": 0, "output": 0.0})
                slot["days"] += 1
                slot["person_days"] += int(personnel or 0)
                slot["output"] += float(output or 0)
                break

    # 只把已经发生的月外天数算作"多算"：未来的日子谈不上多算，写进去只会误导。
    open_end = min(end_date, date.today())
    outside_total = 0
    pieces = []
    for ws, we in crossing:
        outside = sum(
            1 for i in range(7)
            if (lambda d: (d < start_date or d > end_date) and d <= open_end)(ws + timedelta(days=i))
        )
        outside_total += outside
        pieces.append(f"{ws.isoformat()}~{we.isoformat()}（其中 {outside} 天不在本月且已发生）")

    detail = "；".join(
        f"{ws.isoformat()}~{(ws + timedelta(days=6)).isoformat()} "
        f"已提交日报 {per_week.get(ws, {}).get('days', 0)} 篇 / "
        f"{per_week.get(ws, {}).get('person_days', 0)} 人天 / "
        f"¥{_fmt_num(per_week.get(ws, {}).get('output', 0.0))}"
        for ws, _we in weeks
    )
    return (
        f"【跨月对账】本月含 {len(crossing)} 个跨月周：{'、'.join(pieces)}。"
        f"周报按整周统计，多份周报相加会比月报多算这 {outside_total} 天，对账请以月报为准。"
        f"\n【各周数据】{detail}（仅统计已提交日报，与本报表口径一致）"
    )


async def _period_start_percent(
    db: AsyncSession, project_id, start_date, workpoint_id: Optional[str],
) -> Optional[int]:
    """期初完成度：区间开始前最后一份有完成度的已提交日报（与区间内口径一致）。"""
    where = [
        DailyLog.status == DailyLogStatus.submitted,
        DailyLog.date < start_date,
        DailyLog.completion_percent.isnot(None),
        DailyLog.project_id == project_id,
    ]
    if workpoint_id:
        where.append(DailyLog.workpoint_id == workpoint_id)
    result = await db.execute(
        select(DailyLog.completion_percent).where(and_(*where)).order_by(DailyLog.date.desc()).limit(1)
    )
    return result.scalar_one_or_none()


def _progress_delta_line(start_percent: Optional[int], last_percent: Optional[int], period_label: str) -> str:
    """完成度只给绝对值没有管理价值，核心是「本周/本月推进了多少」。"""
    if last_percent is None:
        return ""
    if start_percent is None:
        return f"【进度增量】形象进度 {last_percent}%（期初无日报完成度记录，无法计算{period_label}推进量）"
    delta = last_percent - start_percent
    sign = "+" if delta >= 0 else ""
    return f"【进度增量】形象进度 {start_percent}% → {last_percent}%（{period_label} {sign}{delta} pt）"


def _group_quantity_by_unit(logs: Sequence) -> dict:
    """把日报工程量按单位分组累加。

    项目级汇总里 m³、根、m²、m 混在一起，跨单位求和得到的是没有意义的数字
    （曾出现「本周 848 根」这种把混凝土方量算成根数的假合计）。
    """
    by_unit: dict = {}
    for log in logs:
        if getattr(log, "quantity_done", None) is None:
            continue
        unit = (getattr(log, "quantity_unit", None) or "").strip() or "未标单位"
        by_unit[unit] = by_unit.get(unit, 0.0) + float(log.quantity_done)
    return {u: round(v, 3) for u, v in by_unit.items()}


def _single_unit(by_unit: dict) -> Optional[str]:
    """只有唯一单位时才允许作为单一工程量口径（写入结构化字段）。"""
    return next(iter(by_unit)) if len(by_unit) == 1 else None


def _fmt_num(value) -> str:
    """千分位；整数不带小数，避免「1,234.00 m³」这种噪音。"""
    if value is None:
        return "-"
    num = float(value)
    if abs(num - round(num)) < 1e-9:
        return f"{int(round(num)):,}"
    return f"{num:,.2f}"


def _quantity_line(
    period_by_unit: dict, cumulative_by_unit: dict, contract_qty, period_label: str,
) -> str:
    """工程量按单位分列：本期量 / 累计量（占合同量）。

    跨单位相加（m³ + 根 + m²）是无意义的数字——项目级报表多单位分列，绝不给一个假合计。
    """
    items = [(u, v) for u, v in (period_by_unit or {}).items() if v]
    if not items:
        return ""
    items.sort(key=lambda kv: -kv[1])
    single = len(items) == 1
    parts = []
    for unit, total in items:
        seg = f"{unit} {_fmt_num(total)}"
        cum = (cumulative_by_unit or {}).get(unit)
        if cum is not None:
            seg += f"（累计 {_fmt_num(cum)}）"
            if single and contract_qty:
                seg += f"，占合同量 {cum / float(contract_qty) * 100:.1f}%"
        parts.append(seg)
    line = f"【工程量】{period_label} " + " / ".join(parts)
    if not single:
        line += "（多单位分列，不作跨单位合计）"
    return line


def _output_line(
    period_value, cumulative_value, contract_value, period_label: str,
    contract_note: Optional[str] = None,
) -> str:
    """产值同理：本期产值 / 累计产值 / 占合同额（合同额口径不全时不给占比）。"""
    if not period_value:
        return ""
    parts = [f"{period_label} ¥{_fmt_num(period_value)}"]
    if cumulative_value is not None:
        parts.append(f"累计 ¥{_fmt_num(cumulative_value)}")
        if contract_value and not contract_note:
            parts.append(f"占合同额 {cumulative_value / float(contract_value) * 100:.1f}%")
    line = "【产值】" + " / ".join(parts)
    if contract_note and cumulative_value is not None:
        line += f"（{contract_note}）"
    return line


def _project_progress_line(breakdown: Optional[dict], period_label: str) -> str:
    """项目级形象进度：分项完成度不能直接相加/相减，给均值与区间才诚实。"""
    if not breakdown:
        return ""
    values = [i["completion_percent"] for i in (breakdown.get("items") or [])
              if i.get("completion_percent") is not None]
    if not values:
        return ""
    avg = sum(values) / len(values)
    return (
        f"【形象进度】{period_label} {len(values)} 个有进度记录的分项：均值 {avg:.0f}%"
        f"（区间 {min(values)}%–{max(values)}%）；项目级不对不同分项的完成度做加减"
    )


def _completeness_line(c: Optional[dict], period_label: str) -> str:
    """数据完整性告警行。缺报必须显眼——残缺数据算出来的产值和完成度是假的。"""
    if not c or not c.get("expected_days"):
        return ""
    missing = c.get("missing_dates") or []
    head = f"应报 {c['expected_days']} 天 / 实报 {c['reported_days']} 天"
    if not missing:
        return f"【数据完整性】{period_label}{head}，无缺报"
    shown = "、".join(d[5:] for d in missing[:10])
    tail = f" 等 {len(missing)} 天" if len(missing) > 10 else ""
    return (
        f"【数据完整性】⚠ {period_label}{head}，缺报 {len(missing)} 天：{shown}{tail}"
        f"（缺报日无日报，工程量与产值不完整，须补报后再出报表）"
    )


async def _data_completeness(
    db: AsyncSession, project_id, workpoint_id: Optional[str],
    start_date, end_date, logs: Sequence,
) -> dict:
    """应报天数 vs 实报天数 + 缺报日期清单。

    应报口径：区间内、不早于开工日期、且不晚于今天（未到的日子不算缺报）。
    实报口径：区间内已有已提交日报的日期。
    """
    from app.models.project import Project
    from app.models.workpoint import Workpoint

    anchor = start_date
    if workpoint_id:
        wp = (
            await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        ).scalar_one_or_none()
        if wp and wp.start_date:
            anchor = max(anchor, wp.start_date)
    else:
        proj = (
            await db.execute(select(Project).where(Project.id == project_id))
        ).scalar_one_or_none()
        if proj and proj.start_date:
            anchor = max(anchor, proj.start_date)

    last = min(end_date, date.today())
    expected = date_range_list(anchor, last) if anchor <= last else []
    reported = {log.date for log in logs}
    missing = [d for d in expected if d not in reported]
    return {
        "expected_days": len(expected),
        "reported_days": len([d for d in expected if d in reported]),
        "missing_dates": [d.isoformat() for d in missing],
    }


async def _build_workpoint_breakdown(
    db: AsyncSession, logs: Sequence, plan: dict, end_date,
) -> Optional[dict]:
    """项目级报表的分项明细：每个分项一行（日报数/人天/台班/工程量/产值/完成度/计划完成率/红黄绿灯）。

    项目级报表如果不做分项拆分，项目经理看到的只是一堆全项目合计，无法定位哪个分项拖后腿。
    """
    from app.models.workpoint import Workpoint

    if not logs:
        return None

    wp_ids = list({log.workpoint_id for log in logs if log.workpoint_id})
    names = {
        str(w.id): w.name for w in (
            await db.execute(select(Workpoint).where(Workpoint.id.in_(wp_ids)))
        ).scalars().all()
    }
    plan_items = {i.get("workpoint_id"): i for i in (plan.get("plan_items") or []) if i.get("workpoint_id")}

    grouped: dict = {}
    for log in logs:
        grouped.setdefault(str(log.workpoint_id), []).append(log)

    items = []
    for wp_id, wp_logs in grouped.items():
        qty_unit = next((l.quantity_unit for l in wp_logs if l.quantity_unit), None)
        quantity = round(sum(float(l.quantity_done or 0) for l in wp_logs
                             if (l.quantity_unit or "") == (qty_unit or "")), 3) if qty_unit else None
        person_days = sum(int(l.personnel_count or 0) for l in wp_logs)
        m_stats = machinery_stats(wp_logs)
        completion = next((l.completion_percent for l in reversed(wp_logs) if l.completion_percent is not None), None)
        plan_item = plan_items.get(wp_id)
        plan_rate = plan_item.get("completion_rate") if plan_item else None
        if plan_item is None:
            status = "no_plan"
        else:
            status = plan_item.get("status") or "no_data"
        items.append({
            "workpoint_id": wp_id,
            "name": names.get(wp_id, "未命名分项"),
            "log_days": len({l.date for l in wp_logs}),
            "log_count": len(wp_logs),
            "person_days": person_days,
            "machinery_shifts": m_stats["total_shifts"] if m_stats else 0,
            "quantity": quantity,
            "unit": qty_unit,
            "output_value": round(sum(float(l.daily_output_value or 0) for l in wp_logs), 2),
            "completion_percent": completion,
            "plan_target_quantity": plan_item.get("planned_quantity") if plan_item else None,
            "plan_rate": plan_rate,
            "variance_quantity": plan_item.get("variance_quantity") if plan_item else None,
            "owner_name": plan_item.get("owner_name") if plan_item else None,
            "status": status,
        })

    risk_order = {"behind": 0, "at_risk": 1, "no_data": 2, "on_track": 3, "no_plan": 4}
    items.sort(key=lambda i: (risk_order.get(i["status"], 9), -i["output_value"]))
    return {
        "active_workpoints": len(items),
        "total_daily_logs": len(logs),
        "items": items,
    }


def _workpoint_ranking_lines(breakdown: Optional[dict], limit: int = 12) -> List[str]:
    """分项排行：先列滞后项（要抓的），再列产值前若干（要保的）。"""
    if not breakdown:
        return []
    items = breakdown.get("items") or []
    status_label = {"on_track": "达标", "at_risk": "预警", "behind": "滞后", "no_data": "无实际", "no_plan": "无计划"}
    lines: List[str] = []

    behind = [i for i in items if i["status"] in ("behind", "at_risk")]
    if behind:
        lines.append("【滞后分项】需重点跟踪：")
        for it in behind[:limit]:
            tail = [f"日报 {it['log_days']} 天"]
            if it.get("plan_rate") is not None:
                tail.append(f"计划完成率 {it['plan_rate']}%")
            if it.get("variance_quantity") is not None:
                tail.append(f"偏差 {it['variance_quantity']:+,.2f} {(it.get('unit') or '').strip()}".strip())
            if it.get("owner_name"):
                tail.append(f"责任人 {it['owner_name']}")
            lines.append(f"· {it['name']}（{'｜'.join(tail)}）{status_label.get(it['status'], '')}")

    top = [i for i in items if i["output_value"] > 0][:limit]
    if top:
        lines.append("【产值排行】本周完成前列：")
        for idx, it in enumerate(top, 1):
            tail = [f"日报 {it['log_days']} 天", f"产值 ¥{_fmt_num(it['output_value'])}"]
            if it.get("quantity") is not None:
                tail.append(f"工程量 {_fmt_num(it['quantity'])} {(it.get('unit') or '').strip()}".strip())
            if it.get("completion_percent") is not None:
                tail.append(f"形象进度 {it['completion_percent']}%")
            lines.append(f"{idx}. {it['name']}（{'｜'.join(tail)}）")
    return lines


async def _next_month_plan_text(
    db: AsyncSession, project_id, workpoint_id: Optional[str], month_end,
) -> str:
    """下月计划：汇总已录入的下月周计划任务。

    原实现写死"待制定"——那是占位符不是内容，交出去的月报不能带占位符。
    没有下月计划时明确说明"未录入"并给出录入入口，而不是假装已制定。
    """
    from app.models.production_plan import WeeklyPlanTask

    next_month = 1 if month_end.month == 12 else month_end.month + 1
    next_year = month_end.year + 1 if month_end.month == 12 else month_end.year
    next_start = date(next_year, next_month, 1)
    _, next_end = get_month_range(next_start)

    q = select(WeeklyPlanTask).where(
        WeeklyPlanTask.project_id == project_id,
        WeeklyPlanTask.week_start >= next_start,
        WeeklyPlanTask.week_start <= next_end,
    )
    if workpoint_id:
        q = q.where(WeeklyPlanTask.workpoint_id == workpoint_id)
    tasks = (
        await db.execute(q.order_by(WeeklyPlanTask.week_start, WeeklyPlanTask.name))
    ).scalars().all()

    if not tasks:
        return (
            f"未录入下月（{next_year}-{next_month:02d}）计划。"
            "请在「数据资产 → 计划兑现」录入下月计划任务后重新生成，"
            "报表将自动汇总计划工程量、计划产值与责任人。"
        )

    lines = []
    for task in tasks:
        bits = []
        if task.target_quantity is not None:
            bits.append(f"计划 {_fmt_num(task.target_quantity)} {(task.quantity_unit or '').strip()}".strip())
        if task.target_output_value is not None:
            bits.append(f"计划产值 ¥{_fmt_num(task.target_output_value)}")
        if task.owner_name:
            bits.append(f"责任人 {task.owner_name}")
        lines.append(
            f"· {task.week_start.isoformat()} 起：{task.name}"
            + (f"（{'｜'.join(bits)}）" if bits else "")
        )
    return "\n".join(lines)


async def _collect_evidence(
    db: AsyncSession, project_id, workpoint_id: Optional[str], start_date, end_date,
    max_workpoints: int = 30,
) -> Optional[dict]:
    """本期影像证据：总数 + 各分项首末对比。

    报表里的工程量和完成度必须能追到现场照片，否则「影像溯源」只是句口号。
    首末对比是最省篇幅、也最能说明「本周确实干了活」的证据形式。
    """
    from app.models.image import SiteImage
    from app.models.workpoint import Workpoint

    effective_time = func.coalesce(SiteImage.capture_time, SiteImage.created_at)
    where = [
        SiteImage.project_id == project_id,
        effective_time >= datetime.combine(start_date, time.min),
        effective_time <= datetime.combine(end_date, time.max),
    ]
    if workpoint_id:
        where.append(SiteImage.workpoint_id == workpoint_id)

    rows = (
        await db.execute(select(SiteImage).where(and_(*where)).order_by(effective_time))
    ).scalars().all()
    # 只统计磁盘上真有文件的影像：拿不出的文件不能当证据，缺失数量如实报出
    images = [i for i in rows if _image_on_disk(i)]
    missing_files = len(rows) - len(images)
    if not images:
        return {
            "total_images": 0,
            "missing_files": missing_files,
            "workpoint_count": 0,
            "items": [],
            "truncated": False,
        }

    names = {}
    wp_ids = list({i.workpoint_id for i in images if i.workpoint_id})
    if wp_ids:
        names = {
            str(w.id): w.name for w in (
                await db.execute(select(Workpoint).where(Workpoint.id.in_(wp_ids)))
            ).scalars().all()
        }

    grouped: dict = {}
    for image in images:
        key = str(image.workpoint_id) if image.workpoint_id else "__unassigned__"
        grouped.setdefault(key, []).append(image)

    def brief(image) -> dict:
        stamp = image.capture_time or image.created_at
        return {
            "image_id": str(image.id),
            "date": stamp.date().isoformat() if stamp else None,
            "filename": image.original_filename,
        }

    items = []
    for key, group in grouped.items():
        group.sort(key=lambda i: i.capture_time or i.created_at or datetime.min)
        items.append({
            "workpoint_id": None if key == "__unassigned__" else key,
            "workpoint_name": names.get(key, "未关联分项"),
            "count": len(group),
            "first": brief(group[0]),
            "last": brief(group[-1]),
        })
    items.sort(key=lambda i: -i["count"])

    return {
        "total_images": len(images),
        "missing_files": missing_files,
        "workpoint_count": len(items),
        "items": items[:max_workpoints],
        "truncated": len(items) > max_workpoints,
    }


def _image_on_disk(image) -> bool:
    """影像记录对应的文件是否真的存在（demo 种子数据的 file_path 大量指向不存在的文件）。"""
    for candidate in (image.thumbnail_path, image.file_path):
        from app.core.upload_paths import upload_reference_path
        candidate = upload_reference_path(candidate)
        if candidate and os.path.exists(candidate):
            return True
    return False


def _evidence_line(evidence: Optional[dict], period_label: str) -> str:
    """影像证据摘要行。没有影像就不提「影像溯源」——不假装。"""
    if not evidence:
        return f"【影像证据】{period_label}无影像记录（产值与进度缺少影像佐证）"
    if not evidence.get("total_images"):
        return (
            f"【影像证据】⚠ {period_label}有 {evidence.get('missing_files', 0)} 条影像记录但文件缺失，"
            "无法作为溯源证据（请检查影像归档）"
        )
    line = (
        f"【影像证据】{period_label}影像 {evidence['total_images']} 张，覆盖 {evidence['workpoint_count']} "
        "个分项，已生成首末对比（首张/末张影像可溯源）"
    )
    if evidence.get("missing_files"):
        line += f"；另有 {evidence['missing_files']} 条影像记录文件缺失，未能佐证"
    return line


async def _evidence_files(
    db: AsyncSession, project_id, workpoint_id: Optional[str], start_date, end_date,
) -> Tuple[List[Tuple[str, str]], int]:
    """本期影像的打包清单：[(zip 内相对路径, 磁盘绝对路径)]。

    按「分项/序号_拍摄日期」组织，导出后无需再整理即可作为上报或计量附件。
    """
    from app.models.image import SiteImage
    from app.models.workpoint import Workpoint

    effective_time = func.coalesce(SiteImage.capture_time, SiteImage.created_at)
    where = [
        SiteImage.project_id == project_id,
        effective_time >= datetime.combine(start_date, time.min),
        effective_time <= datetime.combine(end_date, time.max),
    ]
    if workpoint_id:
        where.append(SiteImage.workpoint_id == workpoint_id)

    images = (
        await db.execute(select(SiteImage).where(and_(*where)).order_by(effective_time))
    ).scalars().all()

    wp_ids = list({i.workpoint_id for i in images if i.workpoint_id})
    names = {}
    if wp_ids:
        names = {
            str(w.id): w.name for w in (
                await db.execute(select(Workpoint).where(Workpoint.id.in_(wp_ids)))
            ).scalars().all()
        }

    entries: List[Tuple[str, str]] = []
    missing = 0
    counters: dict = {}
    for image in images:
        from app.core.upload_paths import upload_reference_path
        path = upload_reference_path(image.file_path)
        if not path or not os.path.exists(path):
            missing += 1
            continue
        folder = _safe_filename(names.get(str(image.workpoint_id), "未关联分项"))
        seq = counters.get(folder, 0) + 1
        counters[folder] = seq
        stamp = image.capture_time or image.created_at
        day = stamp.date().isoformat() if stamp else "unknown"
        ext = os.path.splitext(path)[1] or ".jpg"
        entries.append((f"{folder}/{seq:03d}_{day}{ext}", path))
    return entries, missing


def _safe_filename(name: str) -> str:
    """文件名安全化：去掉路径分隔符与 Windows 非法字符（分项名里常有「·」「/」）。"""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", (name or "").strip()) or "未命名"
    return cleaned[:80]


async def _period_baseline(
    db: AsyncSession, project_id, workpoint_id: Optional[str], end_date,
) -> dict:
    """累计口径参照系：截至区间末各单位的累计工程量 + 累计产值 + 合同量/合同额。

    工程量按日报单位分组累加（m³ 与 t、根 相加没有意义）；项目级合同工程量因各分项
    单位不同不作汇总。合同额口径不完整时（并非所有分项都录了合同额）返回覆盖率，
    由展示层说明「不具备计算占比的条件」，而不是给出一个虚高的占比。
    """
    from app.models.workpoint import Workpoint, WorkpointStatus

    where = [
        # 产值口径：只计**已发布**（已批准）的日报，与产值模块保持一致
        DailyLog.output_value_published_at.isnot(None),
        DailyLog.date <= end_date,
    ]
    if workpoint_id:
        where.append(DailyLog.workpoint_id == workpoint_id)
    else:
        where.append(DailyLog.project_id == project_id)

    output_sum = (
        await db.execute(select(func.sum(DailyLog.daily_output_value)).where(and_(*where)))
    ).scalar()

    qty_rows = (
        await db.execute(
            select(DailyLog.quantity_unit, func.sum(DailyLog.quantity_done))
            .where(and_(*where))
            .group_by(DailyLog.quantity_unit)
        )
    ).all()
    by_unit = {
        (unit or "未标单位"): float(total or 0)
        for unit, total in qty_rows if total is not None
    }

    if workpoint_id:
        wp = (
            await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        ).scalar_one_or_none()
        contract_qty = float(wp.quantity_value) if wp and wp.quantity_value is not None else None
        contract_value = float(wp.output_value) if wp and wp.output_value is not None else None
        contract_value_coverage = None
    else:
        contract_qty = None
        contract_value = (
            await db.execute(
                select(func.sum(Workpoint.output_value)).where(Workpoint.project_id == project_id)
            )
        ).scalar()
        rows = (
            await db.execute(
                select(func.count(), func.count(Workpoint.output_value)).where(
                    Workpoint.project_id == project_id,
                    Workpoint.status == WorkpointStatus.active,
                )
            )
        ).one()
        total_nodes, covered_nodes = int(rows[0] or 0), int(rows[1] or 0)
        project_output = float(contract_value) if contract_value is not None else 0.0
        # 口径不完整：有分项没录合同额，或累计产值已超合同额（说明合同额缺项）
        incomplete = (bool(total_nodes) and covered_nodes < total_nodes) or (
            project_output > 0 and float(output_sum or 0) > project_output
        )
        contract_value_coverage = (covered_nodes, total_nodes) if incomplete else None

    return {
        "cumulative_quantity_by_unit": by_unit,
        "cumulative_output_value": float(output_sum) if output_sum is not None else None,
        "contract_quantity": contract_qty,
        "contract_value": float(contract_value) if contract_value is not None else None,
        "contract_value_coverage": contract_value_coverage,
    }


def _contract_note(baseline: dict) -> Optional[str]:
    """合同额口径不全时给一句说明，用于替代虚高的占比。"""
    coverage = baseline.get("contract_value_coverage")
    if not coverage:
        return None
    covered, total = coverage
    if total and covered < total:
        return f"合同额口径不完整：{total} 个分项中仅 {covered} 个已录入合同额，暂不计算占比"
    return "累计产值已超合同额，合同额口径需核实，暂不计算占比"


class ReportService:
    """周报月报服务"""

    @staticmethod
    async def _issue_breakdown(
        db, project_id, workpoint_id: Optional[str], start, end, fact_cutoff=None,
    ) -> dict:
        """问题台账：本期新增 / 本期销项 / 期末遗留 + 遗留清单。

        口径（原实现只有下界没有上界，"区间新增"实际是累计值）：
        - 新增：created_at ∈ [start 00:00, end 23:59:59]
        - 销项：resolved_at ∈ [start, end]
        - 期末遗留：created_at <= end 且未在 end 之前销项 —— 按时间轴判定，不看当前状态
          （历史周报必须反映"那一周结束时"的状态，而不是今天的状态）
        """
        from app.models.issue import Issue

        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end, time.max)
        if fact_cutoff is not None:
            end_dt = min(end_dt, fact_cutoff)

        where = [Issue.project_id == project_id]
        if fact_cutoff is not None:
            where.append(Issue.created_at <= fact_cutoff)
        if workpoint_id:
            where.append(Issue.workpoint_id == workpoint_id)
        rows = (
            await db.execute(select(Issue).where(and_(*where)).order_by(Issue.created_at))
        ).scalars().all()

        def closed_by_end(issue) -> bool:
            return issue.resolved_at is not None and issue.resolved_at <= end_dt

        new_items = [i for i in rows if start_dt <= i.created_at <= end_dt]
        closed_items = [i for i in rows if i.resolved_at and start_dt <= i.resolved_at <= end_dt]
        open_items = [i for i in rows if i.created_at <= end_dt and not closed_by_end(i)]

        items = []
        for issue in open_items:
            created = issue.created_at.date() if issue.created_at else None
            age_days = (end - created).days if created else None
            overdue_days = (end - issue.deadline).days if issue.deadline and issue.deadline < end else 0
            items.append({
                "title": issue.title,
                "category": issue.category,
                "risk_level": issue.risk_level,
                "responsibility": issue.responsibility,
                "status": issue.status.value if issue.status else None,
                "status_label": ISSUE_STATUS_LABELS.get(
                    issue.status.value if issue.status else "", "未知"
                ),
                "created_date": created.isoformat() if created else None,
                "age_days": age_days,
                "deadline": issue.deadline.isoformat() if issue.deadline else None,
                "overdue_days": overdue_days,
                "ageing": bool(age_days is not None and age_days >= 7),
            })

        risk_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        items.sort(key=lambda i: (-i["overdue_days"], risk_order.get(i["risk_level"], 9), -(i["age_days"] or 0)))

        return {
            "new_count": len(new_items),
            "closed_count": len(closed_items),
            "open_count": len(open_items),
            "overdue_count": sum(1 for i in items if i["overdue_days"] > 0),
            "ageing_count": sum(1 for i in items if i["ageing"]),
            "items": items,
        }

    @staticmethod
    def _fulfillment_status(rate: Optional[float]) -> str:
        """计划兑现状态灯。无实际数据不判定，绝不把「没干」包装成「正常」。"""
        if rate is None:
            return "no_data"
        if rate >= 100:
            return "on_track"
        if rate >= 90:
            return "at_risk"
        return "behind"

    @staticmethod
    def _worst_status(statuses: List[str]) -> Optional[str]:
        """整体状态取分项中最差的一档（管理视角只关心最坏情况）。"""
        order = ["no_data", "at_risk", "behind"]
        worst = None
        for s in statuses:
            if s == "on_track":
                continue
            if worst is None or order.index(s) > order.index(worst):
                worst = s
        return worst or ("on_track" if statuses else None)

    @staticmethod
    async def _plan_comparison(
        db: AsyncSession, project_id, start, end, workpoint_id: Optional[str],
    ) -> dict:
        """计划 vs 实际对照。

        没有计划参照系的周报只是日报流水账。本方法产出：
        - 明细：工序 / 计划量 / 实际量 / 完成率 / 偏差 / 责任人 / 状态灯
        - 汇总：计划量 / 计划产值 / 工程量完成率 / 产值完成率 / 整体状态
        无计划任务时返回 plan_status="no_plan"，供报表明确标注"未录入计划，无法评估"。
        """
        from app.models.production_plan import WeeklyPlanTask
        from app.models.workpoint import Workpoint

        q = select(WeeklyPlanTask).where(
            WeeklyPlanTask.project_id == project_id,
            WeeklyPlanTask.week_start >= start,
            WeeklyPlanTask.week_start <= end,
        )
        if workpoint_id:
            q = q.where(WeeklyPlanTask.workpoint_id == workpoint_id)
        tasks = (await db.execute(q)).scalars().all()
        if not tasks:
            return {
                "plan_status": "no_plan", "target_quantity": None, "target_output_value": None,
                "plan_quantity_rate": None, "plan_output_rate": None, "plan_comparison": None,
                "plan_unit": None, "plan_items": [],
            }

        wp_ids = list({t.workpoint_id for t in tasks})
        wp_names = {
            str(w.id): w.name for w in (
                await db.execute(select(Workpoint).where(Workpoint.id.in_(wp_ids)))
            ).scalars().all()
        }
        logs = (await db.execute(
            select(DailyLog).where(and_(
                DailyLog.workpoint_id.in_(wp_ids),
                DailyLog.status == DailyLogStatus.submitted,
                DailyLog.date >= start,
                DailyLog.date <= end,
            ))
        )).scalars().all()
        logs_by_wp: dict = {}
        for log in logs:
            logs_by_wp.setdefault(str(log.workpoint_id), []).append(log)

        items: List[dict] = []
        unit = tasks[0].quantity_unit
        mixed_unit = any((t.quantity_unit or "").strip().casefold() != (unit or "").strip().casefold() for t in tasks)
        total_target_qty = 0.0
        total_actual_qty = 0.0
        has_qty = False
        total_target_value = 0.0
        total_actual_value = 0.0
        has_target_value = False

        for task in tasks:
            wp_logs = logs_by_wp.get(str(task.workpoint_id), [])
            target_qty = float(task.target_quantity or 0)
            # 单位一致才累加工程量，避免 m³ 与 t 混加
            matching = [log for log in wp_logs if (log.quantity_unit or "").strip().casefold() == (task.quantity_unit or "").strip().casefold()]
            actual_qty = round(sum(float(log.quantity_done or 0) for log in matching), 3) if matching else None
            actual_value = round(sum(float(log.daily_output_value or 0) for log in wp_logs), 2)
            target_value = float(task.target_output_value) if task.target_output_value is not None else (
                round(target_qty * float(task.unit_price or 0), 2) if task.unit_price is not None else None
            )
            qty_rate = round(actual_qty / target_qty * 100, 1) if actual_qty is not None and target_qty > 0 else None
            value_rate = round(actual_value / target_value * 100, 1) if target_value and target_value > 0 else None
            rate = qty_rate if qty_rate is not None else value_rate
            items.append({
                "workpoint_id": str(task.workpoint_id) if task.workpoint_id else None,
                "workpoint_name": wp_names.get(str(task.workpoint_id), "未命名分项"),
                "task_name": task.name,
                "unit": task.quantity_unit,
                "planned_quantity": round(target_qty, 3),
                "actual_quantity": actual_qty,
                "completion_rate": rate,
                "variance_quantity": round(actual_qty - target_qty, 3) if actual_qty is not None else None,
                "planned_value": target_value,
                "actual_value": actual_value,
                "owner_name": task.owner_name,
                "status": ReportService._fulfillment_status(rate),
            })
            if not mixed_unit:
                total_target_qty += target_qty
                if actual_qty is not None:
                    total_actual_qty += actual_qty
                    has_qty = True
            if target_value is not None:
                has_target_value = True
                total_target_value += target_value
            total_actual_value += actual_value

        plan_qty_rate = round(total_actual_qty / total_target_qty * 100, 1) if not mixed_unit and has_qty and total_target_qty > 0 else None
        plan_value_rate = round(total_actual_value / total_target_value * 100, 1) if has_target_value and total_target_value > 0 else None
        return {
            "plan_status": ReportService._worst_status([i["status"] for i in items]) or "no_data",
            "target_quantity": round(total_target_qty, 3) if not mixed_unit else None,
            "target_output_value": round(total_target_value, 2) if has_target_value else None,
            "plan_quantity_rate": plan_qty_rate,
            "plan_output_rate": plan_value_rate,
            "plan_comparison": json.dumps(items, ensure_ascii=False),
            "plan_unit": None if mixed_unit else unit,
            "plan_items": items,
        }

    # ===== 周报 =====

    @staticmethod
    async def list_weekly_reports(
        db: AsyncSession, workpoint_id: Optional[str] = None,
        project_id: Optional[str] = None, allow_all: bool = False,
    ) -> List[dict]:
        """周报列表"""
        if not project_id and not allow_all:
            raise ForbiddenException("报表列表必须指定已授权项目")
        query = select(WeeklyReport).order_by(WeeklyReport.week_start.desc())
        if workpoint_id:
            query = query.where(WeeklyReport.workpoint_id == workpoint_id)
        if project_id:
            query = query.where(WeeklyReport.project_id == project_id)
        result = await db.execute(query)
        reports = result.scalars().all()
        return [_weekly_to_dict(r) for r in reports]

    @staticmethod
    async def generate_weekly_report(
        week_start: str, workpoint_id: Optional[str], db: AsyncSession,
        regenerate: bool = False, project_id: Optional[str] = None,
        as_of: Optional[date] = None, fact_cutoff: Optional[datetime] = None,
    ) -> dict:
        """生成周报草稿（聚合指定周日报；workpoint_id 为空=项目级汇总；regenerate=True 覆盖重算）"""
        # 确定项目：指定分项 → 取所属项目；否则项目级（workpoint_id=None）用传入 project_id
        is_project_level = not workpoint_id
        if is_project_level:
            if not project_id:
                raise ValidationException("项目级汇总需指定 project_id")
        else:
            from app.models.workpoint import Workpoint
            wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
            workpoint = wp_result.scalar_one_or_none()
            if workpoint is None:
                raise NotFoundException("分项不存在")
            project_id = workpoint.project_id

        from app.models.project import Project
        from app.utils.date_utils import require_report_week_start, get_report_week_range
        project = await db.get(Project, str(project_id))
        if project is None:
            raise NotFoundException("项目不存在")
        start_date = require_report_week_start(parse_date(week_start), project.weekly_report_end_weekday)
        end_date = get_report_week_range(start_date, project.weekly_report_end_weekday)[1]
        effective_as_of = as_of or end_date
        if not start_date <= effective_as_of <= end_date:
            raise ValidationException("as_of 必须在报告期间内")

        # 检查是否已存在（regenerate 时删除旧草稿后重建）
        existing = await db.execute(
            select(WeeklyReport).where(
                and_(
                    WeeklyReport.week_start == start_date,
                    WeeklyReport.project_id == project_id,
                    WeeklyReport.workpoint_id.is_(None) if is_project_level else WeeklyReport.workpoint_id == workpoint_id,
                )
            ).order_by(WeeklyReport.revision_number.desc(), WeeklyReport.created_at.desc()).limit(1)
        )
        existing_report = existing.scalar_one_or_none()
        kept_narrative = None
        revision_number = 1
        revision_of_id = None
        revision_reason = None
        if existing_report:
            if existing_report.status == ReportStatus.submitted:
                raise ConflictException("已提交周报不可重算，请创建修订")
            if not regenerate:
                raise ValidationException("该周报已存在")
            # 重算是刷新聚合数据，不该顺手删掉 AI 综述/人工改动之外的成果
            from app.services.report_narrative_evidence_service import mark_stale
            kept_narrative = mark_stale(existing_report.ai_narrative, "报告已重算，旧AI尚未核对新的冻结上下文")
            revision_number = existing_report.revision_number
            revision_of_id = existing_report.revision_of_id
            revision_reason = existing_report.revision_reason
            await db.delete(existing_report)
            await db.flush()

        ledger = await ReportLedgerService.capture(db, project_id=project_id, workpoint_id=workpoint_id,
            start_date=start_date, as_of=effective_as_of, fact_cutoff=fact_cutoff, report_kind='weekly')
        cutoff = datetime.fromisoformat(ledger["scope"]["fact_cutoff"])
        logs = await ReportLedgerService.approved_logs(db, project_id=project_id, workpoint_id=workpoint_id,
            start_date=start_date, as_of=effective_as_of, fact_cutoff=cutoff)

        # 可选资源保留逐条观察，不推算人天、台班或唯一设备数。
        progress_parts = [f"{log.date.isoformat()}: {log.completion or '无记录'}" for log in logs]
        observations = ledger["resource_observations"]
        personnel_summary = format_observations(observations, "personnel")
        machinery_summary = format_observations(observations, "machinery")
        materials_summary = format_observations(observations, "materials")
        materials_kind = material_kind(observations)
        issues_parts = [f"{log.date.isoformat()}: {log.issues}" for log in logs if log.issues and log.issues != "无"]
        next_plans = [log.next_day_plan for log in logs if log.next_day_plan and log.next_day_plan != "待补充"]

        # 问题台账（Issue 实体）：本期新增 / 本期销项 / 期末遗留 + 逐条清单
        issues_bd = await ReportService._issue_breakdown(
            db, project_id, None if is_project_level else workpoint_id, start_date, effective_as_of, fact_cutoff=cutoff,
        )

        metrics = ReportLedgerService.metrics(ledger)
        total_person_days = observations["person_days"]
        total_machinery_days = observations["machinery_shifts"]
        total_quantity, qty_unit = metrics["total_quantity"], metrics["quantity_unit"]
        total_output_value = metrics["total_output_value"]
        cumulative_qty = metrics["cumulative_quantity"]
        last_percent, start_percent = metrics["completion_percent"], metrics["completion_percent_start"]
        baseline, plan = metrics, metrics
        completeness = await _data_completeness(db, project_id, workpoint_id, start_date, effective_as_of, logs)
        breakdown = await ReportLedgerService.breakdown(db, ledger, logs) if is_project_level else None
        images = [item for item in ledger["records"] if item["source_kind"] == "image"]
        evidence = {"records_count": len(images), "total_images": 0, "workpoint_count": len({item["data"].get("workpoint_id") for item in images}),
            "items": [], "verification_basis": "冻结影像记录；文件字节与可用性由来源校验/导出核验，未将记录存在当作原件通过。"}
        head_lines = []
        body = ReportLedgerService.progress(ledger, logs)
        text = generated_text(ledger, {"progress": _compose_progress(head_lines, body),
            "personnel_summary": personnel_summary, "machinery_summary": machinery_summary,
            "materials_summary": materials_summary, "issues_summary": _compose_issues(issues_bd, issues_parts),
            "next_week_plan": "；".join(dict.fromkeys(next_plans)) if next_plans else ""}, existing_report)

        report = WeeklyReport(
            project_id=project_id,
            week_start=start_date,
            week_end=end_date,
            workpoint_id=workpoint_id,
            progress=text["progress"],
            workpoint_breakdown=json.dumps(breakdown, ensure_ascii=False) if breakdown else None,
            personnel_summary=text["personnel_summary"],
            machinery_summary=text["machinery_summary"],
            materials_summary=text["materials_summary"],
            materials_kind=materials_kind,
            issues_summary=text["issues_summary"],
            next_week_plan=text["next_week_plan"],
            # 结构化汇总字段
            total_person_days=total_person_days,
            total_machinery_days=total_machinery_days,
            total_quantity=round(total_quantity, 3) if total_quantity is not None else None,
            quantity_unit=qty_unit,
            total_output_value=round(total_output_value, 2) if total_output_value is not None else None,
            completion_percent=last_percent,
            completion_percent_start=start_percent,
            cumulative_quantity=cumulative_qty,
            cumulative_output_value=baseline["cumulative_output_value"],
            contract_quantity=baseline["contract_quantity"],
            contract_value=baseline["contract_value"],
            expected_days=completeness["expected_days"],
            reported_days=completeness["reported_days"],
            missing_dates=json.dumps(completeness["missing_dates"], ensure_ascii=False),
            issue_stats=json.dumps(issues_bd, ensure_ascii=False),
            evidence=json.dumps(evidence, ensure_ascii=False) if evidence else None,
            ai_narrative=kept_narrative,
            # 计划兑现对照
            plan_status=plan["plan_status"],
            target_quantity=plan["target_quantity"],
            target_output_value=plan["target_output_value"],
            plan_quantity_rate=plan["plan_quantity_rate"],
            plan_output_rate=plan["plan_output_rate"],
            plan_comparison=plan["plan_comparison"],
            status=ReportStatus.draft,
            version=1,
            revision_number=revision_number,
            revision_of_id=revision_of_id,
            revision_reason=revision_reason,
            source_snapshot=_source_snapshot(logs),
            source_state="captured",
            metric_version=REPORT_METRIC_VERSION,
            ledger_snapshot=ledger, as_of=effective_as_of, fact_cutoff=cutoff,
            source_cutoff_at=utcnow_naive(),
        )
        try:
            async with db.begin_nested():
                db.add(report)
                await db.flush()
        except IntegrityError as exc:
            raise ConflictException("该范围的周报修订序号已存在，请刷新后重试") from exc

        logger.info("生成周报: %s~%s, 日报数=%d", start_date, end_date, len(logs))
        # T13 接线：把本次生成实际引用的来源**逐条冻结**，否则报告里每个数字都无法跳回原记录，
        # 也无法在源影像字节被换掉时检出（R14）。
        await _freeze_report_sources(
            db, report_kind="weekly", report_id=report.id, project_id=project_id,
            report_revision=revision_number, logs=logs,
            start_date=start_date, end_date=end_date, workpoint_id=workpoint_id, ledger_snapshot=ledger,
        )
        return _weekly_to_dict(report)

    @staticmethod
    async def generate_all_weekly(week_start: str, project_id: str, db: AsyncSession) -> List[dict]:
        """一键刷新周报：只对本周「有施工记录或有计划」的分项生成。

        原实现遍历项目下全部分项——莱基项目 602 个节点会生成 602 份空周报，
        既制造垃圾数据也掩盖真正有施工的分项。
        """
        from app.models.production_plan import WeeklyPlanTask

        from app.models.project import Project
        from app.utils.date_utils import require_report_week_start, get_report_week_range
        project = await db.get(Project, str(project_id))
        if project is None:
            raise NotFoundException("项目不存在")
        start = require_report_week_start(parse_date(week_start), project.weekly_report_end_weekday)
        end = get_report_week_range(start, project.weekly_report_end_weekday)[1]
        # Include existing ISO plan weeks overlapping the business report week.
        # This selects their workpoints; it does not split or redate plan quantities.
        planning_start = get_week_range(start)[0]

        log_wps = set(
            str(x) for x in (
                await db.execute(
                    select(DailyLog.workpoint_id).where(
                        DailyLog.project_id == project_id,
                        DailyLog.date >= start,
                        DailyLog.date <= end,
                        DailyLog.status == DailyLogStatus.submitted,
                    ).distinct()
                )
            ).scalars().all() if x
        )
        plan_wps = set(
            str(x) for x in (
                await db.execute(
                    select(WeeklyPlanTask.workpoint_id).where(
                        WeeklyPlanTask.project_id == project_id,
                        WeeklyPlanTask.week_start >= planning_start,
                        WeeklyPlanTask.week_start <= end,
                    ).distinct()
                )
            ).scalars().all() if x
        )
        from app.services.ledger_statistics_service import LedgerStatisticsService
        ledger_rows = await LedgerStatisticsService.read_entries(db, project_id=project_id, start_date=start, as_of=end)
        targets = sorted(log_wps | plan_wps | {row["workpoint_id"] for row in ledger_rows})
        logger.info(
            "批量生成周报 %s~%s：有施工/计划的分项 %d 个（跳过无记录节点）",
            start, end, len(targets),
        )

        results = []
        for wp_id in targets:
            try:
                async with db.begin_nested():
                    generated = await ReportService.generate_weekly_report(week_start, wp_id, db, regenerate=True)
                results.append(generated)
            except Exception as e:  # 单个分项失败不影响整体
                logger.warning("批量生成周报失败 workpoint=%s: %s", wp_id, e)
        return results

    @staticmethod
    async def generate_all_monthly(month: str, project_id: str, db: AsyncSession) -> List[dict]:
        """一键刷新月报：只对本月「有施工记录或有计划」的分项生成（同周报口径）。"""
        from app.models.production_plan import WeeklyPlanTask

        start_date = parse_date(f"{month}-01")
        _, end_date = get_month_range(start_date)

        log_wps = set(
            str(x) for x in (
                await db.execute(
                    select(DailyLog.workpoint_id).where(
                        DailyLog.project_id == project_id,
                        DailyLog.date >= start_date,
                        DailyLog.date <= end_date,
                        DailyLog.status == DailyLogStatus.submitted,
                    ).distinct()
                )
            ).scalars().all() if x
        )
        plan_wps = set(
            str(x) for x in (
                await db.execute(
                    select(WeeklyPlanTask.workpoint_id).where(
                        WeeklyPlanTask.project_id == project_id,
                        WeeklyPlanTask.week_start >= start_date,
                        WeeklyPlanTask.week_start <= end_date,
                    ).distinct()
                )
            ).scalars().all() if x
        )
        from app.services.ledger_statistics_service import LedgerStatisticsService
        ledger_rows = await LedgerStatisticsService.read_entries(db, project_id=project_id, start_date=start_date, as_of=end_date)
        targets = sorted(log_wps | plan_wps | {row["workpoint_id"] for row in ledger_rows})
        logger.info("批量生成月报 %s：有施工/计划的分项 %d 个（跳过无记录节点）", month, len(targets))

        results = []
        for wp_id in targets:
            try:
                async with db.begin_nested():
                    generated = await ReportService.generate_monthly_report(month, wp_id, db, regenerate=True)
                results.append(generated)
            except Exception as e:
                logger.warning("批量生成月报失败 workpoint=%s: %s", wp_id, e)
        return results

    @staticmethod
    async def evidence_pack(report: dict, db: AsyncSession) -> dict:
        """把某份周/月报对应区间的影像整理成打包清单（供 ZIP 导出）。

        返回 {"entries": [(zip内路径, 磁盘路径)], "missing": 文件缺失条数}
        """
        if report.get("week_start"):
            start_date = parse_date(report["week_start"])
            end_date = parse_date(report["week_end"] or report["week_start"])
        elif report.get("month"):
            start_date = parse_date(f"{report['month']}-01")
            _, end_date = get_month_range(start_date)
        else:
            return {"entries": [], "missing": 0}
        entries, missing = await _evidence_files(
            db, report.get("project_id"), report.get("workpoint_id"), start_date, end_date,
        )
        return {"entries": entries, "missing": missing}

    @staticmethod
    async def generate_ai_narrative(report_id: str, kind: str, db: AsyncSession) -> dict:
        """调用真实模型为报表生成「本期综述 + 风险提示 + 下期计划建议」。

        去降级：模型不可用/失败时抛 AIServiceUnavailable，不写库、不套模板。
        """
        from app.services.ai_narrative_service import AINarrativeService
        from app.services.report_narrative_evidence_service import build_context
        if kind not in ("weekly", "monthly"):
            raise ValidationException("报表类型只能是 weekly 或 monthly")
        is_weekly = kind == "weekly"
        model = WeeklyReport if is_weekly else MonthlyReport
        result = await db.execute(select(model).where(model.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("报表不存在")

        if report.status == ReportStatus.submitted:
            raise ConflictException("已提交报表不可重新生成 AI 综述，请先创建修订")
        await _assert_submission_sources(db, kind, report_id)
        context = build_context(report, _narrative_period(report, kind))
        expected_version = report.version
        narrative = await AINarrativeService.generate(context, period="周" if is_weekly else "月")
        # The model call is outside the row lock. Re-read and verify before attaching its result.
        current = (await db.execute(select(model).where(model.id == report_id)
            .execution_options(populate_existing=True).with_for_update())).scalar_one_or_none()
        if current is None or current.status != ReportStatus.draft or current.version != expected_version:
            raise ConflictException("模型生成期间报告已修改或提交，结果未附到当前稿；请刷新后重试")
        refreshed = build_context(current, _narrative_period(current, kind))
        if refreshed["context_sha256"] != context["context_sha256"]:
            raise ConflictException("模型生成期间冻结事实或报告版本已变化，结果未采纳")
        await _assert_submission_sources(db, kind, report_id)
        current.ai_narrative = json.dumps(narrative, ensure_ascii=False)
        current.version += 1
        await db.flush()
        logger.info("AI 综述已生成 report=%s kind=%s model=%s", report_id, kind, narrative.get("model"))
        return narrative

    @staticmethod
    async def get_weekly_report(report_id: str, db: AsyncSession) -> dict:
        """周报详情"""
        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")
        return await _decorate_narrative(report, _weekly_to_dict(report), "weekly", db)

    @staticmethod
    async def update_weekly_report(report_id: str, data: WeeklyReportUpdate, db: AsyncSession) -> dict:
        """更新周报"""
        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")
        if report.status == ReportStatus.submitted:
            raise ConflictException("已提交周报不可直接编辑，请创建修订")

        for field in ["progress", "personnel_summary", "machinery_summary", "materials_summary", "issues_summary", "next_week_plan"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(report, field, value)

        report.version += 1
        await db.flush()
        return _weekly_to_dict(report)

    @staticmethod
    async def submit_weekly_report(report_id: str, db: AsyncSession) -> dict:
        """提交周报"""
        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id).with_for_update())
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")
        if report.status == ReportStatus.submitted:
            raise ConflictException("周报已提交")
        await _assert_submission_sources(db, "weekly", report_id)
        report.status = ReportStatus.submitted
        await db.flush()
        return _weekly_to_dict(report)

    @staticmethod
    async def create_weekly_revision(report_id: str, reason: str, db: AsyncSession) -> dict:
        draft = await _create_report_revision(WeeklyReport, report_id, reason, db)
        return _weekly_to_dict(draft)

    # ===== 月报 =====

    @staticmethod
    async def list_monthly_reports(
        db: AsyncSession, workpoint_id: Optional[str] = None,
        project_id: Optional[str] = None, allow_all: bool = False,
    ) -> List[dict]:
        """月报列表"""
        if not project_id and not allow_all:
            raise ForbiddenException("报表列表必须指定已授权项目")
        query = select(MonthlyReport).order_by(MonthlyReport.month.desc())
        if workpoint_id:
            query = query.where(MonthlyReport.workpoint_id == workpoint_id)
        if project_id:
            query = query.where(MonthlyReport.project_id == project_id)
        result = await db.execute(query)
        reports = result.scalars().all()
        return [_monthly_to_dict(r) for r in reports]

    @staticmethod
    async def generate_monthly_report(
        month: str, workpoint_id: Optional[str], db: AsyncSession,
        regenerate: bool = False, project_id: Optional[str] = None,
        as_of: Optional[date] = None, fact_cutoff: Optional[datetime] = None,
    ) -> dict:
        """生成月报草稿（workpoint_id 为空=项目级汇总；regenerate=True 时覆盖重算）"""
        # 解析月份
        year, mon = month.split("-")
        start_date = parse_date(f"{year}-{mon}-01")
        _, end_date = get_month_range(start_date)

        effective_as_of = as_of or end_date
        if not start_date <= effective_as_of <= end_date:
            raise ValidationException("as_of 必须在报告期间内")

        # 确定项目：指定分项 → 取所属项目；否则项目级用传入 project_id
        is_project_level = not workpoint_id
        if is_project_level:
            if not project_id:
                raise ValidationException("项目级汇总需指定 project_id")
        else:
            from app.models.workpoint import Workpoint
            wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
            workpoint = wp_result.scalar_one_or_none()
            if workpoint is None:
                raise NotFoundException("分项不存在")
            project_id = workpoint.project_id

        # 检查是否已存在（regenerate 时删除旧草稿后重建）
        existing = await db.execute(
            select(MonthlyReport).where(
                and_(
                    MonthlyReport.month == month,
                    MonthlyReport.project_id == project_id,
                    MonthlyReport.workpoint_id.is_(None) if is_project_level else MonthlyReport.workpoint_id == workpoint_id,
                )
            ).order_by(MonthlyReport.revision_number.desc(), MonthlyReport.created_at.desc()).limit(1)
        )
        existing_report = existing.scalar_one_or_none()
        kept_narrative = None
        revision_number = 1
        revision_of_id = None
        revision_reason = None
        if existing_report:
            if existing_report.status == ReportStatus.submitted:
                raise ConflictException("已提交月报不可重算，请创建修订")
            if not regenerate:
                raise ValidationException("该月报已存在")
            # 同周报：重算不应丢失已生成的 AI 综述
            from app.services.report_narrative_evidence_service import mark_stale
            kept_narrative = mark_stale(existing_report.ai_narrative, "报告已重算，旧AI尚未核对新的冻结上下文")
            revision_number = existing_report.revision_number
            revision_of_id = existing_report.revision_of_id
            revision_reason = existing_report.revision_reason
            await db.delete(existing_report)
            await db.flush()

        # 月报冻结下月参考计划；正文只读取该版快照。
        ledger = await ReportLedgerService.capture(db, project_id=project_id, workpoint_id=workpoint_id,
            start_date=start_date, as_of=effective_as_of, fact_cutoff=fact_cutoff, next_month_after=end_date, report_kind='monthly')
        cutoff = datetime.fromisoformat(ledger["scope"]["fact_cutoff"])
        logs = await ReportLedgerService.approved_logs(db, project_id=project_id, workpoint_id=workpoint_id,
            start_date=start_date, as_of=effective_as_of, fact_cutoff=cutoff)

        # 聚合：文本栏目保留明细，人员/机械/材料走真汇总
        progress_parts = [f"第{log.date.day}天: {log.completion or '无记录'}" for log in logs]
        observations = ledger["resource_observations"]
        personnel_summary = format_observations(observations, "personnel")
        machinery_summary = format_observations(observations, "machinery")
        materials_summary = format_observations(observations, "materials")
        materials_kind = material_kind(observations)
        issues_parts = [f"第{log.date.day}天: {log.issues}" for log in logs if log.issues and log.issues != "无"]

        # 问题台账（Issue 实体）：本月新增 / 本期销项 / 期末遗留 + 逐条清单
        issues_bd = await ReportService._issue_breakdown(
            db, project_id, None if is_project_level else workpoint_id, start_date, effective_as_of, fact_cutoff=cutoff,
        )

        metrics = ReportLedgerService.metrics(ledger)
        total_person_days = observations["person_days"]
        total_machinery_days = observations["machinery_shifts"]
        total_quantity, qty_unit = metrics["total_quantity"], metrics["quantity_unit"]
        total_output_value = metrics["total_output_value"]
        cumulative_qty = metrics["cumulative_quantity"]
        last_percent, start_percent = metrics["completion_percent"], metrics["completion_percent_start"]
        baseline, plan = metrics, metrics
        completeness = await _data_completeness(db, project_id, workpoint_id, start_date, effective_as_of, logs)
        breakdown = await ReportLedgerService.breakdown(db, ledger, logs) if is_project_level else None
        images = [item for item in ledger["records"] if item["source_kind"] == "image"]
        evidence = {"records_count": len(images), "total_images": 0, "workpoint_count": len({item["data"].get("workpoint_id") for item in images}),
            "items": [], "verification_basis": "冻结影像记录；文件字节与可用性由来源校验/导出核验，未将记录存在当作原件通过。"}
        head_lines = []
        monthly_body = ReportLedgerService.progress(ledger, logs)
        next_month_plan = ReportLedgerService.next_month_plan(ledger)
        text = generated_text(ledger, {"progress": _compose_progress(head_lines, monthly_body),
            "personnel_summary": personnel_summary, "machinery_summary": machinery_summary,
            "materials_summary": materials_summary, "issues_summary": _compose_issues(issues_bd, issues_parts),
            "next_month_plan": next_month_plan}, existing_report)

        report = MonthlyReport(
            project_id=project_id,
            month=month,
            workpoint_id=workpoint_id,
            progress=text["progress"],
            workpoint_breakdown=json.dumps(breakdown, ensure_ascii=False) if breakdown else None,
            personnel_summary=text["personnel_summary"],
            machinery_summary=text["machinery_summary"],
            materials_summary=text["materials_summary"],
            materials_kind=materials_kind,
            issues_summary=text["issues_summary"],
            next_month_plan=text["next_month_plan"],
            total_person_days=total_person_days,
            total_machinery_days=total_machinery_days,
            total_quantity=round(total_quantity, 3) if total_quantity is not None else None,
            quantity_unit=qty_unit,
            total_output_value=round(total_output_value, 2) if total_output_value is not None else None,
            completion_percent=last_percent,
            completion_percent_start=start_percent,
            cumulative_quantity=cumulative_qty,
            cumulative_output_value=baseline["cumulative_output_value"],
            contract_quantity=baseline["contract_quantity"],
            contract_value=baseline["contract_value"],
            expected_days=completeness["expected_days"],
            reported_days=completeness["reported_days"],
            missing_dates=json.dumps(completeness["missing_dates"], ensure_ascii=False),
            issue_stats=json.dumps(issues_bd, ensure_ascii=False),
            evidence=json.dumps(evidence, ensure_ascii=False) if evidence else None,
            ai_narrative=kept_narrative,
            # 计划兑现对照（与周报同口径）
            plan_status=plan["plan_status"],
            target_quantity=plan["target_quantity"],
            target_output_value=plan["target_output_value"],
            plan_quantity_rate=plan["plan_quantity_rate"],
            plan_output_rate=plan["plan_output_rate"],
            plan_comparison=plan["plan_comparison"],
            status=ReportStatus.draft,
            version=1,
            revision_number=revision_number,
            revision_of_id=revision_of_id,
            revision_reason=revision_reason,
            source_snapshot=_source_snapshot(logs),
            source_state="captured",
            metric_version=REPORT_METRIC_VERSION,
            ledger_snapshot=ledger, as_of=effective_as_of, fact_cutoff=cutoff,
            source_cutoff_at=utcnow_naive(),
        )
        try:
            async with db.begin_nested():
                db.add(report)
                await db.flush()
        except IntegrityError as exc:
            raise ConflictException("该范围的月报修订序号已存在，请刷新后重试") from exc

        logger.info("生成月报: %s, 日报数=%d", month, len(logs))
        # T13 接线（与周报同一套实现，避免两套口径）
        await _freeze_report_sources(
            db, report_kind="monthly", report_id=report.id, project_id=project_id,
            report_revision=revision_number, logs=logs,
            start_date=start_date, end_date=end_date, workpoint_id=workpoint_id, ledger_snapshot=ledger,
        )
        return _monthly_to_dict(report)

    @staticmethod
    async def get_monthly_report(report_id: str, db: AsyncSession) -> dict:
        """月报详情"""
        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")
        return await _decorate_narrative(report, _monthly_to_dict(report), "monthly", db)

    @staticmethod
    async def update_monthly_report(report_id: str, data: MonthlyReportUpdate, db: AsyncSession) -> dict:
        """更新月报"""
        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")
        if report.status == ReportStatus.submitted:
            raise ConflictException("已提交月报不可直接编辑，请创建修订")

        for field in ["progress", "personnel_summary", "machinery_summary", "materials_summary", "issues_summary", "next_month_plan"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(report, field, value)

        report.version += 1
        await db.flush()
        return _monthly_to_dict(report)

    @staticmethod
    async def submit_monthly_report(report_id: str, db: AsyncSession) -> dict:
        """提交月报"""
        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id).with_for_update())
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")
        if report.status == ReportStatus.submitted:
            raise ConflictException("月报已提交")
        await _assert_submission_sources(db, "monthly", report_id)
        report.status = ReportStatus.submitted
        await db.flush()
        return _monthly_to_dict(report)

    @staticmethod
    async def create_monthly_revision(report_id: str, reason: str, db: AsyncSession) -> dict:
        draft = await _create_report_revision(MonthlyReport, report_id, reason, db)
        return _monthly_to_dict(draft)


def _weekly_to_dict(r: WeeklyReport) -> dict:
    from app.utils.date_utils import get_report_week_range
    calendar = ((r.ledger_snapshot or {}).get("value_report") or {}).get("report_context", {}).get("reporting_calendar") or {}
    end_weekday = calendar.get("weekly_report_end_weekday")
    canonical = get_report_week_range(r.week_start, end_weekday)[0] if r.week_start else None
    valid_calendar = bool(r.week_start and canonical == r.week_start and r.week_end == r.week_start + timedelta(days=6))
    basis = "business_week" if end_weekday is not None and valid_calendar else "legacy_period" if r.week_start and r.week_start.weekday() else "iso_week"
    return {
        "id": str(r.id),
        "project_id": str(r.project_id) if r.project_id else None,
        "week_start": r.week_start.isoformat() if r.week_start else None,
        "period_basis": basis,
        "reporting_calendar": calendar or None,
        "canonical_week_start": canonical.isoformat() if canonical else None,
        "week_end": r.week_end.isoformat() if r.week_end else None,
        "workpoint_id": str(r.workpoint_id) if r.workpoint_id else None,
        "progress": r.progress,
        "personnel_summary": r.personnel_summary,
        "machinery_summary": r.machinery_summary,
        "materials_summary": r.materials_summary,
        "materials_kind": r.materials_kind,
        "expected_days": r.expected_days,
        "reported_days": r.reported_days,
        "missing_dates": _load_json_list(r.missing_dates),
        "issue_stats": _load_json_dict(r.issue_stats),
        "issues_summary": r.issues_summary,
        "next_week_plan": r.next_week_plan,
        "total_person_days": r.total_person_days,
        "total_machinery_days": r.total_machinery_days,
        "total_quantity": float(r.total_quantity) if r.total_quantity is not None else None,
        "quantity_unit": r.quantity_unit,
        "total_output_value": float(r.total_output_value) if r.total_output_value is not None else None,
        "completion_percent": r.completion_percent,
        "completion_percent_start": r.completion_percent_start,
        "progress_delta": _progress_delta(r.completion_percent_start, r.completion_percent),
        "cumulative_quantity": float(r.cumulative_quantity) if r.cumulative_quantity is not None else None,
        "cumulative_output_value": float(r.cumulative_output_value) if r.cumulative_output_value is not None else None,
        "contract_quantity": float(r.contract_quantity) if r.contract_quantity is not None else None,
        "contract_value": float(r.contract_value) if r.contract_value is not None else None,
        "plan_status": r.plan_status,
        "target_quantity": float(r.target_quantity) if r.target_quantity is not None else None,
        "target_output_value": float(r.target_output_value) if r.target_output_value is not None else None,
        "plan_quantity_rate": float(r.plan_quantity_rate) if r.plan_quantity_rate is not None else None,
        "plan_output_rate": float(r.plan_output_rate) if r.plan_output_rate is not None else None,
        "plan_comparison": _load_plan_comparison(r.plan_comparison),
        "workpoint_breakdown": _load_json_dict(r.workpoint_breakdown),
        "evidence": _load_json_dict(r.evidence),
        "ai_narrative": _load_json_dict(r.ai_narrative),
        "status": r.status.value if r.status else "draft",
        "version": r.version,
        "revision_number": r.revision_number,
        "revision_of_id": str(r.revision_of_id) if r.revision_of_id else None,
        "revision_reason": r.revision_reason,
        "source_snapshot": _load_json_dict(r.source_snapshot),
        "source_state": r.source_state,
        "metric_version": r.metric_version,
        "ledger_snapshot": r.ledger_snapshot,
        "value_report": (r.ledger_snapshot or {}).get("value_report"),
        "physical_progress": (r.ledger_snapshot or {}).get("physical_progress"),
        "resource_observations": (r.ledger_snapshot or {}).get("resource_observations"),
        "resource_policy": "resource-observations-v1" if (r.ledger_snapshot or {}).get("resource_observations") else "legacy_resource_counts",
        "as_of": r.as_of.isoformat() if r.as_of else None,
        "fact_cutoff": r.fact_cutoff.isoformat() if r.fact_cutoff else None,
        "source_cutoff_at": r.source_cutoff_at.isoformat() if r.source_cutoff_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _load_json_list(raw: Optional[str]) -> List:
    """JSON 文本列 → 列表；损坏时返回空列表而非抛错（报表读取不能因一条脏数据崩掉）。"""
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        logger.warning("报表 JSON 列解析失败，按空处理")
        return []


def _load_json_dict(raw: Optional[str]) -> Optional[dict]:
    """JSON 文本列 → 字典；无内容或损坏时返回 None。"""
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        logger.warning("报表 JSON 列解析失败，按空处理")
        return None


def _load_plan_comparison(raw: Optional[str]) -> List[dict]:
    """计划对照明细以 JSON 文本落库，输出时反序列化。"""
    return _load_json_list(raw)


def _monthly_to_dict(r: MonthlyReport) -> dict:
    return {
        "id": str(r.id),
        "project_id": str(r.project_id) if r.project_id else None,
        "month": r.month,
        "workpoint_id": str(r.workpoint_id) if r.workpoint_id else None,
        "progress": r.progress,
        "personnel_summary": r.personnel_summary,
        "machinery_summary": r.machinery_summary,
        "materials_summary": r.materials_summary,
        "materials_kind": r.materials_kind,
        "expected_days": r.expected_days,
        "reported_days": r.reported_days,
        "missing_dates": _load_json_list(r.missing_dates),
        "issue_stats": _load_json_dict(r.issue_stats),
        "issues_summary": r.issues_summary,
        "next_month_plan": r.next_month_plan,
        "total_person_days": r.total_person_days,
        "total_machinery_days": r.total_machinery_days,
        "total_quantity": float(r.total_quantity) if r.total_quantity is not None else None,
        "quantity_unit": r.quantity_unit,
        "total_output_value": float(r.total_output_value) if r.total_output_value is not None else None,
        "completion_percent": r.completion_percent,
        "completion_percent_start": r.completion_percent_start,
        "progress_delta": _progress_delta(r.completion_percent_start, r.completion_percent),
        "cumulative_quantity": float(r.cumulative_quantity) if r.cumulative_quantity is not None else None,
        "cumulative_output_value": float(r.cumulative_output_value) if r.cumulative_output_value is not None else None,
        "contract_quantity": float(r.contract_quantity) if r.contract_quantity is not None else None,
        "contract_value": float(r.contract_value) if r.contract_value is not None else None,
        "plan_status": r.plan_status,
        "target_quantity": float(r.target_quantity) if r.target_quantity is not None else None,
        "target_output_value": float(r.target_output_value) if r.target_output_value is not None else None,
        "plan_quantity_rate": float(r.plan_quantity_rate) if r.plan_quantity_rate is not None else None,
        "plan_output_rate": float(r.plan_output_rate) if r.plan_output_rate is not None else None,
        "plan_comparison": _load_plan_comparison(r.plan_comparison),
        "workpoint_breakdown": _load_json_dict(r.workpoint_breakdown),
        "evidence": _load_json_dict(r.evidence),
        "ai_narrative": _load_json_dict(r.ai_narrative),
        "status": r.status.value if r.status else "draft",
        "version": r.version,
        "revision_number": r.revision_number,
        "revision_of_id": str(r.revision_of_id) if r.revision_of_id else None,
        "revision_reason": r.revision_reason,
        "source_snapshot": _load_json_dict(r.source_snapshot),
        "source_state": r.source_state,
        "metric_version": r.metric_version,
        "ledger_snapshot": r.ledger_snapshot,
        "value_report": (r.ledger_snapshot or {}).get("value_report"),
        "physical_progress": (r.ledger_snapshot or {}).get("physical_progress"),
        "resource_observations": (r.ledger_snapshot or {}).get("resource_observations"),
        "resource_policy": "resource-observations-v1" if (r.ledger_snapshot or {}).get("resource_observations") else "legacy_resource_counts",
        "as_of": r.as_of.isoformat() if r.as_of else None,
        "fact_cutoff": r.fact_cutoff.isoformat() if r.fact_cutoff else None,
        "source_cutoff_at": r.source_cutoff_at.isoformat() if r.source_cutoff_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _progress_delta(start_percent: Optional[int], last_percent: Optional[int]) -> Optional[int]:
    """本期推进量（pt）。期初无记录时为 None——不拿 0 冒充数据。"""
    if start_percent is None or last_percent is None:
        return None
    return last_percent - start_percent
