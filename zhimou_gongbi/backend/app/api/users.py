"""用户管理路由 — /users CRUD（成员管理支持按 project_id 过滤）"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db, get_current_user
from app.core.permissions import require_permission, require_admin
from app.models.user import User, UserRole
from app.schemas.common import ApiResponse
from app.schemas.user import UserCreate, UserUpdate, ResetPasswordRequest
from app.services.user_service import UserService

router = APIRouter()


@router.get("")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    role: Optional[UserRole] = None,
    project_id: Optional[str] = Query(None, description="按归属项目过滤（admin 成员管理）"),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("users:view")),
):
    """用户列表"""
    result = await UserService.list_users(db, page, page_size, role, project_id=project_id)
    return ApiResponse.success(data=result)


@router.post("")
async def create_user(
    data: UserCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("users:create")),
):
    """创建用户"""
    result = await UserService.create_user(data, db)
    return ApiResponse.success(data=result, message="用户创建成功")


@router.patch("/{user_id}")
async def update_user(
    user_id: str,
    data: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_permission("users:edit")),
):
    """更新用户（含 project_id 成员绑定/解绑）"""
    result = await UserService.update_user(user_id, data, db)
    return ApiResponse.success(data=result, message="用户更新成功")


@router.post("/{user_id}/reset-password")
async def reset_password(
    user_id: str,
    data: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("users:edit")),
):
    """重置密码"""
    await UserService.reset_password(user_id, data.new_password, db)
    return ApiResponse.success(message="密码重置成功")


@router.delete("/{user_id}")
async def delete_user(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_admin),
):
    """删除用户（仅管理员，不能删除自己）"""
    if str(user.id) == user_id:
        from app.core.exceptions import ForbiddenException
        raise ForbiddenException("不能删除当前登录的账号")
    await UserService.delete_user(user_id, db)
    return ApiResponse.success(message="用户删除成功")
