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

        # 在建分部分项数
        wp_query = select(Workpoint).where(Workpoint.status == WorkpointStatus.active)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_count_result = await db.execute(
            select(func.count()).select_from(wp_query.subquery())
        )
        active_workpoints = wp_count_result.scalar()

        # 今日日报
        log_query = select(DailyLog).where(DailyLog.date == today)
        if project_id:
            log_query = log_query.where(DailyLog.project_id == project_id)
        today_logs_result = await db.execute(log_query)
        today_logs = today_logs_result.scalars().all()
        submitted_count = sum(1 for l in today_logs if l.status == DailyLogStatus.submitted)
        pending_review = sum(1 for l in today_logs if l.status == DailyLogStatus.pending_review)
        today_submission_rate = (submitted_count / len(today_logs) * 100) if today_logs else 0.0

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
            "active_workpoints": active_workpoints,
            "today_personnel": personnel_sum or None,  # 无结构化人员数据时为 null，绝不伪造
            "pending_issues": pending_issues,
            "pending_review_count": pending_review,
            "total_images": total_images,
            "total_daily_logs": total_daily_logs,
            # 人员数为文本解析估算值，前端据 is_estimated 提示
            "is_estimated": True,
        }

    @staticmethod
    async def get_multi_project_summary(db: AsyncSession, user) -> List[dict]:
        """跨项目对比：返回每个项目一组 KPI（admin 全量 / 非 admin 仅其授权项目）。

        用于管理看板的「多项目对比」视图，聚合日报提交率 / 累计产值 / 分部分项 / 影像。
        """
        from app.core.permissions import _get_authorized_project_ids

        if user.role == UserRole.admin:
            proj_result = await db.execute(select(Project).order_by(Project.created_at))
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
                    func.sum(func.coalesce(DailyLog.daily_output_value, 0)),
                ).where(DailyLog.project_id == p.id)
            )
            total, submitted, output = agg.one()
            wp_count = await db.execute(
                select(func.count()).select_from(Workpoint).where(
                    Workpoint.project_id == p.id,
                    Workpoint.status == WorkpointStatus.active,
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
                "total_output_value": round(float(output or 0), 2),
                "active_workpoints": wp_count.scalar() or 0,
                "total_images": img_count.scalar() or 0,
            })
        return rows

    @staticmethod
    async def get_submission_heatmap(db: AsyncSession, days: int = 7, project_id: Optional[str] = None) -> dict:
        """提交状态热力图（单次 IN 查询替代逐分部分项×逐日 N×M 循环）"""
        today = date.today()
        start = today - timedelta(days=days - 1)

        # 获取分部分项列表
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
    async def get_progress_trend(db: AsyncSession, days: int = 14, project_id: Optional[str] = None) -> dict:
        """累计产值趋势（从日报 daily_output_value 真实汇集，替代空的进度线）

        按分部分项累计当日产值，日期升序累计求和；另附"项目合计"系列。
        不伪造完成度百分比——用真实的产值数据讲进度故事。
        """
        today = date.today()
        start = today - timedelta(days=days - 1)
        dates = date_range_list(start, today)
        date_set = set(dates)

        query = select(
            DailyLog.workpoint_id, DailyLog.date, DailyLog.daily_output_value
        ).where(
            and_(
                DailyLog.date >= start,
                DailyLog.date <= today,
                DailyLog.status == DailyLogStatus.submitted,
            )
        )
        if project_id:
            query = query.where(DailyLog.project_id == project_id)
        rows = (await db.execute(query)).all()

        wp_result = await db.execute(select(Workpoint.id, Workpoint.name))
        wp_names = {str(r.id): r.name for r in wp_result.all()}

        # 每个分部分项每日产值（累加，跨节点重名以 id 分组）
        daily_sum: dict[str, dict] = {}
        for wp_id, d, val in rows:
            if d not in date_set:
                continue
            daily_sum.setdefault(str(wp_id), {})[d] = (daily_sum.get(str(wp_id), {}).get(d, 0.0) + float(val or 0))

        totals_by_date = {d: 0.0 for d in dates}
        items: List[dict] = []
        for wp_id, by_date in daily_sum.items():
            cum = 0.0
            for d in dates:
                cum += by_date.get(d, 0.0)
                items.append({
                    "date": d.isoformat(),
                    "workpoint_name": wp_names.get(wp_id, "分部分项"),
                    "progress": round(cum, 2),
                })
                totals_by_date[d] += cum
        # 项目合计（跨分部分项累加）
        for d in dates:
            items.append({
                "date": d.isoformat(),
                "workpoint_name": "项目合计",
                "progress": round(totals_by_date[d], 2),
            })

        return {"items": items, "metric": "cumulative_output_value", "is_estimated": False}

    @staticmethod
    async def get_input_summary(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """人员机械投入汇总（单次 IN 查询 + 文本真实聚合，替代逐分部分项循环与"条数×常数"）"""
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
        """分部分项日报汇总（单次分组计数替代逐节点 4 次查询的 N+1）"""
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

        # 今日各分部分项日报状态（一次查询）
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
        """试点量化指标：编制耗时 + AI 草稿修改比（兑现初选表预期效果指标）

        指标口径：
        - avg_edit_minutes：已提交日报的平均编制耗时（submitted_at - created_at）
        - ai_draft_count：AI 生成的日报数
        - ai_modified_field_ratio：AI 草稿各字段被修改的比例（对比 snapshot 与提交内容）
        - ai_usable_rate：AI 草稿"核心字段未被大改"的可用率（7 字段改动率 < 50% 视为可用）
        """
        today = date.today()
        start = today - timedelta(days=days)

        query = select(DailyLog).where(
            and_(
                DailyLog.date >= start,
                DailyLog.submitted_at.isnot(None),
            )
        )
        if project_id:
            query = query.where(DailyLog.project_id == project_id)
        result = await db.execute(query)
        logs = result.scalars().all()

        if not logs:
            return {
                "days": days,
                "sample_size": 0,
                "avg_edit_minutes": None,
                "ai_draft_count": 0,
                "ai_modified_field_ratio": None,
                "ai_usable_rate": None,
                "note": "区间内无已提交日报",
            }

        # 编制耗时（分钟）
        edit_minutes = []
        for log in logs:
            if log.created_at and log.submitted_at:
                delta = (log.submitted_at - log.created_at).total_seconds() / 60.0
                if 0 < delta < 24 * 60:  # 排除异常值（跨天等）
                    edit_minutes.append(delta)
        avg_edit = round(sum(edit_minutes) / len(edit_minutes), 1) if edit_minutes else None

        # AI 草稿修改比
        ai_logs = [l for l in logs if l.ai_generated and l.ai_draft_snapshot]
        ai_total_fields = 0
        ai_modified_fields = 0
        ai_usable = 0
        for log in ai_logs:
            snap = log.ai_draft_snapshot
            if isinstance(snap, str):
                try:
                    snap = json.loads(snap)
                except Exception:
                    continue
            if not isinstance(snap, dict):
                continue
            fields = ["construction_part", "process", "personnel", "machinery", "materials", "completion", "issues"]
            modified_in_log = 0
            for f in fields:
                ai_total_fields += 1
                snap_val = (snap.get(f) or "").strip()
                final_val = (getattr(log, f, None) or "").strip()
                if snap_val != final_val:
                    ai_modified_fields += 1
                    modified_in_log += 1
            # 该日报核心字段改动率 < 50% 视为可用
            if modified_in_log < len(fields) * 0.5:
                ai_usable += 1

        ai_modified_ratio = round(ai_modified_fields / ai_total_fields * 100, 1) if ai_total_fields else None
        ai_usable_rate = round(ai_usable / len(ai_logs) * 100, 1) if ai_logs else None

        return {
            "days": days,
            "sample_size": len(logs),
            "avg_edit_minutes": avg_edit,
            "ai_draft_count": len(ai_logs),
            "ai_modified_field_ratio": ai_modified_ratio,
            "ai_usable_rate": ai_usable_rate,
        }
