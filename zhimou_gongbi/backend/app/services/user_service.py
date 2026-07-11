"""UserService — 用户 CRUD + 启用禁用"""
import logging
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.core.exceptions import NotFoundException, ValidationException
from app.models.user import User, UserRole
from app.schemas.user import UserCreate, UserUpdate

logger = logging.getLogger(__name__)


class UserService:
    """用户服务"""

    @staticmethod
    async def list_users(db: AsyncSession, page: int = 1, page_size: int = 20, role: Optional[UserRole] = None) -> dict:
        """用户列表（分页）"""
        query = select(User).order_by(User.created_at.desc())
        count_query = select(func.count()).select_from(User)

        if role:
            query = query.where(User.role == role)
            count_query = count_query.where(User.role == role)

        total_result = await db.execute(count_query)
        total = total_result.scalar()

        result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
        users = result.scalars().all()

        return {
            "items": [_user_to_dict(u) for u in users],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    @staticmethod
    async def create_user(data: UserCreate, db: AsyncSession) -> dict:
        """创建用户"""
        # 检查用户名是否已存在
        existing = await db.execute(select(User).where(User.username == data.username))
        if existing.scalar_one_or_none():
            raise ValidationException(f"用户名 {data.username} 已存在")

        user = User(
            username=data.username,
            password_hash=hash_password(data.password),
            full_name=data.full_name,
            role=data.role,
            is_active=True,
        )
        db.add(user)
        await db.flush()
        logger.info("创建用户: %s (%s)", user.username, user.role)
        return _user_to_dict(user)

    @staticmethod
    async def update_user(user_id: str, data: UserUpdate, db: AsyncSession) -> dict:
        """更新用户"""
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")

        if data.full_name is not None:
            user.full_name = data.full_name
        if data.role is not None:
            user.role = data.role
        if data.is_active is not None:
            user.is_active = data.is_active

        await db.flush()
        return _user_to_dict(user)

    @staticmethod
    async def reset_password(user_id: str, new_password: str, db: AsyncSession) -> None:
        """重置密码"""
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")

        user.password_hash = hash_password(new_password)
        await db.flush()
        logger.info("重置密码: %s", user.username)

    @staticmethod
    async def get_user_by_id(user_id: str, db: AsyncSession) -> Optional[User]:
        """根据ID获取用户"""
        result = await db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()


def _user_to_dict(user: User) -> dict:
    """User 对象转字典"""
    return {
        "id": str(user.id),
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role.value if user.role else "technician",
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "updated_at": user.updated_at.isoformat() if user.updated_at else None,
    }
