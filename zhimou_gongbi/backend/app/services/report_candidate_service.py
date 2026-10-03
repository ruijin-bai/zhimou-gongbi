"""今日待填分项候选 — 把「选分项」从检索题变成确认题

## 为什么需要它

莱基项目有 **602 个工点、548 个末级分项**，名称是整句英文 BOQ 描述
（"Provide and cast Grade 30 concrete for 1200mm bored piles on land..."）。
「新建日报 → 从 548 项里选一个分项」本质上是让现场技术员每天做一次
**分类学检索**——而技术员的心智模型是"我今天在哪个作业面干什么"，
不是"这一项属于 BILL NO.5 还是 BILL NO.6"。用计价结构（BOQ 清单）
去要求施工组织，是设计上的错配。

## 真实规律（已用莱基数据验证）

1. **同一工点连续多日施工**是最常见形态（09-16、09-17 连续填同一桥梁工点）；
2. **一天可能填多个工点**（09-12 一天填了 7 个）；
3. 周计划（若已排）指明本周作业面，但**不保证每周都有**（莱基 09-14 那周就漏排了）。

所以候选不依赖计划完整性，而由「施工连续性」推导：

    候选 = 昨日填过 ∪ 最近计划周涉及 ∪ 本人近期高频

再标注「今日是否已填」，技术员看到的是一份**待确认清单**，
点一下即可进入填报——不必再做检索。

## 设计取舍

- **不硬依赖计划**：计划缺周时自动回退到"最近一个不晚于目标日期的计划周"，
  并在 `plan_week_note` 里如实说明，避免"没计划就整个功能不可用"。
- **建议日量按剩余天数摊**：让技术员有个参考锚点（"本周还剩 362 片，建议今天 72 片"），
  而不是空手填数字。单位不一致时不计算，绝不硬凑。
"""
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import normalize_uuid
from app.models.daily_log import DailyLog
from app.models.production_plan import WeeklyPlanTask
from app.models.workpoint import Workpoint

# 来源权重：数字越小越优先（同一工点命中多个来源时取最小权重）
_SOURCE_RANK = {"yesterday": 0, "week_plan": 1, "recent": 2, "today": 3}
_SOURCE_LABEL = {
    "yesterday": "昨天在做",
    "week_plan": "本周计划",
    "recent": "近期常做",
    "today": "今日已填",
}


def _f(value: Any, digits: int = 3) -> Optional[float]:
    if value is None:
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def _same_unit(left: Optional[str], right: Optional[str]) -> bool:
    if not left or not right:
        return False
    return left.strip().lower() == right.strip().lower()


def _week_start_of(day: date) -> date:
    """目标日期所在周的周一。"""
    return day - timedelta(days=day.isoweekday() - 1)


class ReportCandidateService:
    """推导「今天最可能要填的分项」，供确认式填报。"""

    @staticmethod
    async def candidates(
        db: AsyncSession,
        project_id: str,
        user_id: str,
        target_date: date,
        recent_days: int = 30,
        limit: int = 8,
    ) -> Dict[str, Any]:
        yesterday = target_date - timedelta(days=recent_days)

        # ---- 1) 昨日填过的工点（项目级：同一工地的连续性是客观事实，不限填报人）----
        y_rows = (await db.execute(
            select(DailyLog.workpoint_id, func.count())
            .where(
                DailyLog.project_id == project_id,
                DailyLog.date == target_date - timedelta(days=1),
                DailyLog.workpoint_id.isnot(None),
            )
            .group_by(DailyLog.workpoint_id)
        )).all()
        yesterday_ids = {normalize_uuid(r[0]): int(r[1]) for r in y_rows if r[0]}

        # ---- 2) 本人近 N 天高频工点（换设备也一致，优于 localStorage 的"上次一个"）----
        r_rows = (await db.execute(
            select(
                DailyLog.workpoint_id,
                func.count(),
                func.max(DailyLog.date),
            )
            .where(
                DailyLog.project_id == project_id,
                DailyLog.created_by == user_id,
                DailyLog.date >= yesterday,
                DailyLog.date < target_date,
                DailyLog.workpoint_id.isnot(None),
            )
            .group_by(DailyLog.workpoint_id)
            .order_by(func.count().desc())
            .limit(20)
        )).all()
        recent_stats = {
            normalize_uuid(r[0]): {
                "count": int(r[1]),
                "last_date": r[2].isoformat() if r[2] else None,
            }
            for r in r_rows
            if r[0]
        }

        # ---- 3) 最近一个「不晚于目标日期」的计划周（缺周时如实回退，不让功能失效）----
        plan_week = (await db.execute(
            select(func.max(WeeklyPlanTask.week_start)).where(
                WeeklyPlanTask.project_id == project_id,
                WeeklyPlanTask.week_start <= target_date,
            )
        )).scalar()
        plan_tasks: Dict[str, Any] = {}
        plan_week_note = ""
        if plan_week:
            p_rows = (await db.execute(
                select(
                    WeeklyPlanTask.workpoint_id,
                    WeeklyPlanTask.target_quantity,
                    WeeklyPlanTask.quantity_unit,
                    WeeklyPlanTask.owner_name,
                    WeeklyPlanTask.target_output_value,
                ).where(
                    WeeklyPlanTask.project_id == project_id,
                    WeeklyPlanTask.week_start == plan_week,
                    WeeklyPlanTask.workpoint_id.isnot(None),
                )
            )).all()
            for r in p_rows:
                if r[0]:
                    plan_tasks[normalize_uuid(r[0])] = {
                        "target_quantity": _f(r[1]),
                        "quantity_unit": r[2],
                        "owner_name": r[3],
                        "target_output_value": _f(r[4], 2),
                    }
            this_week = _week_start_of(target_date)
            if plan_week != this_week:
                plan_week_note = (
                    f"{this_week.isoformat()} 起的那周未排计划，"
                    f"以下计划量取自最近计划周 {plan_week.isoformat()}"
                )

        # ---- 4) 今日已填的工点（用于标注"已完成"，避免重复填报）----
        # 同时记录今日该分项的日报 (id, status)：候选入口要能按状态直接跳到
        #「继续编辑 / 返修 / 只看不回填」，而不是把用户再丢回列表找一次。
        today_rows = (await db.execute(
            select(DailyLog.workpoint_id, DailyLog.id, DailyLog.status).where(
                DailyLog.project_id == project_id,
                DailyLog.date == target_date,
                DailyLog.workpoint_id.isnot(None),
            )
        )).all()
        today_log_map = {
            normalize_uuid(wid): (normalize_uuid(lid), st.value if hasattr(st, "value") else str(st))
            for wid, lid, st in today_rows
        }
        today_ids = set(today_log_map.keys())

        # ---- 5) 合并候选 ----
        # 注意要把「今日已填」也并入：否则只在今天填过、又没有计划/近期信号的分项
        # 会整条消失，"待填 N / 已填 M" 就不可信；而且技术员需要为同一分项补第二份
        # 日报（夜班、补报）时找不到入口。
        merged: Dict[str, Dict[str, Any]] = {}
        for wid in set(yesterday_ids) | set(recent_stats) | set(plan_tasks) | set(today_ids):
            sources = []
            if wid in yesterday_ids:
                sources.append("yesterday")
            if wid in plan_tasks:
                sources.append("week_plan")
            if wid in recent_stats:
                sources.append("recent")
            if wid in today_ids:
                sources.append("today")
            primary = min(sources, key=lambda s: _SOURCE_RANK[s])
            merged[wid] = {
                "workpoint_id": wid,
                "source": primary,
                "source_label": _SOURCE_LABEL[primary],
                "reported_yesterday": wid in yesterday_ids,
                "last_report_date": (recent_stats.get(wid) or {}).get("last_date"),
                "recent_report_count": (recent_stats.get(wid) or {}).get("count", 0),
                "filled_today": wid in today_ids,
                # 今日该分项已有日报：直接给 id + 状态，前端按状态决定跳转动作
                "existing_log_id": (today_log_map.get(wid) or (None, None))[0],
                "log_status": (today_log_map.get(wid) or (None, None))[1],
            }

        if not merged:
            return {
                "target_date": target_date.isoformat(),
                "plan_week": plan_week.isoformat() if plan_week else None,
                "plan_week_note": plan_week_note,
                "total": 0,
                "filled_today": 0,
                "candidates": [],
            }

        # ---- 6) 补齐工点信息（名称/编号/单位/单价/所属章节）----
        wp_rows = (await db.execute(
            select(Workpoint).where(Workpoint.id.in_(list(merged.keys())))
        )).scalars().all()
        parent_ids = {normalize_uuid(w.parent_id) for w in wp_rows if w.parent_id}
        parent_names: Dict[str, str] = {}
        if parent_ids:
            for p in (await db.execute(
                select(Workpoint.id, Workpoint.name).where(Workpoint.id.in_(list(parent_ids)))
            )).all():
                parent_names[normalize_uuid(p[0])] = p[1]

        # 本周该工点已报量（用于算"建议日量"）
        week_start = _week_start_of(target_date)
        done_rows = (await db.execute(
            select(DailyLog.workpoint_id, func.sum(DailyLog.quantity_done))
            .where(
                DailyLog.project_id == project_id,
                DailyLog.date >= week_start,
                DailyLog.date <= target_date,
                DailyLog.workpoint_id.isnot(None),
            )
            .group_by(DailyLog.workpoint_id)
        )).all()
        done_map = {normalize_uuid(r[0]): _f(r[1]) for r in done_rows if r[0]}

        remaining_days = max(1, 7 - (target_date.isoweekday() - 1))

        for w in wp_rows:
            wid = normalize_uuid(w.id)
            item = merged.get(wid)
            if item is None:
                continue
            plan = plan_tasks.get(wid) or {}
            item.update({
                "name": w.name,
                "code": w.code,
                "chapter": parent_names.get(normalize_uuid(w.parent_id)),
                "quantity_unit": w.quantity_unit or plan.get("quantity_unit"),
                "unit_price": _f(w.unit_price, 2),
                "planned_quantity": plan.get("target_quantity"),
                "planned_output_value": plan.get("target_output_value"),
                "plan_owner": plan.get("owner_name"),
                "week_done_quantity": done_map.get(wid),
            })
            # 建议日量：只在单位一致时给，避免"片"和"m³"混算
            remaining = None
            if (
                item["planned_quantity"] is not None
                and _same_unit(plan.get("quantity_unit"), w.quantity_unit)
            ):
                done = item["week_done_quantity"] or 0.0
                remaining = max(0.0, item["planned_quantity"] - done)
                item["week_remaining_quantity"] = _f(remaining)
                item["suggested_daily_quantity"] = (
                    _f(remaining / remaining_days) if remaining > 0 else 0.0
                )

        items: List[Dict[str, Any]] = [v for v in merged.values() if v.get("name")]
        items.sort(key=lambda x: (
            bool(x["filled_today"]),                       # 未填的排前面
            _SOURCE_RANK[x["source"]],
            -int(x["recent_report_count"] or 0),
            x["name"] or "",
        ))
        items = items[:limit]

        return {
            "target_date": target_date.isoformat(),
            "plan_week": plan_week.isoformat() if plan_week else None,
            "plan_week_note": plan_week_note,
            "total": len(items),
            "filled_today": sum(1 for x in items if x["filled_today"]),
            "candidates": items,
        }
