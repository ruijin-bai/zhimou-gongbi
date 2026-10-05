"""开发期角色快捷登录：只服务仿真演示账号，正式部署保持关闭。

三道限制同时成立才放行：
1. 配置 DEV_QUICK_LOGIN 显式开启（默认关闭，关闭时端点 404）；
2. 用户名以 sim_ 开头且账号启用、非管理员；
3. 该账号关联的项目全部是 -SIM 仿真项目（可以没有项目，用于演示无权限场景）。
"""
from __future__ import annotations

import logging
from typing import Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.exceptions import ForbiddenException, NotFoundException
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.services.auth_service import AuthService

logger = logging.getLogger(__name__)

SIM_PREFIX = "sim_"
SIM_PROJECT_SUFFIX = "-SIM"
WORKBENCH_LABEL = {"leader": "领导", "engineering": "工程", "commercial": "商务", "safety": "安全质量", "field": "现场"}


def enabled() -> bool:
    return bool(settings.DEV_QUICK_LOGIN)


def _require_enabled() -> None:
    if not enabled():
        raise NotFoundException("未开放")


async def _project_codes(db: AsyncSession, user_ids: List) -> Dict[str, List[str]]:
    rows = (await db.execute(
        select(UserProjectLink.user_id, Project.code).join(Project, Project.id == UserProjectLink.project_id)
        .where(UserProjectLink.user_id.in_(user_ids)))).all()
    out: Dict[str, List[str]] = {}
    for uid, code in rows:
        out.setdefault(str(uid), []).append(code)
    return out


def _eligible(user: User, codes: List[str]) -> bool:
    return (bool(user.is_active) and user.username.startswith(SIM_PREFIX) and user.role != UserRole.admin
            and all(c.endswith(SIM_PROJECT_SUFFIX) for c in codes))


async def list_accounts(db: AsyncSession) -> List[dict]:
    _require_enabled()
    users = (await db.execute(select(User).where(User.username.like(f"{SIM_PREFIX}%")).order_by(User.username))).scalars().all()
    codes = await _project_codes(db, [u.id for u in users]) if users else {}
    out = []
    for u in users:
        c = sorted(codes.get(str(u.id), []))
        if _eligible(u, c):
            out.append({"username": u.username, "full_name": u.full_name, "role": u.role.value,
                        "workbench_role": u.workbench_role,
                        "workbench_label": WORKBENCH_LABEL.get(u.workbench_role or "", ""),
                        "projects": [x.removesuffix(SIM_PROJECT_SUFFIX) for x in c]})
    return out


async def login(db: AsyncSession, username: str) -> dict:
    _require_enabled()
    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is None:
        raise ForbiddenException("快捷登录只对仿真演示账号开放")
    codes = (await _project_codes(db, [user.id])).get(str(user.id), [])
    if not _eligible(user, codes):
        raise ForbiddenException("快捷登录只对仿真演示账号开放")
    logger.warning("开发快捷登录: %s（DEV_QUICK_LOGIN 已开启，正式部署须关闭）", user.username)
    return AuthService.issue_session(user)
