"""R1 隐患闭环回归：状态顺序、证据门禁、风险和逾期统计。"""
import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ValidationException, ForbiddenException
from app.database import Base
from app.models.issue import IssueStatus
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.models.image import SiteImage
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
        reviewer = User(username="issue-reviewer", password_hash="x", full_name="独立QA", role=UserRole.admin)
        other = Project(name="其他合成项目", code="ISSUE-QA-OTHER")
        db.add_all([project, other, user, reviewer])
        await db.flush()
        workpoint = Workpoint(project_id=project.id, name="路基工程")
        db.add(workpoint)
        await db.flush()
        # 只使用合成 ORM 影像，三阶段均真实存在且同项目；不读取原上传。
        images = [SiteImage(project_id=project.id, uploaded_by=actor.id,
            file_path=f"synthetic://issue-qa/{index}.png", source_kind="synthetic")
            for index, actor in enumerate((user, user, reviewer))]
        wrong = SiteImage(project_id=other.id, uploaded_by=user.id,
            file_path="synthetic://issue-qa/wrong.png", source_kind="synthetic")
        db.add_all(images + [wrong])
        await db.flush()
        actor_id, reviewer_id = str(user.id), str(reviewer.id)
        image_ids, wrong_id = [str(image.id) for image in images], str(wrong.id)
        issue = await IssueService.create_issue(IssueCreate(
            project_id=str(project.id), workpoint_id=str(workpoint.id), title="边坡防护缺失",
            risk_level="high", deadline=date.today() - timedelta(days=1),
            owner_id=actor_id, discovery_image_id=image_ids[0],
        ), str(user.id), db)
        async def change(actor=actor_id, **fields):
            current = await IssueService.get_issue(issue["id"], db)
            return await IssueService.update_issue(issue["id"], IssueUpdate(
                expected_version=current["version"], **fields), db, actor)
        await change(status=IssueStatus.dispatched)
        await change(status=IssueStatus.rectifying)
        with pytest.raises(ValidationException):
            await change(status=IssueStatus.resolved)
        with pytest.raises(ValidationException):
            await change(status=IssueStatus.resolved, rectification_note="假影像禁止", rectification_image_id="rectify-image")
        with pytest.raises(ForbiddenException):
            await change(status=IssueStatus.resolved, rectification_note="跨项目影像禁止", rectification_image_id=wrong_id)
        await change(status=IssueStatus.resolved, rectification_note="已加设防护", rectification_image_id=image_ids[1])
        with pytest.raises(ValidationException):
            await change(actor=reviewer_id, status=IssueStatus.closed)
        with pytest.raises(ForbiddenException):
            await change(status=IssueStatus.closed, review_note="不能自复查", review_image_id=image_ids[2])
        closed = await change(actor=reviewer_id, status=IssueStatus.closed,
            review_note="复查通过", review_image_id=image_ids[2])
        assert closed["status"] == "closed"
        assert closed["risk_level"] == "high"
        with pytest.raises(ValidationException):
            await change(title="不可修改")
        stats = await IssueService.get_stats(db, str(project.id))
        assert stats["closed"] == 1
        assert stats["overdue"] == 0
    await engine.dispose()
