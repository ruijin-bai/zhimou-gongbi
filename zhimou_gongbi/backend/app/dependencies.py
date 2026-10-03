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


async def _verify_token_and_get_user(token: str, db: AsyncSession) -> User:
    """校验 JWT token 并返回用户（供多个认证入口复用）"""
    payload = verify_access_token(token)
    if not payload:
        raise UnauthorizedException("Token无效或已过期")

    user_id_str = payload.get("sub")
    if not user_id_str:
        raise UnauthorizedException("Token无效")

    try:
        user_id = uuid.UUID(user_id_str)
    except (ValueError, AttributeError):
        raise UnauthorizedException("Token无效")

    from sqlalchemy import select
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise UnauthorizedException("用户不存在")

    if not user.is_active:
        raise UnauthorizedException("用户已被禁用")

    return user


async def get_current_user(
    authorization: str = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """从 Authorization Header 解析当前用户（JWT Bearer）"""
    if not authorization or not authorization.startswith("Bearer "):
        raise UnauthorizedException("缺少认证Token")
    return await _verify_token_and_get_user(authorization.split(" ")[1], db)


async def get_current_user_flexible(
    authorization: str = Header(None),
    db: AsyncSession = Depends(get_db),
) -> User:
    """认证：仅接受 Authorization: Bearer <token> 头。

    【安全】已移除 ?t=<token> 查询参数回退，避免 token 经 URL 泄露
    （出现在 access log / Referer / 浏览器历史）。前端静态资源（图片/视频）
    请改用 fetch + Authorization 头 + Blob 方式获取。
    """
    if authorization and authorization.startswith("Bearer "):
        return await _verify_token_and_get_user(authorization.split(" ")[1], db)
    raise UnauthorizedException("缺少认证Token")
