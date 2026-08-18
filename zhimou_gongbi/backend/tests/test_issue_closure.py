"""R1 隐患闭环回归：状态顺序、证据门禁、风险和逾期统计。"""
import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ValidationException
from app.database import Base
from app.models.issue import IssueStatus
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.schemas.issue import IssueCreate, IssueUpdate
from app.services.issue_service import IssueService


def test_issue_closure_requires_evidence_and_freezes_closed_record():
    asyncio.run(_issue_closure_requires_evidence_and_freezes_closed_record())


async def _issue_closure_requires_evidence_and_freezes_closed_record():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as db:
        project = Project(name="隐患闭环测试", code="ISSUE-QA")
        user = User(username="issue-qa", password_hash="x", full_name="QA", role=UserRole.admin)
        db.add_all([project, user])
        await db.flush()
        workpoint = Workpoint(project_id=project.id, name="路基工程")
        db.add(workpoint)
        await db.flush()
        issue = await IssueService.create_issue(IssueCreate(
            project_id=str(project.id), workpoint_id=str(workpoint.id), title="边坡防护缺失",
            risk_level="high", deadline=date.today() - timedelta(days=1),
        ), str(user.id), db)
        await IssueService.update_issue(issue["id"], IssueUpdate(status=IssueStatus.dispatched), db)
        await IssueService.update_issue(issue["id"], IssueUpdate(status=IssueStatus.rectifying), db)
        with pytest.raises(ValidationException):
            await IssueService.update_issue(issue["id"], IssueUpdate(status=IssueStatus.resolved), db)
        await IssueService.update_issue(issue["id"], IssueUpdate(
            status=IssueStatus.resolved, rectification_note="已加设防护", rectification_image_id="rectify-image",
        ), db)
        with pytest.raises(ValidationException):
            await IssueService.update_issue(issue["id"], IssueUpdate(status=IssueStatus.closed), db)
        closed = await IssueService.update_issue(issue["id"], IssueUpdate(
            status=IssueStatus.closed, review_note="复查通过", review_image_id="review-image",
        ), db)
        assert closed["status"] == "closed"
        assert closed["risk_level"] == "high"
        with pytest.raises(ValidationException):
            await IssueService.update_issue(issue["id"], IssueUpdate(title="不可修改"), db)
        stats = await IssueService.get_stats(db, str(project.id))
        assert stats["closed"] == 1
        assert stats["overdue"] == 0
    await engine.dispose()
