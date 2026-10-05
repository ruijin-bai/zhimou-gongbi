"""项目管理路由 — /projects CRUD（写接口限 admin，后端强制数据隔离）"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permission_codes import Permissions
from app.core.permissions import require_admin, effective_project_id, assert_project_access, require_permission
from app.models.user import User
from app.models.project import ProjectStatus
from app.schemas.common import ApiResponse
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(dependencies=[Depends(require_permission(Permissions.PROJECTS_VIEW))])


@router.get("")
async def list_projects(
    status: Optional[ProjectStatus] = None,
    include_inactive: bool = Query(False, description="是否包含已停用项目（仅 admin）"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目列表（后端按角色强制过滤）"""
    result = await ProjectService.list_projects(
        db, status, include_inactive=include_inactive, viewer=user
    )
    return ApiResponse.success(data=result)


@router.post("")
async def create_project(
    data: ProjectCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """创建项目（仅 admin）"""
    result = await ProjectService.create_project(data, db)
    return ApiResponse.success(data=result, message="项目创建成功")


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """项目详情（非 admin 仅可取归属项目，否则 403）"""
    await assert_project_access(user, project_id, db)
    result = await ProjectService.get_project(project_id, db)
    return ApiResponse.success(data=result)


@router.put("/{project_id}")
async def update_project(
    project_id: str,
    data: ProjectUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """更新项目（仅 admin，支持 is_active 停用/恢复）"""
    result = await ProjectService.update_project(project_id, data, db)
    return ApiResponse.success(data=result, message="项目更新成功")


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    force: bool = Query(False, description="是否强制级联删除（有下挂数据二次确认）"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """删除项目（仅 admin）

    默认拦截存在下挂数据的项目（409，data 含各表计数）；
    仅 force=true 才级联物理删除。
    """
    await ProjectService.delete_project(db, project_id, force=force)
    return ApiResponse.success(message="项目删除成功")
