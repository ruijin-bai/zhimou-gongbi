"""ReportService — 周月报聚合生成 + 编辑提交

重构要点（白总要求"周报月报自动化汇集"）：
- 文本栏目仍保序去重拼接（保留可读性）
- 新增结构化汇总：总人天/总机械台数/累计工程量/累计产值，从日报结构化字段 SUM
- 周月报模型加 total_person_days/total_machinery_days/total_quantity/total_output_value 字段
"""
import logging
from typing import List, Optional

from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.report import WeeklyReport, MonthlyReport, ReportStatus
from app.models.daily_log import DailyLog, DailyLogStatus
from app.schemas.report import WeeklyReportUpdate, MonthlyReportUpdate
from app.utils.date_utils import get_week_range, get_month_range, parse_date, get_month_string

logger = logging.getLogger(__name__)


class ReportService:
    """周报月报服务"""

    # ===== 周报 =====

    @staticmethod
    async def list_weekly_reports(
        db: AsyncSession, workpoint_id: Optional[str] = None, project_id: Optional[str] = None
    ) -> List[dict]:
        """周报列表"""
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
        week_start: str, workpoint_id: str, db: AsyncSession
    ) -> dict:
        """生成周报草稿（聚合指定周日报）"""
        start_date = parse_date(week_start)
        end_date = get_week_range(start_date)[1]

        # 查询工点获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        project_id = workpoint.project_id if workpoint else None

        # 检查是否已存在
        existing = await db.execute(
            select(WeeklyReport).where(
                and_(
                    WeeklyReport.week_start == start_date,
                    WeeklyReport.workpoint_id == workpoint_id,
                )
            )
        )
        if existing.scalar_one_or_none():
            raise ValidationException("该周报已存在")

        # 查询该周所有已提交日报
        result = await db.execute(
            select(DailyLog).where(
                and_(
                    DailyLog.workpoint_id == workpoint_id,
                    DailyLog.date >= start_date,
                    DailyLog.date <= end_date,
                    DailyLog.status == DailyLogStatus.submitted,
                )
            ).order_by(DailyLog.date)
        )
        logs = result.scalars().all()

        # 聚合（保序去重，避免 set() 丢序；next_week_plan 汇总全周而非仅末日）
        progress_parts = [f"{log.date.isoformat()}: {log.completion or '无记录'}" for log in logs]
        personnel_parts = list(dict.fromkeys(log.personnel for log in logs if log.personnel))
        machinery_parts = list(dict.fromkeys(log.machinery for log in logs if log.machinery))
        materials_parts = list(dict.fromkeys(log.materials for log in logs if log.materials))
        issues_parts = [f"{log.date.isoformat()}: {log.issues}" for log in logs if log.issues and log.issues != "无"]
        next_plans = [log.next_day_plan for log in logs if log.next_day_plan and log.next_day_plan != "待补充"]

        # 结构化汇总（从日报结构化字段 SUM，驱动产值与自动化汇集）
        total_person_days = sum((log.personnel_count or 0) for log in logs)
        total_machinery_days = sum((log.machinery_count or 0) for log in logs)
        total_output_value = sum(float(log.daily_output_value or 0) for log in logs)
        # 工程量需同单位才可累加，取首份日报单位
        qty_unit = next((log.quantity_unit for log in logs if log.quantity_unit), None)
        total_quantity = sum(float(log.quantity_done or 0) for log in logs) if qty_unit else None
        # 完成度取末日日报的 completion_percent（若有）
        last_percent = next((log.completion_percent for log in reversed(logs) if log.completion_percent is not None), None)

        report = WeeklyReport(
            project_id=project_id,
            week_start=start_date,
            week_end=end_date,
            workpoint_id=workpoint_id,
            progress="\n".join(progress_parts) if progress_parts else "本周无施工记录",
            personnel_summary="；".join(personnel_parts) if personnel_parts else None,
            machinery_summary="；".join(machinery_parts) if machinery_parts else None,
            materials_summary="；".join(materials_parts) if materials_parts else None,
            issues_summary="\n".join(issues_parts) if issues_parts else "无",
            next_week_plan="；".join(dict.fromkeys(next_plans)) if next_plans else "待制定",
            # 结构化汇总字段
            total_person_days=total_person_days or None,
            total_machinery_days=total_machinery_days or None,
            total_quantity=round(total_quantity, 3) if total_quantity is not None else None,
            quantity_unit=qty_unit,
            total_output_value=round(total_output_value, 2) if total_output_value else None,
            completion_percent=last_percent,
            status=ReportStatus.draft,
            version=1,
        )
        db.add(report)
        await db.flush()

        logger.info("生成周报: %s~%s, 日报数=%d", start_date, end_date, len(logs))
        return _weekly_to_dict(report)

    @staticmethod
    async def get_weekly_report(report_id: str, db: AsyncSession) -> dict:
        """周报详情"""
        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")
        return _weekly_to_dict(report)

    @staticmethod
    async def update_weekly_report(report_id: str, data: WeeklyReportUpdate, db: AsyncSession) -> dict:
        """更新周报"""
        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")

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
        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")
        report.status = ReportStatus.submitted
        await db.flush()
        return _weekly_to_dict(report)

    # ===== 月报 =====

    @staticmethod
    async def list_monthly_reports(
        db: AsyncSession, workpoint_id: Optional[str] = None, project_id: Optional[str] = None
    ) -> List[dict]:
        """月报列表"""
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
        month: str, workpoint_id: str, db: AsyncSession
    ) -> dict:
        """生成月报草稿"""
        # 解析月份
        year, mon = month.split("-")
        start_date = parse_date(f"{year}-{mon}-01")
        _, end_date = get_month_range(start_date)

        # 查询工点获取 project_id
        from app.models.workpoint import Workpoint
        wp_result = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        workpoint = wp_result.scalar_one_or_none()
        project_id = workpoint.project_id if workpoint else None

        # 检查是否已存在
        existing = await db.execute(
            select(MonthlyReport).where(
                and_(
                    MonthlyReport.month == month,
                    MonthlyReport.workpoint_id == workpoint_id,
                )
            )
        )
        if existing.scalar_one_or_none():
            raise ValidationException("该月报已存在")

        # 查询该月所有已提交日报
        result = await db.execute(
            select(DailyLog).where(
                and_(
                    DailyLog.workpoint_id == workpoint_id,
                    DailyLog.date >= start_date,
                    DailyLog.date <= end_date,
                    DailyLog.status == DailyLogStatus.submitted,
                )
            ).order_by(DailyLog.date)
        )
        logs = result.scalars().all()

        # 聚合（保序去重）
        progress_parts = [f"第{log.date.day}天: {log.completion or '无记录'}" for log in logs]
        personnel_parts = list(dict.fromkeys(log.personnel for log in logs if log.personnel))
        machinery_parts = list(dict.fromkeys(log.machinery for log in logs if log.machinery))
        materials_parts = list(dict.fromkeys(log.materials for log in logs if log.materials))
        issues_parts = [f"第{log.date.day}天: {log.issues}" for log in logs if log.issues and log.issues != "无"]

        # 结构化汇总
        total_person_days = sum((log.personnel_count or 0) for log in logs)
        total_machinery_days = sum((log.machinery_count or 0) for log in logs)
        total_output_value = sum(float(log.daily_output_value or 0) for log in logs)
        qty_unit = next((log.quantity_unit for log in logs if log.quantity_unit), None)
        total_quantity = sum(float(log.quantity_done or 0) for log in logs) if qty_unit else None
        last_percent = next((log.completion_percent for log in reversed(logs) if log.completion_percent is not None), None)

        report = MonthlyReport(
            project_id=project_id,
            month=month,
            workpoint_id=workpoint_id,
            progress="\n".join(progress_parts) if progress_parts else "本月无施工记录",
            personnel_summary="；".join(personnel_parts) if personnel_parts else None,
            machinery_summary="；".join(machinery_parts) if machinery_parts else None,
            materials_summary="；".join(materials_parts) if materials_parts else None,
            issues_summary="\n".join(issues_parts) if issues_parts else "无",
            next_month_plan="待制定",
            total_person_days=total_person_days or None,
            total_machinery_days=total_machinery_days or None,
            total_quantity=round(total_quantity, 3) if total_quantity is not None else None,
            quantity_unit=qty_unit,
            total_output_value=round(total_output_value, 2) if total_output_value else None,
            completion_percent=last_percent,
            status=ReportStatus.draft,
            version=1,
        )
        db.add(report)
        await db.flush()

        logger.info("生成月报: %s, 日报数=%d", month, len(logs))
        return _monthly_to_dict(report)

    @staticmethod
    async def get_monthly_report(report_id: str, db: AsyncSession) -> dict:
        """月报详情"""
        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")
        return _monthly_to_dict(report)

    @staticmethod
    async def update_monthly_report(report_id: str, data: MonthlyReportUpdate, db: AsyncSession) -> dict:
        """更新月报"""
        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")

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
        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")
        report.status = ReportStatus.submitted
        await db.flush()
        return _monthly_to_dict(report)


def _weekly_to_dict(r: WeeklyReport) -> dict:
    return {
        "id": str(r.id),
        "project_id": str(r.project_id) if r.project_id else None,
        "week_start": r.week_start.isoformat() if r.week_start else None,
        "week_end": r.week_end.isoformat() if r.week_end else None,
        "workpoint_id": str(r.workpoint_id),
        "progress": r.progress,
        "personnel_summary": r.personnel_summary,
        "machinery_summary": r.machinery_summary,
        "materials_summary": r.materials_summary,
        "issues_summary": r.issues_summary,
        "next_week_plan": r.next_week_plan,
        "total_person_days": r.total_person_days,
        "total_machinery_days": r.total_machinery_days,
        "total_quantity": float(r.total_quantity) if r.total_quantity is not None else None,
        "quantity_unit": r.quantity_unit,
        "total_output_value": float(r.total_output_value) if r.total_output_value is not None else None,
        "completion_percent": r.completion_percent,
        "status": r.status.value if r.status else "draft",
        "version": r.version,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _monthly_to_dict(r: MonthlyReport) -> dict:
    return {
        "id": str(r.id),
        "project_id": str(r.project_id) if r.project_id else None,
        "month": r.month,
        "workpoint_id": str(r.workpoint_id),
        "progress": r.progress,
        "personnel_summary": r.personnel_summary,
        "machinery_summary": r.machinery_summary,
        "materials_summary": r.materials_summary,
        "issues_summary": r.issues_summary,
        "next_month_plan": r.next_month_plan,
        "total_person_days": r.total_person_days,
        "total_machinery_days": r.total_machinery_days,
        "total_quantity": float(r.total_quantity) if r.total_quantity is not None else None,
        "quantity_unit": r.quantity_unit,
        "total_output_value": float(r.total_output_value) if r.total_output_value is not None else None,
        "completion_percent": r.completion_percent,
        "status": r.status.value if r.status else "draft",
        "version": r.version,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }
