"""现场问题路由 — /issues CRUD + 状态流转 + 统计"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permissions import effective_project_id, assert_project_access, check_permission
from app.core.exceptions import ForbiddenException
from app.models.user import User, UserRole
from app.models.issue import IssueStatus
from app.models.image import SiteImage
from app.schemas.common import ApiResponse
from app.schemas.issue import IssueCreate, IssueUpdate
from app.services.issue_service import IssueService

router = APIRouter()


def _require_issue_permission(user: User, permission: str) -> None:
    if not check_permission(user.role, permission):
        raise ForbiddenException(f"无权限：需要 {permission} 权限")


@router.get("")
async def list_issues(
    project_id: Optional[UUID] = None,
    status: Optional[IssueStatus] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """问题列表（注入项目过滤）"""
    _require_issue_permission(user, "issues:view")
    eff = await effective_project_id(user, project_id, db)
    items = await IssueService.list_issues(db, project_id=str(eff) if eff else None, status=status, workpoint_id=workpoint_id)
    return ApiResponse.success(data=items)


@router.get("/stats")
async def get_issue_stats(
    project_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """问题状态统计（待整改/整改中/已销项）"""
    _require_issue_permission(user, "issues:view")
    eff = await effective_project_id(user, project_id, db)
    stats = await IssueService.get_stats(db, project_id=str(eff) if eff else None)
    return ApiResponse.success(data=stats)


@router.post("")
async def create_issue(
    data: IssueCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """登记问题（非 admin 仅可登记到授权项目）"""
    _require_issue_permission(user, "issues:discover")
    await assert_project_access(user, data.project_id, db)
    issue = await IssueService.create_issue(data, str(user.id), db)
    return ApiResponse.success(data=issue, message="问题已登记")


@router.patch("/{issue_id}")
async def update_issue(
    issue_id: str,
    data: IssueUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """更新问题（状态流转：待整改→整改中→已整改→已销项）"""
    target = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, target.get("project_id"), db)
    if data.status is not None:
        status_permissions = {
            IssueStatus.dispatched: "issues:dispatch",
            IssueStatus.rectifying: "issues:rectify",
            IssueStatus.resolved: "issues:rectify",
            IssueStatus.closed: "issues:close",
            IssueStatus.voided: "issues:close",
        }
        _require_issue_permission(user, status_permissions.get(data.status, "issues:discover"))
    result = await IssueService.update_issue(issue_id, data, db)
    return ApiResponse.success(data=result, message="问题已更新")


@router.delete("/{issue_id}")
async def delete_issue(
    issue_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """删除问题"""
    target = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, target.get("project_id"), db)
    await IssueService.delete_issue(issue_id, db)
    return ApiResponse.success(message="问题已删除")


@router.post("/collect-from-logs")
async def collect_issues_from_logs(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """将日报中的问题文本一次归集为可流转的现场问题。"""
    _require_issue_permission(user, "issues:discover")
    await assert_project_access(user, project_id, db)
    result = await IssueService.auto_collect_from_logs(str(project_id), db, str(user.id))
    return ApiResponse.success(data=result, message="日报问题已归集")


@router.post("/from-recognition/{image_id}")
async def create_issue_from_recognition(
    image_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """将单张影像的 AI 识别问题转入闭环。"""
    _require_issue_permission(user, "issues:discover")
    image_project_id = (await db.execute(
        select(SiteImage.project_id).where(SiteImage.id == image_id)
    )).scalar_one_or_none()
    if image_project_id is not None:
        await assert_project_access(user, image_project_id, db)
    result = await IssueService.create_from_recognition(image_id, str(user.id), db)
    return ApiResponse.success(data=result, message="AI 识别问题已转入闭环")
