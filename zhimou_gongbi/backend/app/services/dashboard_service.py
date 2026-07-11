"""DashboardService — 看板数据聚合查询"""
import logging
from datetime import date, datetime, timedelta
from typing import List, Optional

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workpoint import Workpoint, WorkpointStatus
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.image import SiteImage
from app.utils.date_utils import get_week_range, date_range_list

logger = logging.getLogger(__name__)


class DashboardService:
    """看板服务"""

    @staticmethod
    async def get_kpi(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """KPI 汇总"""
        today = date.today()

        # 在施工点数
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

        # 待处理问题数（日报中有非"无"的issues）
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

        return {
            "today_submission_rate": round(today_submission_rate, 1),
            "active_workpoints": active_workpoints,
            "today_personnel": len(today_logs) * 8,  # 估算
            "pending_issues": pending_issues,
            "pending_review_count": pending_review,
            "total_images": total_images,
            "total_daily_logs": total_daily_logs,
        }

    @staticmethod
    async def get_submission_heatmap(db: AsyncSession, days: int = 7, project_id: Optional[str] = None) -> dict:
        """提交状态热力图"""
        today = date.today()
        start = today - timedelta(days=days - 1)

        # 获取工点列表
        wp_query = select(Workpoint).order_by(Workpoint.name)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        workpoints = wp_result.scalars().all()

        dates = date_range_list(start, today)

        items = []
        for wp in workpoints:
            for d in dates:
                log_result = await db.execute(
                    select(DailyLog).where(
                        and_(DailyLog.workpoint_id == wp.id, DailyLog.date == d)
                    )
                )
                log = log_result.scalar_one_or_none()
                if log and log.status == DailyLogStatus.submitted:
                    status = "submitted"
                elif log:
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
        """施工进度趋势"""
        today = date.today()
        start = today - timedelta(days=days - 1)
        dates = date_range_list(start, today)

        items = []
        for d in dates:
            log_query = select(DailyLog).where(DailyLog.date == d)
            if project_id:
                log_query = log_query.where(DailyLog.project_id == project_id)
            logs_result = await db.execute(log_query)
            logs = logs_result.scalars().all()
            for log in logs:
                wp_result = await db.execute(select(Workpoint).where(Workpoint.id == log.workpoint_id))
                wp = wp_result.scalar_one_or_none()
                items.append({
                    "date": d.isoformat(),
                    "progress": min(100, len(logs) * 10),  # 简化进度估算
                    "workpoint_name": wp.name if wp else "未知",
                })

        return {"items": items}

    @staticmethod
    async def get_input_summary(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """人员机械投入汇总"""
        wp_query = select(Workpoint).where(Workpoint.status == WorkpointStatus.active)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        workpoints = wp_result.scalars().all()

        items = []
        for wp in workpoints:
            logs_result = await db.execute(
                select(DailyLog).where(
                    and_(DailyLog.workpoint_id == wp.id, DailyLog.date == date.today())
                )
            )
            logs = logs_result.scalars().all()
            personnel = len(logs) * 8  # 估算
            machinery = len(logs) * 2   # 估算
            items.append({
                "workpoint_name": wp.name,
                "personnel": personnel,
                "machinery": machinery,
            })

        return {"items": items}

    @staticmethod
    async def get_issues_distribution(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """现场问题分布"""
        # 统计最近30天日报中的问题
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

        # 简单分类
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
        """工点日报汇总"""
        today = date.today()
        wp_query = select(Workpoint).order_by(Workpoint.name)
        if project_id:
            wp_query = wp_query.where(Workpoint.project_id == project_id)
        wp_result = await db.execute(wp_query)
        workpoints = wp_result.scalars().all()

        items = []
        for wp in workpoints:
            total_result = await db.execute(
                select(func.count()).select_from(DailyLog).where(DailyLog.workpoint_id == wp.id)
            )
            total = total_result.scalar()

            submitted_result = await db.execute(
                select(func.count()).select_from(DailyLog).where(
                    and_(DailyLog.workpoint_id == wp.id, DailyLog.status == DailyLogStatus.submitted)
                )
            )
            submitted = submitted_result.scalar()

            pending_result = await db.execute(
                select(func.count()).select_from(DailyLog).where(
                    and_(DailyLog.workpoint_id == wp.id, DailyLog.status == DailyLogStatus.pending_review)
                )
            )
            pending = pending_result.scalar()

            today_result = await db.execute(
                select(DailyLog).where(
                    and_(DailyLog.workpoint_id == wp.id, DailyLog.date == today)
                )
            )
            today_log = today_result.scalar_one_or_none()
            today_status = today_log.status.value if today_log else "missing"

            items.append({
                "workpoint_id": str(wp.id),
                "workpoint_name": wp.name,
                "today_log_status": today_status,
                "total_logs": total,
                "submitted_count": submitted,
                "pending_count": pending,
            })

        return {"items": items}
