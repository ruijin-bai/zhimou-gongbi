"""RBAC 角色权限 — API 级权限检查 + 项目数据隔离助手"""
from typing import List, Optional

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserRole
from app.dependencies import get_current_user
from app.core.exceptions import ForbiddenException


# 角色权限矩阵
ROLE_PERMISSIONS = {
    UserRole.admin: ["*"],  # 管理员拥有所有权限
    UserRole.manager: [
        "dashboard:view", "images:view", "images:upload", "recognition:view", "recognition:execute",
        "daily_logs:view", "daily_logs:create", "daily_logs:edit", "daily_logs:submit", "daily_logs:approve", "daily_logs:return",
        "reports:view", "reports:generate", "reports:edit", "reports:submit",
        "workpoints:view", "export:view",
        "issues:view", "issues:discover", "issues:dispatch", "issues:rectify", "issues:review", "issues:close",
        "production_cockpit:view", "production_cockpit:manage",
    ],
    UserRole.project_manager: [
        "dashboard:view", "images:view", "images:upload", "recognition:view", "recognition:execute",
        "daily_logs:view", "daily_logs:create", "daily_logs:edit", "daily_logs:submit", "daily_logs:approve", "daily_logs:return",
        "reports:view", "reports:generate", "reports:edit", "reports:submit",
        "workpoints:view", "export:view",
        "issues:view", "issues:discover", "issues:dispatch", "issues:rectify", "issues:review", "issues:close",
        "production_cockpit:view", "production_cockpit:manage",
    ],
    UserRole.technician: [
        "dashboard:view", "images:view", "images:upload", "recognition:view", "recognition:execute",
        "daily_logs:view", "daily_logs:create", "daily_logs:edit", "daily_logs:submit",
        "reports:view", "workpoints:view",
        "issues:view", "issues:discover", "issues:rectify",
        "production_cockpit:view",
    ],
    UserRole.documenter: [
        "dashboard:view", "images:view", "recognition:view",
        "daily_logs:view", "reports:view", "workpoints:view", "export:view",
        "issues:view",
        "production_cockpit:view",
    ],
}


def check_permission(role: UserRole, permission: str) -> bool:
    """检查角色是否拥有指定权限"""
    perms = ROLE_PERMISSIONS.get(role, [])
    return "*" in perms or permission in perms


def require_permission(permission: str):
    """FastAPI 依赖：要求指定权限"""
    async def _check(user = Depends(get_current_user)):
        if not check_permission(user.role, permission):
            raise ForbiddenException(f"无权限：需要 {permission} 权限")
        return user
    return _check


def require_roles(roles: List[UserRole]):
    """FastAPI 依赖：要求指定角色之一"""
    async def _check(user = Depends(get_current_user)):
        if user.role not in roles:
            raise ForbiddenException(f"无权限：需要 {', '.join(r.value for r in roles)} 角色")
        return user
    return _check


# 仅管理员可用的依赖（项目写接口 / 项目管理页后端守卫）
require_admin = require_roles([UserRole.admin])


async def _get_authorized_project_ids(user: User, db: AsyncSession) -> List[str]:
    """获取用户授权的项目 ID 列表（带内存缓存，同一请求周期内复用）。

    非 admin 用户从 user_project_links 加载授权项目 ID；
    admin 用户不查表，直接返回空列表（权限由 role 全局旁路）。
    """
    if user.role == UserRole.admin:
        return []

    if hasattr(user, '_cached_project_ids'):
        return user._cached_project_ids

    from app.models.user_project_link import UserProjectLink
    result = await db.execute(
        select(UserProjectLink.project_id)
        .where(UserProjectLink.user_id == user.id)
    )
    ids = [str(row[0]) for row in result.all()]
    user._cached_project_ids = ids
    return ids


async def effective_project_id(
    user: User,
    requested: Optional[object],
    db: AsyncSession,
) -> Optional[object]:
    """计算实际生效的 project_id（后端强制数据隔离核心）

    - admin：使用前端传入的 requested（可为 None = 全部项目）
    - 非 admin：
        1. 从 user_project_links 加载授权项目 ID 列表
        2. 若无授权项目：返回 None
        3. 若 requested 在授权列表内：返回 requested
        4. 否则：返回第一个授权项目 ID
    """
    if user.role == UserRole.admin:
        return requested

    authorized = await _get_authorized_project_ids(user, db)
    if not authorized:
        return None
    if requested is not None and str(requested) in authorized:
        return requested
    return authorized[0]


async def assert_project_access(
    user: User,
    resource_project_id: Optional[object],
    db: AsyncSession,
) -> None:
    """校验当前用户是否可访问某资源（越权返回 403）

    - admin：全局可见，放行。
    - 非 admin 且资源无归属：拒绝。
    - 非 admin 且无任何授权项目：拒绝（提示联系管理员）。
    - 非 admin 且资源归属不在授权列表内：拒绝。
    """
    if user.role == UserRole.admin:
        return
    if resource_project_id is None:
        raise ForbiddenException("无权限访问该资源")
    authorized = await _get_authorized_project_ids(user, db)
    if not authorized:
        raise ForbiddenException("用户未分配任何项目，请联系管理员")
    if str(resource_project_id) not in authorized:
        raise ForbiddenException("无权限访问非归属项目的数据")
