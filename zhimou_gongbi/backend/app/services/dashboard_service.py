"""DashboardService — 看板数据聚合查询"""
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy import select, func, and_, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workpoint import Workpoint, WorkpointStatus
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import UserRole
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.utils.date_utils import get_week_range, date_range_list

logger = logging.getLogger(__name__)

# 文本字段解析（从日报 personnel/machinery 文本中尽力抽取真实数量，避免"条数×常数"伪造）
_PERSON_RE = re.compile(r"(\d+)\s*人")
_MACHINE_RE = re.compile(r"(\d+)\s*[台套辆]")
_MULT_RE = re.compile(r"×\s*(\d+)")


def _parse_personnel(text: Optional[str]) -> int:
    """从 '施工组8人,技术组3人' 类文本解析总人数（无则 0）"""
    if not text:
        return 0
    return sum(int(m) for m in _PERSON_RE.findall(text))


def _parse_machinery(text: Optional[str]) -> int:
    """从 '挖掘机×2,压路机×1' 类文本解析机械台数（无则 0）"""
    if not text:
        return 0
    return sum(int(m) for m in _MACHINE_RE.findall(text)) + sum(int(m) for m in _MULT_RE.findall(text))


class DashboardService:
    """看板服务"""

    @staticmethod
    async def get_kpi(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """KPI 汇总"""
        today = date.today()

        # 在建分项数：只统计「近 30 天有施工记录（日报）」的活跃分项。
        # 不再把 BOQ 清单导入的全部节点都算作在建——一个项目同期在建的分项
        # 只有几个到十几个，把 600 个清单节点显示成「在建」是无效信息。
        recent_cutoff = today - timedelta(days=30)
        active_recent_query = (
            select(func.count(func.distinct(DailyLog.workpoint_id)))
            .select_from(Workpoint)
            .join(DailyLog, DailyLog.workpoint_id == Workpoint.id)
            .where(
                Workpoint.status == WorkpointStatus.active,
                DailyLog.date >= recent_cutoff,
                DailyLog.date <= today,
            )
        )
        if project_id:
            active_recent_query = active_recent_query.where(
                Workpoint.project_id == project_id,
                DailyLog.project_id == project_id,
            )
        active_workpoints = (await db.execute(active_recent_query)).scalar() or 0
        # 全部活跃节点数（BOQ 清单口径），供前端区分展示
        total_active_query = select(func.count()).select_from(Workpoint).where(
            Workpoint.status == WorkpointStatus.active
        )
        if project_id:
            total_active_query = total_active_query.where(Workpoint.project_id == project_id)
        total_workpoints = (await db.execute(total_active_query)).scalar() or 0

        # 今日日报
        log_query = select(DailyLog).where(DailyLog.date == today)
        if project_id:
            log_query = log_query.where(DailyLog.project_id == project_id)
        today_logs_result = await db.execute(log_query)
        today_logs = today_logs_result.scalars().all()
        submitted_count = sum(1 for l in today_logs if l.status == DailyLogStatus.submitted)
        today_submission_rate = (submitted_count / len(today_logs) * 100) if today_logs else 0.0

        # 待复核日报：**全量口径**，绝不能只数今天。
        # 项目经理关心的"待我处理多少条"是积压量。此前这里统计的是 `date == today`
        # 的待复核数，导致积压 35 条时首页与悬浮待办都显示 0 条 —— 复核人以为没活干，
        # 积压无人处理，直到周报汇总才发现日报根本没进数据资产。
        pending_review_query = select(func.count()).select_from(DailyLog).where(
            DailyLog.status == DailyLogStatus.pending_review
        )
        if project_id:
            pending_review_query = pending_review_query.where(DailyLog.project_id == project_id)
        pending_review = (await db.execute(pending_review_query)).scalar() or 0

        # 影像总数
        img_query = select(func.count()).select_from(SiteImage)
        if project_id:
            img_query = img_query.where(SiteImage.project_id == project_id)
        img_count_result = await db.execute(img_query)
        total_images = img_count_result.scalar()

        # 日报总数
        dl_count_query = select(func.count()).select_from(DailyLog)
        if project_id:
            dl_count_query = dl_count_query.where(DailyLog.project_id == project_id)
        log_count_result = await db.execute(dl_count_query)
        total_daily_logs = log_count_result.scalar()

        # 待处理问题数：优先 Issue 实体活跃数（open+rectifying），无记录回退日报文本
        from app.models.issue import Issue, IssueStatus
        issue_active_query = select(func.count()).select_from(Issue).where(Issue.status.in_([IssueStatus.open, IssueStatus.rectifying]))
        if project_id:
            issue_active_query = issue_active_query.where(Issue.project_id == project_id)
        issue_active = (await db.execute(issue_active_query)).scalar() or 0
        if issue_active:
            pending_issues = issue_active
        else:
            issues_query = select(DailyLog).where(
                and_(
                    DailyLog.issues.isnot(None),
                    DailyLog.issues != "无",
                    DailyLog.issues != "",
                )
            )
            if project_id:
                issues_query = issues_query.where(DailyLog.project_id == project_id)
            issues_result = await db.execute(
                select(func.count()).select_from(issues_query.subquery())
            )
            pending_issues = issues_result.scalar()

        # 人员投入：从今日已提交日报的 personnel 文本真实聚合（不再用 "日志条数×8" 伪造）
        personnel_sum = sum(_parse_personnel(getattr(l, "personnel", None)) for l in today_logs)

        return {
            "today_submission_rate": round(today_submission_rate, 1),
            # 今日日报条数：提交率为 0 时，前端据此区分「今天还没人报」与「报了但都没提交」，
            # 单看一个 0% 会被误读成"提交率极差"
            "today_log_count": len(today_logs),
            "active_workpoints": active_workpoints,
            "total_workpoints": total_workpoints,
            "today_personnel": personnel_sum or None,  # 无结构化人员数据时为 null，绝不伪造
            "pending_issues": pending_issues,
            "pending_review_count": pending_review,
            "total_images": total_images,
            "total_daily_logs": total_daily_logs,
            # 人员数为文本解析估算值，前端据 is_estimated 提示
            "is_estimated": True,
        }

    @staticmethod
    async def get_multi_project_summary(db: AsyncSession, user, *, as_of=None, fact_cutoff=None) -> List[dict]:
        """跨项目对比：返回每个项目一组 KPI（admin 全量 / 非 admin 仅其授权项目）。

        用于管理看板的「多项目对比」视图，聚合日报提交率 / 累计产值 / 分项 / 影像。
        """
        from app.core.permissions import _get_authorized_project_ids

        if user.role == UserRole.admin:
            # 与项目列表口径一致：只对比「启用中的项目」，停用项目不再出现在公司项目组合里
            proj_result = await db.execute(
                select(Project).where(Project.is_active == True).order_by(Project.created_at)  # noqa: E712
            )
            projects = list(proj_result.scalars().all())
        else:
            ids = await _get_authorized_project_ids(user, db)
            if not ids:
                return []
            proj_result = await db.execute(
                select(Project).where(Project.id.in_(ids)).order_by(Project.created_at)
            )
            projects = list(proj_result.scalars().all())

        rows: List[dict] = []
        for p in projects:
            agg = await db.execute(
                select(
                    func.count(DailyLog.id),
                    func.sum(case((DailyLog.status == DailyLogStatus.submitted, 1), else_=0)),
                ).where(DailyLog.project_id == p.id)
            )
            total, submitted = agg.one()
            ledger = await LedgerStatisticsService.snapshot(db, project_id=str(p.id),
                as_of=as_of or date.today(), fact_cutoff=fact_cutoff)
            # 「在建分项」按近 30 天有施工记录的活跃节点统计，与单项目 KPI 口径一致
            recent_cutoff = date.today() - timedelta(days=30)
            wp_count = await db.execute(
                select(func.count(func.distinct(DailyLog.workpoint_id))).select_from(Workpoint).join(
                    DailyLog, DailyLog.workpoint_id == Workpoint.id
                ).where(
                    Workpoint.project_id == p.id,
                    Workpoint.status == WorkpointStatus.active,
                    DailyLog.project_id == p.id,
                    DailyLog.date >= recent_cutoff,
                )
            )
            img_count = await db.execute(
                select(func.count()).select_from(SiteImage).where(SiteImage.project_id == p.id)
            )
            total = total or 0
            submitted = submitted or 0
            rows.append({
                "project_id": str(p.id),
                "name": p.name,
                "code": p.code,
                "total_daily_logs": total,
                "submitted_daily_logs": submitted,
                "submission_rate": round(submitted / total * 100, 1) if total else 0.0,
                "total_output_value": float(ledger["total_amount"]) if ledger["total_amount"] is not None else None,
                "amounts": ledger["amounts"], "currency": ledger["currency"],
                "source_kinds": ledger["source_kinds"], "basis": "actual_entries",
                "approved_logs_without_ledger": ledger["approved_logs_without_ledger"],
                "as_of": ledger["as_of"], "fact_cutoff": ledger["fact_cutoff"],
                "active_workpoints": wp_count.scalar() or 0,
                "total_images": img_count.scalar() or 0,
            })
        return rows

    @staticmethod
    async def get_submission_heatmap(db: AsyncSession, days: int = 7, project_id: Optional[str] = None) -> dict:
        """提交状态热力图（单次 IN 查询替代逐分项×逐日 N×M 循环）"""
        today = date.today()
        start = today - timedelta(days=days - 1)

        # 获取分项列表
        wp_query = select(Workpoint).order_by(Workpoint.name)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        workpoints = wp_result.scalars().all()

        dates = date_range_list(start, today)
        if not workpoints or not dates:
            return {
                "items": [],
                "workpoints": [wp.name for wp in workpoints],
                "dates": [d.isoformat() for d in dates],
            }

        wp_ids = [wp.id for wp in workpoints]
        # 一次批量查询区间内全部日报，内存分组（避免 N×M 次查询）
        logs_result = await db.execute(
            select(DailyLog.workpoint_id, DailyLog.date, DailyLog.status).where(
                and_(
                    DailyLog.workpoint_id.in_(wp_ids),
                    DailyLog.date >= start,
                    DailyLog.date <= today,
                )
            )
        )
        log_map = {}
        for wp_id, d, st in logs_result.all():
            log_map[(wp_id, d)] = st

        items = []
        for wp in workpoints:
            for d in dates:
                st = log_map.get((wp.id, d))
                if st == DailyLogStatus.submitted:
                    status = "submitted"
                elif st is not None:
                    status = "pending"
                else:
                    status = "missing"
                items.append({
                    "workpoint_name": wp.name,
                    "date": d.isoformat(),
                    "status": status,
                })

        return {
            "items": items,
            "workpoints": [wp.name for wp in workpoints],
            "dates": [d.isoformat() for d in dates],
        }

    @staticmethod
    async def get_progress_trend(db: AsyncSession, days: int = 14, project_id: Optional[str] = None,
                                 *, as_of=None, fact_cutoff=None) -> dict:
        """累计产值趋势（从日报 daily_output_value 真实汇集，替代空的进度线）

        按分项累计当日产值，日期升序累计求和；另附"项目合计"系列。
        不伪造完成度百分比——用真实的产值数据讲进度故事。
        """
        today = as_of or date.today()
        start = today - timedelta(days=days - 1)
        dates = date_range_list(start, today)
        date_set = set(dates)

        rows = await LedgerStatisticsService.read_entries(db, project_id=project_id, as_of=today, fact_cutoff=fact_cutoff)
        wp_query = select(Workpoint.id, Workpoint.name)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        wp_names = {str(r.id): r.name for r in wp_result.all()}

        # 每个分项每日产值（累加，跨节点重名以 id 分组）
        daily_sum = {}
        for row in rows:
            if row["unit_price"] is None or not row["currency"]:
                continue
            key = (row["workpoint_id"], row["currency"], row["source_kind"])
            by_date = daily_sum.setdefault(key, {})
            d = row["occurrence_date"]
            amount = row.get("amount_snapshot")
            by_date[d] = by_date.get(d, 0) + (amount if amount is not None else row["quantity"] * row["unit_price"])

        totals_by_date = {}
        items: List[dict] = []
        for (wp_id, currency, source), by_date in daily_sum.items():
            cum = sum(v for d, v in by_date.items() if d < start)
            for d in dates:
                cum += by_date.get(d, 0)
                items.append({
                    "date": d.isoformat(),
                    "workpoint_name": f"{wp_names.get(wp_id, '施工部位')} · {currency} · {source}",
                    "progress": float(round(cum, 2)), "currency": currency, "source_kind": source,
                    "workpoint_id": wp_id,
                })
                totals = totals_by_date.setdefault((currency, source), {})
                totals[d] = totals.get(d, 0) + cum
        # 项目合计（跨分项累加）
        for (currency, source), totals in totals_by_date.items():
            for d in dates:
                items.append({"date": d.isoformat(), "workpoint_name": f"项目合计 · {currency} · {source}",
                    "progress": float(round(totals[d], 2)), "currency": currency, "source_kind": source})
        return {"items": items, "metric": "cumulative_output_value", "basis": "actual_entries",
                "as_of": today.isoformat(), "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None,
                "is_estimated": False, "notes": ["按发生日期累计，采用所选已知事实截点；不同币种及来源分组，冲正计入净值。"]}

    @staticmethod
    async def get_input_summary(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """人员机械投入汇总（单次 IN 查询 + 文本真实聚合，替代逐分项循环与"条数×常数"）"""
        wp_query = select(Workpoint).where(Workpoint.status == WorkpointStatus.active)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        workpoints = wp_result.scalars().all()

        items = []
        if workpoints:
            wp_ids = [wp.id for wp in workpoints]
            logs_result = await db.execute(
                select(DailyLog.workpoint_id, DailyLog.personnel, DailyLog.machinery).where(
                    and_(DailyLog.workpoint_id.in_(wp_ids), DailyLog.date == date.today())
                )
            )
            grouped = {wp.id: {"p": 0, "m": 0} for wp in workpoints}
            for wp_id, personnel, machinery in logs_result.all():
                if wp_id in grouped:
                    grouped[wp_id]["p"] += _parse_personnel(personnel)
                    grouped[wp_id]["m"] += _parse_machinery(machinery)

            for wp in workpoints:
                agg = grouped[wp.id]
                items.append({
                    "workpoint_name": wp.name,
                    "personnel": agg["p"] or None,  # 无结构化数据则 null，不伪造
                    "machinery": agg["m"] or None,
                    "is_estimated": True,
                })

        return {"items": items}

    @staticmethod
    async def get_issues_distribution(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """现场问题分布（优先用 Issue 实体的类别；无数据时回退日报文本分类）"""
        from app.models.issue import Issue, IssueStatus

        issue_query = select(Issue.category, Issue.status).where(Issue.status != IssueStatus.closed)
        if project_id:
            issue_query = issue_query.where(Issue.project_id == project_id)
        issue_rows = (await db.execute(issue_query)).all()
        if issue_rows:
            categories = {"质量": 0, "安全": 0, "进度": 0, "资源": 0, "其他": 0}
            for cat, _st in issue_rows:
                c = cat or "其他"
                categories[c] = categories.get(c, 0) + 1
            items = [{"category": k, "count": v} for k, v in categories.items() if v > 0] or [{"category": "其他", "count": 0}]
            return {"items": items, "source": "issue_entity"}

        # 回退：统计最近30天日报文本中的问题（仅当系统无 Issue 记录时）
        today = date.today()
        start = today - timedelta(days=30)
        issues_query = select(DailyLog).where(
            and_(
                DailyLog.date >= start,
                DailyLog.issues.isnot(None),
                DailyLog.issues != "无",
                DailyLog.issues != "",
            )
        )
        if project_id:
            issues_query = issues_query.where(DailyLog.project_id == project_id)
        result = await db.execute(issues_query)
        logs = result.scalars().all()

        categories = {"质量问题": 0, "安全问题": 0, "天气影响": 0, "材料问题": 0, "设备问题": 0, "其他": 0}
        for log in logs:
            issue = log.issues or ""
            if "质量" in issue:
                categories["质量问题"] += 1
            elif "安全" in issue:
                categories["安全问题"] += 1
            elif "天气" in issue or "雨" in issue:
                categories["天气影响"] += 1
            elif "材料" in issue:
                categories["材料问题"] += 1
            elif "设备" in issue or "机械" in issue:
                categories["设备问题"] += 1
            else:
                categories["其他"] += 1

        items = [{"category": k, "count": v} for k, v in categories.items()]
        return {"items": items}

    @staticmethod
    async def get_workpoint_summary(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """分项日报汇总（单次分组计数替代逐节点 4 次查询的 N+1）"""
        today = date.today()
        wp_query = select(Workpoint).order_by(Workpoint.name)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        workpoints = wp_result.scalars().all()

        if not workpoints:
            return {"items": []}

        wp_ids = [wp.id for wp in workpoints]

        # 分组计数：total / submitted / pending_review
        counts_result = await db.execute(
            select(
                DailyLog.workpoint_id,
                func.count().label("total"),
                func.sum(case((DailyLog.status == DailyLogStatus.submitted, 1), else_=0)).label("submitted"),
                func.sum(case((DailyLog.status == DailyLogStatus.pending_review, 1), else_=0)).label("pending"),
            ).where(DailyLog.workpoint_id.in_(wp_ids)).group_by(DailyLog.workpoint_id)
        )
        counts = {row[0]: {"total": row[1], "submitted": row[2], "pending": row[3]} for row in counts_result.all()}

        # 今日各分项日报状态（一次查询）
        today_result = await db.execute(
            select(DailyLog.workpoint_id, DailyLog.status).where(
                and_(DailyLog.workpoint_id.in_(wp_ids), DailyLog.date == today)
            )
        )
        today_map = {row[0]: row[1] for row in today_result.all()}

        items = []
        for wp in workpoints:
            c = counts.get(wp.id, {"total": 0, "submitted": 0, "pending": 0})
            today_status = today_map[wp.id].value if wp.id in today_map else "missing"
            items.append({
                "workpoint_id": str(wp.id),
                "workpoint_name": wp.name,
                "today_log_status": today_status,
                "total_logs": c["total"],
                "submitted_count": c["submitted"],
                "pending_count": c["pending"],
            })

        return {"items": items}

    @staticmethod
    async def get_pilot_metrics(db: AsyncSession, project_id: Optional[str] = None, days: int = 30) -> dict:
        """日报使用参考；提交墙钟间隔和文本差异不能证明劳动节省或可用性。"""
        from app.core.source_kind import ALLOWED_SOURCE_KINDS, SOURCE_KIND_LABELS, normalize_source_kind

        today = date.today()
        start = today - timedelta(days=days - 1)

        query = select(DailyLog).where(
            and_(
                DailyLog.date >= start,
                DailyLog.date <= today,
                # 已走提交链但时间缺失的旧件也计入覆盖缺口，不静默丢弃。
                (DailyLog.submitted_at.isnot(None)) | (DailyLog.status != DailyLogStatus.draft),
            )
        )
        if project_id:
            query = query.where(DailyLog.project_id == project_id)
        result = await db.execute(query)
        logs = result.scalars().all()

        fields = ("construction_part", "process", "personnel", "machinery", "materials", "completion", "issues")
        grouped = {source: [] for source in ALLOWED_SOURCE_KINDS}
        for log in logs:
            grouped[normalize_source_kind(log.source_kind)].append(log)
        groups = []
        for source, source_logs in grouped.items():
            intervals, missing_times, invalid_times = [], 0, 0
            ai_count = compared_drafts = compared_fields = modified_fields = 0
            for log in source_logs:
                if log.created_at is None or log.submitted_at is None:
                    missing_times += 1
                else:
                    created = log.created_at
                    submitted = log.submitted_at
                    created = created.replace(tzinfo=timezone.utc) if created.tzinfo is None else created.astimezone(timezone.utc)
                    submitted = submitted.replace(tzinfo=timezone.utc) if submitted.tzinfo is None else submitted.astimezone(timezone.utc)
                    delta = (submitted - created).total_seconds() / 60.0
                    if delta < 0:
                        invalid_times += 1
                    else:
                        intervals.append(delta)  # 实际0与跨天间隔都保留；不是主动作业时间。
                if not log.ai_generated:
                    continue
                ai_count += 1
                snapshot = log.ai_draft_snapshot
                if isinstance(snapshot, str):
                    try:
                        snapshot = json.loads(snapshot)
                    except (ValueError, TypeError):
                        snapshot = None
                if not isinstance(snapshot, dict):
                    continue
                comparable = 0
                for field in fields:
                    before = snapshot.get(field)
                    # 没有AI文本输入的空字段不当作“无需修改”，也不算质量判断。
                    if not isinstance(before, str) or not before.strip():
                        continue
                    after = getattr(log, field, None)
                    if after is not None and not isinstance(after, str):
                        continue
                    comparable += 1
                    compared_fields += 1
                    modified_fields += before.strip() != (after or "").strip()
                compared_drafts += bool(comparable)
            groups.append({
                "source_kind": source,
                "source_label": SOURCE_KIND_LABELS[source],
                "sample_size": len(source_logs),
                "wall_clock_avg_minutes": round(sum(intervals) / len(intervals), 1) if intervals else None,
                "wall_clock_sample_count": len(intervals),
                "missing_timestamp_count": missing_times,
                "invalid_timestamp_count": invalid_times,
                "ai_draft_count": ai_count,
                "ai_comparable_draft_count": compared_drafts,
                "ai_without_comparable_snapshot_count": ai_count - compared_drafts,
                "text_compared_field_count": compared_fields,
                "text_modified_field_count": modified_fields,
                "text_edit_ratio": round(modified_fields / compared_fields * 100, 1) if compared_fields else None,
            })
        populated = [group for group in groups if group["sample_size"]]
        single_source = populated[0] if len(populated) == 1 else None

        return {
            "days": days,
            "date_from": start.isoformat(),
            "date_to": today.isoformat(),
            "project_id": project_id,
            "sample_size": len(logs),
            "reference_only": True,
            "basis": "daily_log_lifecycle_reference",
            "wall_clock_basis": "created_at_to_latest_submitted_at",
            "source_groups": groups,
            # 旧字段保持兼容；混合来源不给一个标量，名称的旧含义不再成立。
            "avg_edit_minutes": single_source["wall_clock_avg_minutes"] if single_source else None,
            "ai_draft_count": sum(group["ai_draft_count"] for group in groups),
            "ai_modified_field_ratio": single_source["text_edit_ratio"] if single_source else None,
            "ai_usable_rate": None,
            "active_edit_minutes": None,
            "paired_savings_percent": None,
            "can_claim_real_effectiveness": False,
            "note": "按日报日期筛选已走提交链的记录；创建到最近提交是墙钟间隔，包含等待和返工，不是主动工时。文本改动率不是准确率或可用率；缺少配对计时与独立复核，不能据此声明成效。AI失败但未形成日报的调用不在此队列内。",
        }
