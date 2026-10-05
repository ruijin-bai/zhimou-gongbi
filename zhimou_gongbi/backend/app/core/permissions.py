"""RBAC 角色权限 — API 级权限检查 + 项目数据隔离助手"""
from dataclasses import dataclass
from typing import List, Optional

from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, UserRole
from app.dependencies import get_current_user
from app.core.exceptions import ForbiddenException
from app.core.permission_codes import Permissions


# 角色权限矩阵（权限码取自 Permissions 常量，禁止在 router 里写裸字面量）
#
# 设计原则：
# - 管理员域（项目 CRUD、用户授权、AI 密钥配置）只给 admin，业务角色一律不开放；
# - 写入/高危动作（周月报生成提交、工点增删改、BOQ 导入、导出、问题流转）按角色逐级下放；
# - 只读视图（看板、资产、异常）对全部角色开放，数据层面仍由 effective_project_id 隔离。
# 只读看板对全部角色开放：敏感的是「导出/写入」动作，不是「看」。
# 数据层面仍由 effective_project_id 隔离，非归属项目数据不会出现在结果里。
_ALL_VIEW = [
    Permissions.DASHBOARD_VIEW,
    Permissions.PROJECTS_VIEW,
    Permissions.WORKPOINTS_VIEW,
    Permissions.TEMPLATES_VIEW,
    Permissions.DATA_ASSETS_VIEW,
    Permissions.EFFECTS_VIEW,
    Permissions.EFFECTS_EXPORT,
    Permissions.EXCEPTIONS_VIEW,
    Permissions.WORKBENCH_VIEW,
    Permissions.AGENTS_VIEW,
]

ROLE_PERMISSIONS = {
    UserRole.admin: ["*"],  # 管理员拥有所有权限（含 users:* / projects:manage / system_config:manage）
    UserRole.manager: [
        *_ALL_VIEW,
        Permissions.EFFECTS_RECORD, Permissions.EFFECTS_REVIEW,
        Permissions.IMAGES_VIEW, Permissions.IMAGES_UPLOAD,
        Permissions.RECOGNITION_VIEW, Permissions.RECOGNITION_EXECUTE,
        Permissions.DAILY_LOGS_VIEW, Permissions.DAILY_LOGS_CREATE, Permissions.DAILY_LOGS_EDIT,
        Permissions.DAILY_LOGS_SUBMIT, Permissions.DAILY_LOGS_APPROVE, Permissions.DAILY_LOGS_RETURN,
        Permissions.REPORTS_VIEW, Permissions.REPORTS_GENERATE, Permissions.REPORTS_EDIT, Permissions.REPORTS_SUBMIT,
        Permissions.WORKPOINTS_CREATE, Permissions.WORKPOINTS_EDIT, Permissions.WORKPOINTS_DELETE,
        Permissions.WORKPOINTS_IMPORT,
        Permissions.EXPORT_VIEW,
        Permissions.ISSUES_VIEW, Permissions.ISSUES_DISCOVER, Permissions.ISSUES_DISPATCH,
        Permissions.ISSUES_RECTIFY,         Permissions.ISSUES_REVIEW, Permissions.ISSUES_CLOSE,
        Permissions.ISSUES_MANAGE,
        Permissions.COCKPIT_VIEW, Permissions.COCKPIT_MANAGE,
        Permissions.TEMPLATES_MANAGE,
        Permissions.P6_VIEW, Permissions.P6_MANAGE,
        Permissions.AGENTS_RUN, Permissions.AGENTS_DECIDE, Permissions.VALUE_RECORDS_IMPORT,
    ],
    UserRole.project_manager: [
        *_ALL_VIEW,
        Permissions.EFFECTS_RECORD, Permissions.EFFECTS_REVIEW,
        Permissions.IMAGES_VIEW, Permissions.IMAGES_UPLOAD,
        Permissions.RECOGNITION_VIEW, Permissions.RECOGNITION_EXECUTE,
        Permissions.DAILY_LOGS_VIEW, Permissions.DAILY_LOGS_CREATE, Permissions.DAILY_LOGS_EDIT,
        Permissions.DAILY_LOGS_SUBMIT, Permissions.DAILY_LOGS_APPROVE, Permissions.DAILY_LOGS_RETURN,
        Permissions.REPORTS_VIEW, Permissions.REPORTS_GENERATE, Permissions.REPORTS_EDIT, Permissions.REPORTS_SUBMIT,
        Permissions.WORKPOINTS_CREATE, Permissions.WORKPOINTS_EDIT, Permissions.WORKPOINTS_DELETE,
        Permissions.WORKPOINTS_IMPORT,
        Permissions.EXPORT_VIEW,
        Permissions.ISSUES_VIEW, Permissions.ISSUES_DISCOVER, Permissions.ISSUES_DISPATCH,
        Permissions.ISSUES_RECTIFY,         Permissions.ISSUES_REVIEW, Permissions.ISSUES_CLOSE,
        Permissions.ISSUES_MANAGE,
        Permissions.COCKPIT_VIEW, Permissions.COCKPIT_MANAGE,
        Permissions.TEMPLATES_MANAGE,
        Permissions.P6_VIEW,
        Permissions.AGENTS_RUN, Permissions.AGENTS_DECIDE, Permissions.VALUE_RECORDS_IMPORT,
    ],
    UserRole.technician: [
        *_ALL_VIEW,
        Permissions.EFFECTS_RECORD,
        Permissions.IMAGES_VIEW, Permissions.IMAGES_UPLOAD,
        Permissions.RECOGNITION_VIEW, Permissions.RECOGNITION_EXECUTE,
        Permissions.DAILY_LOGS_VIEW, Permissions.DAILY_LOGS_CREATE, Permissions.DAILY_LOGS_EDIT,
        Permissions.DAILY_LOGS_SUBMIT,
        Permissions.REPORTS_VIEW,
        Permissions.ISSUES_VIEW, Permissions.ISSUES_DISCOVER, Permissions.ISSUES_RECTIFY,
        Permissions.COCKPIT_VIEW,
        Permissions.AGENTS_RUN,
    ],
    UserRole.documenter: [
        *_ALL_VIEW,
        Permissions.IMAGES_VIEW,
        Permissions.RECOGNITION_VIEW,
        Permissions.DAILY_LOGS_VIEW,
        Permissions.REPORTS_VIEW,
        Permissions.EXPORT_VIEW,
        Permissions.ISSUES_VIEW,
        Permissions.COCKPIT_VIEW,
        Permissions.P6_VIEW,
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

    # 打标记：供 tests/test_permission_matrix.py 静态扫描端点权限覆盖，
    # 防止新增端点忘记挂权限、或权限码与角色矩阵再次漂移。
    _check.permission_code = permission
    return _check


def require_roles(roles: List[UserRole]):
    """FastAPI 依赖：要求指定角色之一"""
    async def _check(user = Depends(get_current_user)):
        if user.role not in roles:
            raise ForbiddenException(f"无权限：需要 {', '.join(r.value for r in roles)} 角色")
        return user

    _check.required_roles = roles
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
    - 非 admin：无授权项目或显式请求未授权项目时拒绝；
      未指定项目时才默认取第一个授权项目。
    """
    if user.role == UserRole.admin:
        return requested

    authorized = await _get_authorized_project_ids(user, db)
    if not authorized:
        raise ForbiddenException("用户未分配任何项目，请联系管理员")
    if requested is not None:
        if str(requested) not in authorized:
            raise ForbiddenException("无权限访问非归属项目的数据")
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


@dataclass(frozen=True)
class ProjectQueryScope:
    """列表查询的显式范围；仅管理员可使用 all_projects。"""

    project_id: Optional[str]
    all_projects: bool = False


async def resolve_project_query_scope(
    user: User, requested: Optional[object], db: AsyncSession,
) -> ProjectQueryScope:
    """有明确项目时先授权；无项目时普通用户默认拒绝。"""
    if requested is not None:
        await assert_project_access(user, requested, db)
        return ProjectQueryScope(str(requested))
    if user.role == UserRole.admin:
        return ProjectQueryScope(None, all_projects=True)
    authorized = await _get_authorized_project_ids(user, db)
    if not authorized:
        raise ForbiddenException("用户未分配任何项目，请联系管理员")
    return ProjectQueryScope(authorized[0])
