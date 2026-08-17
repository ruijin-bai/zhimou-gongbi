"""IssueService — 现场问题闭环管理（发现/派发/整改/销项）"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException
from app.models.issue import Issue, IssueStatus
from app.models.daily_log import DailyLog
from app.schemas.issue import IssueCreate, IssueUpdate

logger = logging.getLogger(__name__)

# 问题类别
ISSUE_CATEGORIES = ["质量", "安全", "进度", "资源", "其他"]


def _status_value(s) -> str:
    """枚举成员/字符串统一取字符串值（str(枚举) 会带类名前缀，需 .value）"""
    return s.value if hasattr(s, "value") else str(s)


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
        """问题状态统计：待整改/整改中/待复查/已销项（供周报量化与看板）"""
        query = select(Issue.status, func.count()).group_by(Issue.status)
        if project_id:
            query = query.where(Issue.project_id == project_id)
        rows = (await db.execute(query)).all()
        counts = {_status_value(r[0]): r[1] for r in rows}
        return {
            "open": counts.get("open", 0),
            "rectifying": counts.get("rectifying", 0),
            "resolved": counts.get("resolved", 0),
            "closed": counts.get("closed", 0),
            "total": sum(counts.values()),
            "active": counts.get("open", 0) + counts.get("rectifying", 0),
        }

    @staticmethod
    async def create_issue(data: IssueCreate, user_id: str, db: AsyncSession) -> dict:
        if not data.title.strip():
            raise ValidationException("问题描述不能为空")
        # 防重复：同项目同分部分项存在同描述未销项问题则复用，避免刷屏
        dup = await db.execute(
            select(Issue).where(
                Issue.project_id == data.project_id,
                Issue.title == data.title.strip(),
                Issue.status.in_([IssueStatus.open, IssueStatus.rectifying]),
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
            responsibility=data.responsibility,
            deadline=data.deadline,
            status=IssueStatus.open,
            created_by=user_id,
        )
        db.add(issue)
        await db.flush()
        return _issue_to_dict(issue)

    @staticmethod
    async def update_issue(issue_id: str, data: IssueUpdate, db: AsyncSession) -> dict:
        result = await db.execute(select(Issue).where(Issue.id == issue_id))
        issue = result.scalar_one_or_none()
        if not issue:
            raise NotFoundException("问题不存在")
        for field in ["title", "category", "responsibility", "deadline", "workpoint_id"]:
            value = getattr(data, field, None)
            if value is not None:
                setattr(issue, field, value)
        if data.status is not None:
            issue.status = data.status
            issue.resolved_at = datetime.now(timezone.utc) if data.status == IssueStatus.closed else None
        await db.flush()
        return _issue_to_dict(issue)

    @staticmethod
    async def delete_issue(issue_id: str, db: AsyncSession) -> None:
        result = await db.execute(select(Issue).where(Issue.id == issue_id))
        issue = result.scalar_one_or_none()
        if not issue:
            raise NotFoundException("问题不存在")
        await db.delete(issue)
        await db.flush()

    @staticmethod
    async def auto_collect_from_logs(project_id: str, db: AsyncSession, user_id: str) -> dict:
        """从区间日报的 issues 文本自动归集问题（去重）到 Issue 实体，返回新增数"""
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
            # 文本以 '；'/'；' 分隔多条问题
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


def _issue_to_dict(i: Issue) -> dict:
    return {
        "id": str(i.id),
        "project_id": str(i.project_id),
        "workpoint_id": str(i.workpoint_id) if i.workpoint_id else None,
        "daily_log_id": str(i.daily_log_id) if i.daily_log_id else None,
        "title": i.title,
        "category": i.category,
        "responsibility": i.responsibility,
        "deadline": i.deadline.isoformat() if i.deadline else None,
        "status": i.status.value if i.status else "open",
        "created_by": str(i.created_by),
        "created_at": i.created_at.isoformat() if i.created_at else None,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
        "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None,
    }
