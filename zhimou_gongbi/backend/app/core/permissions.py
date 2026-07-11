"""RBAC 角色权限 — API 级权限检查"""
from typing import List, Optional

from fastapi import Depends, HTTPException, status

from app.models.user import UserRole
from app.dependencies import get_current_user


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
