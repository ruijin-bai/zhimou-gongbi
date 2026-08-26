"""现场问题路由 — /issues CRUD + 状态流转 + 统计"""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permissions import effective_project_id, assert_project_access, check_permission
from app.core.exceptions import ForbiddenException
from app.models.user import User
from app.models.issue import IssueStatus
from app.models.image import SiteImage
from app.schemas.common import ApiResponse
from app.schemas.issue import IssueCreate, IssueUpdate
from app.services.issue_service import IssueService

router = APIRouter()

_DISCOVERY_FIELDS = {"title", "category", "risk_level", "workpoint_id"}
_DISPATCH_FIELDS = {"responsibility", "deadline", "control_measures"}
_RECTIFY_FIELDS = {"rectification_note", "rectification_image_id"}
_REVIEW_FIELDS = {"review_note", "review_image_id"}
_STATUS_PERMISSIONS = {
    IssueStatus.dispatched: "issues:dispatch",
    IssueStatus.rectifying: "issues:rectify",
    IssueStatus.resolved: "issues:rectify",
    IssueStatus.closed: "issues:close",
    IssueStatus.voided: "issues:close",
}


def _require_issue_permission(user: User, permission: str) -> None:
    if not check_permission(user.role, permission):
        raise ForbiddenException(f"无权限：需要 {permission} 权限")


def _authorize_issue_update(user: User, data: IssueUpdate) -> None:
    """按修改字段和目标状态分别授权，不能只依赖项目可见性。"""
    fields = set(data.model_fields_set)
    if fields & _DISCOVERY_FIELDS:
        _require_issue_permission(user, "issues:discover")
    if fields & _DISPATCH_FIELDS:
        _require_issue_permission(user, "issues:dispatch")
    if fields & _RECTIFY_FIELDS:
        _require_issue_permission(user, "issues:rectify")
    if fields & _REVIEW_FIELDS:
        _require_issue_permission(user, "issues:review")
    if "status" in fields and data.status is not None:
        _require_issue_permission(user, _STATUS_PERMISSIONS.get(data.status, "issues:discover"))
        # 销项同时意味着完成复查，必须兼具 review 和 close 权限。
        if data.status == IssueStatus.closed:
            _require_issue_permission(user, "issues:review")


@router.get("")
async def list_issues(
    project_id: Optional[UUID] = None,
    status: Optional[IssueStatus] = None,
    workpoint_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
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
    """登记问题；责任、期限和措施属于派发动作，需 dispatch 权限。"""
    _require_issue_permission(user, "issues:discover")
    if data.responsibility is not None or data.deadline is not None or data.control_measures is not None:
        _require_issue_permission(user, "issues:dispatch")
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
    target = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, target.get("project_id"), db)
    _authorize_issue_update(user, data)
    result = await IssueService.update_issue(issue_id, data, db, str(user.id))
    return ApiResponse.success(data=result, message="问题已更新")


@router.delete("/{issue_id}")
async def delete_issue(
    issue_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """保留兼容入口，但问题闭环禁止物理删除；应使用 status=voided。"""
    target = await IssueService.get_issue(issue_id, db)
    await assert_project_access(user, target.get("project_id"), db)
    _require_issue_permission(user, "issues:close")
    await IssueService.delete_issue(issue_id, db)
    return ApiResponse.success(message="问题已删除")


@router.post("/collect-from-logs")
async def collect_issues_from_logs(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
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
    _require_issue_permission(user, "issues:discover")
    image_project_id = (await db.execute(
        select(SiteImage.project_id).where(SiteImage.id == image_id)
    )).scalar_one_or_none()
    if image_project_id is not None:
        await assert_project_access(user, image_project_id, db)
    result = await IssueService.create_from_recognition(image_id, str(user.id), db)
    return ApiResponse.success(data=result, message="AI 识别问题已转入闭环")
