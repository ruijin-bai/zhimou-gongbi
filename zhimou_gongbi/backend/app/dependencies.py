"""FastAPI 依赖注入 — get_db / get_current_user"""
import uuid
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.core.security import verify_access_token
from app.core.exceptions import UnauthorizedException
from app.models.user import User


async def get_db() -> AsyncSession:
    """获取数据库会话"""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_current_user(
    authorization: str = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """从 JWT Token 解析当前用户"""
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedException("缺少认证Token")

    token = authorization.split(" ")[1]
    payload = verify_access_token(token)
    if not payload:
        raise UnauthorizedException("Token无效或已过期")

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise UnauthorizedException("Token无效")

    # 将字符串ID转换为UUID对象（SQLAlchemy UUID类型要求）
    try:
        user_id = uuid.UUID(user_id_str)
    except (ValueError, AttributeError):
        raise UnauthorizedException("Token无效")

    # 查询用户
    from sqlalchemy import select
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise UnauthorizedException("用户不存在")

    if not user.is_active:
        raise UnauthorizedException("用户已被禁用")

    return user
