"""IssueService — 现场问题闭环管理（发现/派发/整改/复查/销项）"""
import logging
from datetime import datetime, timezone, date
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.issue import Issue, IssueStatus
from app.models.daily_log import DailyLog
from app.models.image import SiteImage
from app.models.recognition import RecognitionResult
from app.schemas.issue import IssueCreate, IssueUpdate

logger = logging.getLogger(__name__)

ISSUE_CATEGORIES = ["质量", "安全", "进度", "资源", "其他"]
RISK_LEVELS = {"low", "medium", "high", "critical"}
_STATUS_TRANSITIONS = {
    IssueStatus.open: {IssueStatus.dispatched, IssueStatus.voided},
    IssueStatus.dispatched: {IssueStatus.rectifying, IssueStatus.voided},
    IssueStatus.rectifying: {IssueStatus.resolved, IssueStatus.voided},
    IssueStatus.resolved: {IssueStatus.closed, IssueStatus.rectifying, IssueStatus.voided},
    IssueStatus.closed: set(),
    IssueStatus.voided: set(),
}


def _status_value(s) -> str:
    return s.value if hasattr(s, "value") else str(s)


async def _validate_image_reference(
    db: AsyncSession, image_id: Optional[str], project_id: object, label: str
) -> None:
    """问题证据必须真实存在且与问题属于同一项目。"""
    if not image_id:
        return
    row = (await db.execute(
        select(SiteImage.id, SiteImage.project_id).where(SiteImage.id == image_id)
    )).one_or_none()
    if row is None:
        raise ValidationException(f"{label}不存在或已被删除")
    if str(row.project_id) != str(project_id):
        raise ValidationException(f"{label}必须属于问题所在项目")


class IssueService:
    @staticmethod
    async def get_issue(issue_id: str, db: AsyncSession) -> dict:
        result = await db.execute(select(Issue).where(Issue.id == issue_id))
        issue = result.scalar_one_or_none()
        if not issue:
            raise NotFoundException("问题不存在")
        return _issue_to_dict(issue)

    @staticmethod
    async def list_issues(
        db: AsyncSession,
        project_id: Optional[str] = None,
        status: Optional[IssueStatus] = None,
        workpoint_id: Optional[str] = None,
    ) -> List[dict]:
        query = select(Issue).order_by(Issue.status, Issue.created_at.desc())
        if project_id:
            query = query.where(Issue.project_id == project_id)
        if status:
            query = query.where(Issue.status == status)
        if workpoint_id:
            query = query.where(Issue.workpoint_id == workpoint_id)
        result = await db.execute(query)
        return [_issue_to_dict(i) for i in result.scalars().all()]

    @staticmethod
    async def get_stats(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        query = select(Issue.status, func.count()).group_by(Issue.status)
        if project_id:
            query = query.where(Issue.project_id == project_id)
        rows = (await db.execute(query)).all()
        counts = {_status_value(r[0]): r[1] for r in rows}
        overdue_query = select(func.count()).select_from(Issue).where(
            Issue.deadline < date.today(),
            Issue.status.notin_([IssueStatus.closed, IssueStatus.voided]),
        )
        if project_id:
            overdue_query = overdue_query.where(Issue.project_id == project_id)
        overdue = (await db.execute(overdue_query)).scalar() or 0
        return {
            "open": counts.get("open", 0),
            "rectifying": counts.get("rectifying", 0),
            "resolved": counts.get("resolved", 0),
            "closed": counts.get("closed", 0),
            "voided": counts.get("voided", 0),
            "dispatched": counts.get("dispatched", 0),
            "total": sum(counts.values()),
            "active": sum(counts.get(status, 0) for status in ("open", "dispatched", "rectifying", "resolved")),
            "overdue": overdue,
        }

    @staticmethod
    async def create_issue(data: IssueCreate, user_id: str, db: AsyncSession) -> dict:
        if not data.title.strip():
            raise ValidationException("问题描述不能为空")
        if data.risk_level not in RISK_LEVELS:
            raise ValidationException("风险等级不合法")
        await _validate_image_reference(db, data.discovery_image_id, data.project_id, "发现影像")

        dup = await db.execute(
            select(Issue).where(
                Issue.project_id == data.project_id,
                Issue.title == data.title.strip(),
                Issue.status.in_([IssueStatus.open, IssueStatus.dispatched, IssueStatus.rectifying, IssueStatus.resolved]),
            )
        )
        existing = dup.scalar_one_or_none()
        if existing:
            return _issue_to_dict(existing)

        issue = Issue(
            project_id=data.project_id,
            workpoint_id=data.workpoint_id,
            daily_log_id=data.daily_log_id,
            title=data.title.strip(),
            category=data.category,
            risk_level=data.risk_level,
            control_measures=data.control_measures,
            responsibility=data.responsibility,
            deadline=data.deadline,
            discovery_image_id=data.discovery_image_id,
            status=IssueStatus.open,
            created_by=user_id,
        )
        db.add(issue)
        await db.flush()
        return _issue_to_dict(issue)

    @staticmethod
    async def update_issue(
        issue_id: str, data: IssueUpdate, db: AsyncSession, user_id: Optional[str] = None
    ) -> dict:
        result = await db.execute(select(Issue).where(Issue.id == issue_id))
        issue = result.scalar_one_or_none()
        if not issue:
            raise NotFoundException("问题不存在")
        if issue.status in {IssueStatus.closed, IssueStatus.voided}:
            raise ValidationException("已销项或已作废的问题不可修改，闭环记录已固化")
        if data.risk_level is not None and data.risk_level not in RISK_LEVELS:
            raise ValidationException("风险等级不合法")

        await _validate_image_reference(db, data.rectification_image_id, issue.project_id, "整改影像")
        await _validate_image_reference(db, data.review_image_id, issue.project_id, "复查影像")

        for field in [
            "title", "category", "risk_level", "control_measures", "responsibility", "deadline",
            "workpoint_id", "rectification_note", "review_note", "rectification_image_id", "review_image_id",
        ]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(issue, field, value)

        if data.status is not None:
            if data.status not in _STATUS_TRANSITIONS.get(issue.status, set()):
                raise ValidationException("不允许的问题状态流转")
            if data.status == IssueStatus.resolved and (not data.rectification_note or not data.rectification_image_id):
                raise ValidationException("提交复查前必须填写整改说明并上传整改影像")
            if data.status == IssueStatus.closed and (not data.review_note or not data.review_image_id):
                raise ValidationException("销项前必须填写复查结论并上传复查影像")

            now = datetime.now(timezone.utc)
            issue.status = data.status
            if data.status == IssueStatus.dispatched:
                issue.dispatched_by = user_id
                issue.dispatched_at = now
            elif data.status == IssueStatus.rectifying:
                issue.rectifying_by = user_id
                issue.rectifying_at = now
            elif data.status == IssueStatus.resolved:
                issue.rectification_submitted_by = user_id
                issue.rectification_submitted_at = now
            elif data.status == IssueStatus.closed:
                issue.reviewed_by = user_id
                issue.reviewed_at = now
                issue.closed_by = user_id
                issue.resolved_at = now
            elif data.status == IssueStatus.voided:
                issue.voided_by = user_id
                issue.voided_at = now

        await db.flush()
        return _issue_to_dict(issue)

    @staticmethod
    async def delete_issue(issue_id: str, db: AsyncSession) -> None:
        """问题进入闭环即不允许物理删除；纠错必须走作废状态。"""
        exists = (await db.execute(select(Issue.id).where(Issue.id == issue_id))).scalar_one_or_none()
        if not exists:
            raise NotFoundException("问题不存在")
        raise ValidationException("问题单不允许物理删除；如登记有误，请使用“作废”并保留审计记录")

    @staticmethod
    async def auto_collect_from_logs(project_id: str, db: AsyncSession, user_id: str) -> dict:
        logs = (await db.execute(
            select(DailyLog).where(
                DailyLog.project_id == project_id,
                DailyLog.issues.isnot(None),
                DailyLog.issues != "无",
                DailyLog.issues != "",
            )
        )).scalars().all()
        created = 0
        for log in logs:
            for text in str(log.issues).replace("；", "；").split("；"):
                text = text.strip()
                if not text or text == "无":
                    continue
                try:
                    await IssueService.create_issue(
                        IssueCreate(
                            project_id=project_id,
                            workpoint_id=str(log.workpoint_id) if log.workpoint_id else None,
                            daily_log_id=str(log.id),
                            title=text[:200],
                        ),
                        user_id,
                        db,
                    )
                    created += 1
                except ValidationException:
                    continue
        await db.flush()
        return {"collected": created}

    @staticmethod
    async def create_from_recognition(image_id: str, user_id: str, db: AsyncSession) -> dict:
        image = (await db.execute(select(SiteImage).where(SiteImage.id == image_id))).scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")
        recognition = (await db.execute(
            select(RecognitionResult).where(RecognitionResult.image_id == image.id)
        )).scalar_one_or_none()
        title = (recognition.issues or "") if recognition else ""
        if not title.strip() or title.strip() == "无":
            raise ValidationException("该影像未识别出可归集的现场问题")
        return await IssueService.create_issue(
            IssueCreate(
                project_id=str(image.project_id),
                workpoint_id=str(image.workpoint_id) if image.workpoint_id else None,
                title=title.strip()[:200],
                category="安全" if "安全" in title else "质量",
                discovery_image_id=str(image.id),
            ),
            user_id,
            db,
        )


def _iso(value) -> Optional[str]:
    return value.isoformat() if value else None


def _id(value) -> Optional[str]:
    return str(value) if value else None


def _issue_to_dict(i: Issue) -> dict:
    status = i.status.value if i.status else "open"
    overdue = bool(i.deadline and i.deadline < date.today() and status not in {"closed", "voided"})
    return {
        "id": str(i.id),
        "project_id": str(i.project_id),
        "workpoint_id": _id(i.workpoint_id),
        "daily_log_id": _id(i.daily_log_id),
        "title": i.title,
        "category": i.category,
        "risk_level": i.risk_level or "medium",
        "control_measures": i.control_measures,
        "responsibility": i.responsibility,
        "deadline": i.deadline.isoformat() if i.deadline else None,
        "status": status,
        "overdue": overdue,
        "created_by": str(i.created_by),
        "created_at": _iso(i.created_at),
        "updated_at": _iso(i.updated_at),
        "dispatched_by": _id(i.dispatched_by),
        "dispatched_at": _iso(i.dispatched_at),
        "rectifying_by": _id(i.rectifying_by),
        "rectifying_at": _iso(i.rectifying_at),
        "rectification_submitted_by": _id(i.rectification_submitted_by),
        "rectification_submitted_at": _iso(i.rectification_submitted_at),
        "reviewed_by": _id(i.reviewed_by),
        "reviewed_at": _iso(i.reviewed_at),
        "closed_by": _id(i.closed_by),
        "resolved_at": _iso(i.resolved_at),
        "voided_by": _id(i.voided_by),
        "voided_at": _iso(i.voided_at),
        "rectification_note": i.rectification_note,
        "review_note": i.review_note,
        "discovery_image_id": i.discovery_image_id,
        "rectification_image_id": i.rectification_image_id,
        "review_image_id": i.review_image_id,
    }
