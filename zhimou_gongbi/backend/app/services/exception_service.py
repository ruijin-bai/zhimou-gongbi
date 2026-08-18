"""面向当日处置的工程异常聚合，而非历史数据罗列。"""
from datetime import date
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.image import SiteImage
from app.models.issue import Issue, IssueStatus
from app.models.recognition import RecognitionResult
from app.models.workpoint import Workpoint


class ExceptionService:
    @staticmethod
    async def overview(db: AsyncSession, project_id: Optional[str]) -> dict:
        """汇总重大风险、逾期/待复查问题、低置信识别和无影像日报。"""
        issues_query = select(Issue).options(selectinload(Issue.workpoint)).where(
            Issue.status.notin_([IssueStatus.closed, IssueStatus.voided])
        )
        if project_id:
            issues_query = issues_query.where(Issue.project_id == project_id)
        issues = (await db.execute(issues_query)).scalars().all()

        items: list[dict] = []
        today = date.today()
        for issue in issues:
            overdue = bool(issue.deadline and issue.deadline < today)
            review = issue.status == IssueStatus.resolved
            critical = issue.risk_level == "critical"
            if not (overdue or review or critical):
                continue
            items.append({
                "kind": "issue", "severity": "critical" if critical or overdue else "warning",
                "title": issue.title, "detail": "重大风险" if critical else "整改已逾期" if overdue else "整改完成，等待复查",
                "workpoint_name": issue.workpoint.name if issue.workpoint else "未指定分部分项",
                "occurred_at": issue.updated_at.isoformat() if issue.updated_at else None,
                "route": "/issues", "entity_id": str(issue.id),
            })

        recognition_query = select(RecognitionResult, SiteImage, Workpoint).join(
            SiteImage, RecognitionResult.image_id == SiteImage.id
        ).outerjoin(Workpoint, SiteImage.workpoint_id == Workpoint.id).where(
            (RecognitionResult.needs_review.is_(True)) | (RecognitionResult.confidence < 0.7)
        )
        if project_id:
            recognition_query = recognition_query.where(SiteImage.project_id == project_id)
        for rec, image, workpoint in (await db.execute(recognition_query)).all():
            items.append({
                "kind": "recognition", "severity": "warning",
                "title": image.original_filename or "待复核影像",
                "detail": f"AI 识别置信度 {round((rec.confidence or 0) * 100)}%，请人工校核",
                "workpoint_name": workpoint.name if workpoint else "未指定分部分项",
                "occurred_at": rec.updated_at.isoformat() if rec.updated_at else None,
                "route": "/images", "entity_id": str(image.id),
            })

        logs_query = select(DailyLog).options(selectinload(DailyLog.images), selectinload(DailyLog.workpoint)).where(
            DailyLog.status.in_([DailyLogStatus.submitted, DailyLogStatus.pending_review])
        )
        if project_id:
            logs_query = logs_query.where(DailyLog.project_id == project_id)
        for log in (await db.execute(logs_query)).scalars().all():
            if log.images:
                continue
            items.append({
                "kind": "daily_log", "severity": "info",
                "title": f"{log.date} 日报缺少影像",
                "detail": "待复核或已审核日报未绑定现场影像，证据链不完整",
                "workpoint_name": log.workpoint.name if log.workpoint else "未指定分部分项", "occurred_at": log.updated_at.isoformat() if log.updated_at else None,
                "route": f"/daily-logs/{log.id}", "entity_id": str(log.id),
            })

        priority = {"critical": 0, "warning": 1, "info": 2}
        items.sort(key=lambda i: (priority[i["severity"]], i["occurred_at"] or ""))
        return {
            "summary": {
                "critical": sum(i["severity"] == "critical" for i in items),
                "warning": sum(i["severity"] == "warning" for i in items),
                "info": sum(i["severity"] == "info" for i in items),
                "total": len(items),
            },
            "items": items,
        }
