"""R1/P0 隐患闭环回归：状态顺序、证据门禁、审计主体、不可物理删除。"""
import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ValidationException
from app.database import Base
from app.models.image import SiteImage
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
        rectify_image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="/tmp/rectify.jpg",
            original_filename="rectify.jpg", uploaded_by=user.id,
        )
        review_image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="/tmp/review.jpg",
            original_filename="review.jpg", uploaded_by=user.id,
        )
        db.add_all([rectify_image, review_image])
        await db.flush()

        issue = await IssueService.create_issue(IssueCreate(
            project_id=str(project.id), workpoint_id=str(workpoint.id), title="边坡防护缺失",
            risk_level="high", deadline=date.today() - timedelta(days=1),
        ), str(user.id), db)
        dispatched = await IssueService.update_issue(
            issue["id"], IssueUpdate(status=IssueStatus.dispatched), db, str(user.id)
        )
        assert dispatched["dispatched_by"] == str(user.id)
        assert dispatched["dispatched_at"] is not None

        rectifying = await IssueService.update_issue(
            issue["id"], IssueUpdate(status=IssueStatus.rectifying), db, str(user.id)
        )
        assert rectifying["rectifying_by"] == str(user.id)
        assert rectifying["rectifying_at"] is not None

        with pytest.raises(ValidationException):
            await IssueService.update_issue(
                issue["id"], IssueUpdate(status=IssueStatus.resolved), db, str(user.id)
            )

        resolved = await IssueService.update_issue(issue["id"], IssueUpdate(
            status=IssueStatus.resolved,
            rectification_note="已加设防护",
            rectification_image_id=str(rectify_image.id),
        ), db, str(user.id))
        assert resolved["rectification_submitted_by"] == str(user.id)
        assert resolved["rectification_submitted_at"] is not None

        with pytest.raises(ValidationException):
            await IssueService.update_issue(
                issue["id"], IssueUpdate(status=IssueStatus.closed), db, str(user.id)
            )

        closed = await IssueService.update_issue(issue["id"], IssueUpdate(
            status=IssueStatus.closed,
            review_note="复查通过",
            review_image_id=str(review_image.id),
        ), db, str(user.id))
        assert closed["status"] == "closed"
        assert closed["risk_level"] == "high"
        assert closed["reviewed_by"] == str(user.id)
        assert closed["closed_by"] == str(user.id)
        assert closed["reviewed_at"] is not None
        assert closed["resolved_at"] is not None

        with pytest.raises(ValidationException):
            await IssueService.update_issue(issue["id"], IssueUpdate(title="不可修改"), db, str(user.id))
        with pytest.raises(ValidationException):
            await IssueService.delete_issue(issue["id"], db)

        stats = await IssueService.get_stats(db, str(project.id))
        assert stats["closed"] == 1
        assert stats["overdue"] == 0
    await engine.dispose()
