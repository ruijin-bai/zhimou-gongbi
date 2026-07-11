"""AuthService — JWT 生成/验证 + 密码哈希"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password, create_access_token, verify_access_token
from app.core.exceptions import UnauthorizedException
from app.models.user import User

logger = logging.getLogger(__name__)


class AuthService:
    """认证服务"""

    @staticmethod
    async def login(username: str, password: str, db: AsyncSession) -> dict:
        """用户登录，返回 Token + 用户信息"""
        result = await db.execute(select(User).where(User.username == username))
        user = result.scalar_one_or_none()

        if not user or not verify_password(password, user.password_hash):
            raise UnauthorizedException("用户名或密码错误")

        if not user.is_active:
            raise UnauthorizedException("用户已被禁用")

        # 生成 JWT Token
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
            "is_active": user.is_active,
            "project_id": str(user.project_id) if user.project_id else None,
        }
