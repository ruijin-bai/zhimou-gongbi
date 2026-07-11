"""RBAC 角色权限 — API 级权限检查 + 项目数据隔离助手"""
from typing import List, Optional

from fastapi import Depends, HTTPException, status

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
    ],
    UserRole.project_manager: [
        "dashboard:view", "images:view", "images:upload", "recognition:view", "recognition:execute",
        "daily_logs:view", "daily_logs:create", "daily_logs:edit", "daily_logs:submit", "daily_logs:approve", "daily_logs:return",
        "reports:view", "reports:generate", "reports:edit", "reports:submit",
        "workpoints:view", "export:view",
    ],
    UserRole.technician: [
        "dashboard:view", "images:view", "images:upload", "recognition:view", "recognition:execute",
        "daily_logs:view", "daily_logs:create", "daily_logs:edit", "daily_logs:submit",
        "reports:view", "workpoints:view",
    ],
    UserRole.documenter: [
        "dashboard:view", "images:view", "recognition:view",
        "daily_logs:view", "reports:view", "workpoints:view", "export:view",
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
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"无权限：需要 {permission} 权限",
            )
        return user
    return _check


def require_roles(roles: List[UserRole]):
    """FastAPI 依赖：要求指定角色之一"""
    async def _check(user = Depends(get_current_user)):
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"无权限：需要 {', '.join(r.value for r in roles)} 角色",
            )
        return user
    return _check


# 仅管理员可用的依赖（项目写接口 / 项目管理页后端守卫）
require_admin = require_roles([UserRole.admin])


def effective_project_id(user: User, requested: Optional[object]) -> Optional[object]:
    """计算实际生效的 project_id（后端强制数据隔离核心）

    - admin：使用前端传入的 requested（可为 None = 全部项目）
    - 非 admin：忽略前端传入，强制返回 user.project_id（单值归属）
    """
    if user.role == UserRole.admin:
        return requested
    return user.project_id


def assert_project_access(user: User, resource_project_id: Optional[object]) -> None:
    """校验当前用户是否可访问某资源（越权返回 403）

    - admin：全局可见，放行。
    - 非 admin 且资源无归属：拒绝。
    - 非 admin 且自身未分配项目：拒绝（前端提示联系管理员）。
    - 非 admin 且资源归属 ≠ 自身归属：拒绝。
    """
    if user.role == UserRole.admin:
        return
    if resource_project_id is None:
        raise ForbiddenException("无权限访问该资源")
    if user.project_id is None:
        raise ForbiddenException("用户未分配项目，请联系管理员")
    if str(user.project_id) != str(resource_project_id):
        raise ForbiddenException("无权限访问非归属项目的数据")
