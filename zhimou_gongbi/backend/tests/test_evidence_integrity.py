"""P0 回归：正式证据不可物理删除，问题字段按动作授权。"""
import asyncio
from datetime import date

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.issues import _authorize_issue_update
from app.core.evidence_guard import (
    assert_daily_log_deletable,
    assert_daily_log_evidence_mutable,
    assert_image_deletable,
)
from app.core.exceptions import ForbiddenException, ValidationException
from app.database import Base
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.issue import Issue, IssueStatus
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.schemas.issue import IssueUpdate


def _user(role: UserRole) -> User:
    return User(
        username=f"u-{role.value}", password_hash="x", full_name=role.value, role=role,
    )


def test_issue_update_permissions_are_action_scoped():
    technician = _user(UserRole.technician)
    manager = _user(UserRole.project_manager)
    documenter = _user(UserRole.documenter)

    # 技术员可提交整改证据，但不能自行派发或复查销项。
    _authorize_issue_update(technician, IssueUpdate(rectification_note="已整改"))
    with pytest.raises(ForbiddenException):
        _authorize_issue_update(technician, IssueUpdate(responsibility="施工队"))
    with pytest.raises(ForbiddenException):
        _authorize_issue_update(technician, IssueUpdate(review_note="复查通过"))
    with pytest.raises(ForbiddenException):
        _authorize_issue_update(technician, IssueUpdate(status=IssueStatus.closed))

    # 项目经理可复查并销项。
    _authorize_issue_update(manager, IssueUpdate(
        status=IssueStatus.closed,
        review_note="复查通过",
        review_image_id="image-id",
    ))

    # 资料员只读，不能改问题基础信息。
    with pytest.raises(ForbiddenException):
        _authorize_issue_update(documenter, IssueUpdate(title="修改问题"))


def test_formal_evidence_cannot_be_physically_deleted():
    asyncio.run(_formal_evidence_cannot_be_physically_deleted())


async def _formal_evidence_cannot_be_physically_deleted():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project = Project(name="证据保护测试", code="EVIDENCE-QA")
        user = User(
            username="evidence-qa", password_hash="x", full_name="QA", role=UserRole.admin,
        )
        db.add_all([project, user])
        await db.flush()
        workpoint = Workpoint(project_id=project.id, name="路基")
        db.add(workpoint)
        await db.flush()

        log_image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="/tmp/log.jpg",
            original_filename="log.jpg", uploaded_by=user.id,
        )
        issue_image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="/tmp/issue.jpg",
            original_filename="issue.jpg", uploaded_by=user.id,
        )
        free_image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="/tmp/free.jpg",
            original_filename="free.jpg", uploaded_by=user.id,
        )
        db.add_all([log_image, issue_image, free_image])
        await db.flush()

        log = DailyLog(
            project_id=project.id,
            date=date.today(),
            workpoint_id=workpoint.id,
            status=DailyLogStatus.draft,
            created_by=user.id,
        )
        db.add(log)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=log.id, image_id=log_image.id))
        db.add(Issue(
            project_id=project.id,
            workpoint_id=workpoint.id,
            title="现场问题",
            status=IssueStatus.open,
            created_by=user.id,
            discovery_image_id=str(issue_image.id),
        ))
        await db.flush()

        # 纯草稿可删除；一旦进入复核链路，物理删除被永久阻断。
        await assert_daily_log_deletable(str(log.id), db)
        log.status = DailyLogStatus.pending_review
        await db.flush()
        with pytest.raises(ValidationException):
            await assert_daily_log_deletable(str(log.id), db)
        with pytest.raises(ValidationException):
            await assert_daily_log_evidence_mutable(str(log.id), db)

        log.status = DailyLogStatus.returned
        await db.flush()
        with pytest.raises(ValidationException):
            await assert_daily_log_deletable(str(log.id), db)
        # 退回修改后允许纠正证据绑定，但日报本体仍不可抹除。
        await assert_daily_log_evidence_mutable(str(log.id), db)

        # 被日报或问题闭环引用的影像均不可删；未引用影像仍可清理。
        with pytest.raises(ValidationException):
            await assert_image_deletable(str(log_image.id), db)
        with pytest.raises(ValidationException):
            await assert_image_deletable(str(issue_image.id), db)
        await assert_image_deletable(str(free_image.id), db)

    await engine.dispose()
