"""AuthService — JWT 生成/验证 + 密码哈希 + 登录限流"""
import logging
import time
from datetime import datetime, timezone
from threading import Lock

import bcrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    verify_access_token,
    _DUMMY_HASH,
)
from app.core.exceptions import UnauthorizedException
from app.models.user import User

logger = logging.getLogger(__name__)

# ===== 轻量登录限流（内存字典 + 锁，无外部依赖） =====
# 同一 (用户名, IP) 在窗口内连续失败 N 次后临时锁定 X 分钟。
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_MINUTES = 15
_login_failures: dict = {}  # key -> list[float]（失败时间戳）
_login_lock = Lock()


def _login_rate_key(username: str, client_ip: str) -> str:
    return f"{(username or '').lower()}|{client_ip}"


def _is_login_locked(key: str) -> bool:
    now = time.time()
    window = LOGIN_LOCK_MINUTES * 60
    with _login_lock:
        ts = _login_failures.get(key)
        if not ts:
            return False
        ts = [t for t in ts if now - t < window]
        _login_failures[key] = ts
        return len(ts) >= LOGIN_MAX_FAILS


def _record_login_failure(key: str) -> None:
    now = time.time()
    with _login_lock:
        _login_failures.setdefault(key, []).append(now)


def _clear_login_failures(key: str) -> None:
    with _login_lock:
        _login_failures.pop(key, None)


class AuthService:
    """认证服务"""

    @staticmethod
    async def login(username: str, password: str, db: AsyncSession, client_ip: str = "") -> dict:
        """用户登录，返回 Token + 用户信息

        - 统一错误文案，用户不存在与密码错误走同一分支，缓解时序用户枚举。
        - 内存限流：连续失败达阈值临时锁定。
        """
        key = _login_rate_key(username, client_ip)
        if _is_login_locked(key):
            raise UnauthorizedException(
                f"登录失败次数过多，请 {LOGIN_LOCK_MINUTES} 分钟后再试"
            )

        result = await db.execute(select(User).where(User.username == username))
        user = result.scalar_one_or_none()

        if not user or not verify_password(password, user.password_hash):
            # 用户不存在时也执行一次恒定时间假校验，抹平时序差异
            verify_password(password, _DUMMY_HASH)
            _record_login_failure(key)
            raise UnauthorizedException("用户名或密码错误")

        if not user.is_active:
            raise UnauthorizedException("用户已被禁用")

        # 登录成功，清除失败计数
        _clear_login_failures(key)
        return AuthService.issue_session(user)

    @staticmethod
    def issue_session(user: User) -> dict:
        """为已通过校验的用户签发 Token 与用户摘要（口令登录与开发快捷登录共用）。"""
        token_data = {
            "sub": str(user.id),
            "username": user.username,
            "role": user.role.value,
        }
        token = create_access_token(token_data)

        logger.info("用户登录成功: %s (%s)", user.username, user.role)

        return {
            "access_token": token,
            "token_type": "bearer",
            "user": {
                "id": str(user.id),
                "username": user.username,
                "full_name": user.full_name,
                "role": user.role.value,
                "workbench_role": getattr(user, "workbench_role", None),
                "project_id": str(user.project_id) if user.project_id else None,
            },
        }

    @staticmethod
    async def refresh_token(user: User) -> dict:
        """刷新 Token"""
        token_data = {
            "sub": str(user.id),
            "username": user.username,
            "role": user.role.value,
        }
        token = create_access_token(token_data)
        return {
            "access_token": token,
            "token_type": "bearer",
        }

    @staticmethod
    async def get_current_user_info(user: User) -> dict:
        """获取当前用户信息"""
        return {
            "id": str(user.id),
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role.value,
            "workbench_role": getattr(user, "workbench_role", None),
            "is_active": user.is_active,
            "project_id": str(user.project_id) if user.project_id else None,
        }
