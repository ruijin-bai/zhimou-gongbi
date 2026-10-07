"""事务性站内消息：投递行就是可读消息，回执不代表已读。"""
import json
import uuid
from contextlib import asynccontextmanager
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError, OperationalError
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.warning import OutboxDelivery, OutboxStatus


@asynccontextmanager
async def mutation_savepoint(db):
    """并发输家明确返回冲突；只回滚保存点，不撤销外层已完成项。"""
    try:
        async with db.begin_nested():
            yield
    except OperationalError as exc:
        # SQLite 没有行锁，读事务升级写事务时可能立即 SQLITE_BUSY。
        # PG 用 FOR UPDATE / version CAS，其他数据库错误保留原异常。
        if db.get_bind().dialect.name == "sqlite" and "database is locked" in str(exc.orig).lower():
            raise ConflictException("记录正在被其他人处理，请刷新后重试") from exc
        raise


async def project_user(db, project_id, user_id):
    """责任人及操作人必须存在、启用并具有项目范围；管理员沿既有全局范围。"""
    try:
        uid = str(uuid.UUID(str(user_id)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationException("用户标识不合法")
    user = await db.get(User, uid)
    if user is None or not user.is_active:
        raise ValidationException("用户不存在或已停用")
    if user.role != UserRole.admin:
        linked = await db.scalar(select(UserProjectLink.user_id).where(
            UserProjectLink.user_id == uid, UserProjectLink.project_id == project_id,
        ))
        if linked is None:
            raise ForbiddenException("用户不属于该项目")
    return user


async def enqueue(db, *, project_id, event_key, recipient_ref, payload, warning_id=None, channel="in_app", deliver_in_app=False):
    if not recipient_ref:
        return None
    recipient = str(recipient_ref)
    if channel == "in_app":
        await project_user(db, project_id, recipient)
    # Optional preferences affect only new in-app notifications, never mandatory tasks.
    category = payload.get("preference_category")
    if channel == "in_app" and category in {"result", "comments", "likes"}:
        from app.models.mobile_membership import MobilePreference
        preference = await db.get(MobilePreference, (recipient, str(project_id)))
        enabled = getattr(preference, category) if preference else category != "likes"
        if not enabled:
            return None
    conditions = (
        OutboxDelivery.event_key == event_key, OutboxDelivery.channel == channel,
        OutboxDelivery.recipient_ref == recipient,
    )
    existing = await db.scalar(select(OutboxDelivery).where(*conditions))
    if existing is not None:
        if deliver_in_app and channel == "in_app" and existing.status != OutboxStatus.delivered:
            existing.status = OutboxStatus.delivered
            existing.delivered_at = utcnow_naive()
            existing.receipt = f"in_app:{existing.id}"
            await db.flush()
        return existing
    row = OutboxDelivery(
        project_id=project_id, warning_id=warning_id, event_key=event_key, channel=channel,
        recipient_ref=recipient, payload=json.dumps(payload, ensure_ascii=False, default=str),
        status=OutboxStatus.pending, attempt=0, next_attempt_at=utcnow_naive(),
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
            # 站内投递就是同事务持久化可读消息；无需外部调度器，也不冒称用户已读。
            if deliver_in_app and channel == "in_app":
                row.status = OutboxStatus.delivered
                row.delivered_at = utcnow_naive()
                row.receipt = f"in_app:{row.id}"
                await db.flush()
    except IntegrityError:
        existing = await db.scalar(select(OutboxDelivery).where(*conditions))
        if existing is None:
            raise
        return existing
    if channel == "in_app" and warning_id:
        from app.services.project_warning_delivery_service import mirror_warning
        await mirror_warning(db, row)
    return row


def to_dict(row):
    return {
        "id": str(row.id), "project_id": str(row.project_id),
        "warning_id": str(row.warning_id) if row.warning_id else None,
        "payload": json.loads(row.payload or "{}"),
        "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
        "read_at": row.read_at.isoformat() if row.read_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def list_personal(db, *, project_id, user_id, unread_only=False, page=1, page_size=30):
    await project_user(db, project_id, user_id)
    conditions = [
        OutboxDelivery.project_id == project_id, OutboxDelivery.channel == "in_app",
        OutboxDelivery.recipient_ref == str(user_id), OutboxDelivery.status == OutboxStatus.delivered,
    ]
    unread = await db.scalar(select(func.count()).select_from(OutboxDelivery).where(
        *conditions, OutboxDelivery.read_at.is_(None),
    ))
    if unread_only:
        conditions.append(OutboxDelivery.read_at.is_(None))
    total = await db.scalar(select(func.count()).select_from(OutboxDelivery).where(*conditions))
    rows = (await db.execute(select(OutboxDelivery).where(*conditions)
        .order_by(OutboxDelivery.created_at.desc(), OutboxDelivery.id)
        .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return {"items": [to_dict(row) for row in rows], "total": total or 0,
            "unread": unread or 0, "page": page, "page_size": page_size}


async def mark_read(db, *, delivery_id, project_id, user_id):
    await project_user(db, project_id, user_id)
    async with mutation_savepoint(db):
        row = await db.scalar(select(OutboxDelivery).where(OutboxDelivery.id == delivery_id)
            .with_for_update().execution_options(populate_existing=True))
        if row is None:
            raise NotFoundException("通知不存在")
        if str(row.project_id) != str(project_id) or row.recipient_ref != str(user_id):
            raise ForbiddenException("只能标记本人当前项目的通知")
        if row.channel != "in_app" or row.status != OutboxStatus.delivered:
            raise ValidationException("通知尚未投递到站内收件箱")
        if row.read_at is None:
            row.read_at = utcnow_naive()
            await db.flush()
        return to_dict(row)
