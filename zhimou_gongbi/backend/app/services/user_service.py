"""UserService — 用户 CRUD + 启用禁用 + 项目归属"""
import logging
from typing import List, Optional

from sqlalchemy import select, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import hash_password
from app.core.exceptions import NotFoundException, ValidationException
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.schemas.user import UserCreate, UserUpdate

logger = logging.getLogger(__name__)


class UserService:
    """用户服务"""

    @staticmethod
    async def list_users(
        db: AsyncSession,
        page: int = 1,
        page_size: int = 20,
        role: Optional[UserRole] = None,
        project_id: Optional[str] = None,
    ) -> dict:
        """用户列表（分页）；支持按角色与归属项目过滤（admin 成员管理用）。"""
        query = select(User).options(selectinload(User.project_links)).order_by(User.created_at.desc())
        count_query = select(func.count()).select_from(User)

        if role:
            query = query.where(User.role == role)
            count_query = count_query.where(User.role == role)
        if project_id:
            query = query.where(
                User.id.in_(
                    select(UserProjectLink.user_id).where(UserProjectLink.project_id == project_id)
                )
            )
            count_query = count_query.where(
                User.id.in_(
                    select(UserProjectLink.user_id).where(UserProjectLink.project_id == project_id)
                )
            )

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

        # 解析 project_ids：兼容旧 project_id 单值
        project_ids = _resolve_project_ids(data.project_ids, data.project_id)

        user = User(
            username=data.username,
            password_hash=hash_password(data.password),
            full_name=data.full_name,
            role=data.role,
            is_active=True,
            project_id=_to_uuid_str(project_ids[0]) if project_ids else None,
        )
        db.add(user)
        await db.flush()

        # 写入多项目关联
        if project_ids:
            for pid in project_ids:
                link = UserProjectLink(user_id=user.id, project_id=_to_uuid_str(pid))
                db.add(link)
            await db.flush()
            # 预加载 project_links 关系，避免后续 _user_to_dict 触发 lazy load
            await db.refresh(user, ["project_links"])

        logger.info("创建用户: %s (%s), projects=%s", user.username, user.role, project_ids)
        return _user_to_dict(user, project_ids=project_ids)

    @staticmethod
    async def update_user(user_id: str, data: UserUpdate, db: AsyncSession) -> dict:
        """更新用户（含 project_id / project_ids 归属）"""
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

        # 项目归属：project_ids 优先；仅 project_id（旧兼容）转为单元素数组
        if data.project_ids is not None or data.project_id is not None:
            # 归一化最终要写入的项目 id 列表
            if data.project_ids is not None:
                target_pids = [pid for pid in data.project_ids if pid]
            else:
                target_pids = [data.project_id] if data.project_id else []

            # 全量替换：先删后插。
            # 关键修复：必须使用 ORM delete()，让 user_id 经 StrSafeUUID.bind_processor
            # 正确转为与存储一致的 hex 字符串。原实现用裸 text() 传入 str(user.id)
            # （带连字符的规范 UUID），而 SQLite 字符型存储下该列实际以 32 位 hex 存储，
            # 导致 DELETE 永远无法命中已存在的关联记录——后续再次写入一个已分配的项目
            # 即触发 UNIQUE/PRIMARY KEY 冲突（HTTP 500）。多项目分配极易包含已分配项目，
            # 因此表现为「单项目正常、多项目报错」。
            await db.execute(
                delete(UserProjectLink).where(UserProjectLink.user_id == user.id)
            )
            for pid in target_pids:
                link = UserProjectLink(user_id=user.id, project_id=_to_uuid_str(pid))
                db.add(link)
            # 同步 user.project_id（向后兼容）
            user.project_id = _to_uuid_str(target_pids[0]) if target_pids else None

        await db.flush()

        # 预加载 project_links 关系（避免后续 _user_to_dict 触发 lazy load）
        if data.project_ids is not None or data.project_id is not None:
            await db.refresh(user, ["project_links"])

        return _user_to_dict(user, project_ids=data.project_ids)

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
    async def delete_user(user_id: str, db: AsyncSession) -> None:
        """删除用户（外键 CASCADE 自动清理关联记录）"""
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            raise NotFoundException("用户不存在")
        username = user.username
        await db.delete(user)
        await db.flush()
        logger.info("删除用户: %s", username)

    @staticmethod
    async def get_user_by_id(user_id: str, db: AsyncSession) -> Optional[User]:
        """根据ID获取用户"""
        result = await db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()


def _to_uuid_str(value) -> Optional[str]:
    """将任意可转 UUID 的值规范为字符串；None/空串返回 None。"""
    if value is None or value == "":
        return None
    try:
        import uuid
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return str(value)


def _resolve_project_ids(
    project_ids: Optional[List[str]],
    project_id: Optional[str],
) -> List[str]:
    """解析最终 project_ids：project_ids 优先；仅传 project_id（旧兼容）转单元素数组。"""
    if project_ids is not None:
        return [pid for pid in project_ids if pid]
    if project_id is not None and project_id != "":
        return [project_id]
    return []


def _user_to_dict(user: User, project_ids: Optional[List[str]] = None) -> dict:
    """User 对象转字典（project_ids 显式传入避免 async lazy load）"""
    if project_ids is None:
        # 回退：尝试安全访问关系（如果已通过 selectinload 预加载则 OK）
        try:
            project_ids = [str(link.project_id) for link in user.project_links] if user.project_links else []
        except Exception:
            project_ids = []
    return {
        "id": str(user.id),
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role.value if user.role else "technician",
        "workbench_role": user.workbench_role,
        "is_active": user.is_active,
        "project_id": str(user.project_id) if user.project_id else None,
        "project_ids": project_ids,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "updated_at": user.updated_at.isoformat() if user.updated_at else None,
    }
