"""Project warning gateway: transactional fan-out, complete queue and audited requeue."""
import json
import uuid
from sqlalchemy import func, select, update
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.ids import normalize_uuid
from app.core.time_utils import utcnow_naive
from app.models.warning import OutboxDelivery, OutboxStatus, Warning, WarningEvent
from app.services.notification_service import mutation_savepoint, project_user


def configured_registry():
    from app.config import settings
    from app.services.webhook_delivery import parse_targets
    return parse_targets(settings.OUTBOX_WEBHOOK_TARGETS_JSON, enabled=settings.OUTBOX_WEBHOOK_ENABLED)


async def mirror_warning(db, row):
    """Fan out new warning events only; configuration changes do not resend old rows."""
    if row.channel != "in_app" or not row.warning_id or not row.project_id:
        return
    targets = configured_registry().targets_for(str(row.project_id))
    if not targets:
        return
    warning = await db.get(Warning, str(row.warning_id))
    if warning is None or normalize_uuid(warning.project_id) != normalize_uuid(row.project_id):
        raise ForbiddenException("通知与预警不属于同一项目")
    original = json.loads(row.payload or "{}")
    payload = {
        "title": warning.title, "action": original.get("action"),
        "rule_code": warning.rule_code, "severity": warning.severity.value,
        "subject_type": warning.subject_type, "subject_id": warning.subject_id,
        "subject_label": warning.subject_label, "plan_version": warning.plan_version,
        "as_of": warning.as_of.isoformat() if warning.as_of else None,
        "fact_cutoff": warning.fact_cutoff.isoformat() if warning.fact_cutoff else None,
        "evidence_sufficient": warning.evidence_sufficient, "warning_version": warning.version,
        "due_date": warning.due_date.isoformat() if warning.due_date else None,
    }
    from app.services.notification_service import enqueue
    for target in targets:
        await enqueue(db, project_id=row.project_id, warning_id=row.warning_id,
            event_key=row.event_key, channel="webhook", recipient_ref=target.recipient_ref,
            payload=payload, deliver_in_app=False)


async def deliver_configured_webhook(db, row):
    from app.models.project import Project
    from app.services.webhook_delivery import deliver_webhook, PublicDeliveryError
    project = await db.get(Project, normalize_uuid(row.project_id))
    warning = await db.get(Warning, normalize_uuid(row.warning_id))
    if (project is None or not project.is_active or warning is None
            or normalize_uuid(warning.project_id) != normalize_uuid(row.project_id)):
        raise PublicDeliveryError()
    return await deliver_webhook(row, configured_registry())


async def queue_snapshot(db, project_id):
    rows = (await db.execute(select(OutboxDelivery).where(OutboxDelivery.project_id == project_id)
        .order_by(OutboxDelivery.created_at.desc(), OutboxDelivery.id).limit(100))).scalars().all()
    grouped = (await db.execute(select(OutboxDelivery.status, func.count())
        .where(OutboxDelivery.project_id == project_id).group_by(OutboxDelivery.status))).all()
    counts = {"pending": 0, "delivered": 0, "failed": 0, "retrying": 0}
    for status, count in grouped:
        counts[status.value if hasattr(status, "value") else status] = int(count)
    counts["retrying"] = int(await db.scalar(select(func.count()).select_from(OutboxDelivery).where(
        OutboxDelivery.project_id == project_id, OutboxDelivery.status == OutboxStatus.pending,
        OutboxDelivery.attempt > 0)) or 0)
    from app.config import settings
    return {
        "items": [{"id": str(row.id), "warning_id": str(row.warning_id) if row.warning_id else None,
            "channel": row.channel, "recipient_ref": row.recipient_ref,
            "status": row.status.value, "attempt": row.attempt,
            "next_attempt_at": row.next_attempt_at.isoformat() if row.next_attempt_at else None,
            "receipt": row.receipt, "last_error": row.last_error,
            "created_at": row.created_at.isoformat()} for row in rows],
        "pending": counts["pending"], "counts": counts,
        "total": sum(counts[name] for name in ("pending", "delivered", "failed")),
        "channels": [configured_registry().public_status(project_id)],
        "scheduler_enabled": settings.OUTBOX_DISPATCH_ENABLED, "items_limit": 100,
    }


async def requeue_failed(db, *, project_id, delivery_id, actor_id, expected_attempt, note):
    """CAS a failed delivery; preserve cumulative attempts and never send here."""
    if type(expected_attempt) is not int or expected_attempt < 0:
        raise ValidationException("尝试次数不合法")
    if not isinstance(note, str) or not note.strip() or len(note.strip()) > 500:
        raise ValidationException("请填写1–500字的重新排队原因")
    try:
        delivery_id = str(uuid.UUID(str(delivery_id)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationException("投递记录标识不合法") from None
    async with mutation_savepoint(db):
        row = await db.scalar(select(OutboxDelivery).where(OutboxDelivery.id == delivery_id)
            .with_for_update().execution_options(populate_existing=True))
        if row is None:
            raise NotFoundException("投递记录不存在")
        if normalize_uuid(row.project_id) != normalize_uuid(project_id):
            raise ForbiddenException("投递记录不属于当前项目")
        actor = await project_user(db, project_id, actor_id)
        from app.core.permissions import check_permission
        from app.core.permission_codes import Permissions
        if not check_permission(actor.role, Permissions.P6_MANAGE):
            raise ForbiddenException("重新排队需要预警管理权限")
        if not row.warning_id:
            raise ValidationException("该通知未关联预警，不能在预警页重新排队")
        warning = await db.get(Warning, str(row.warning_id))
        if warning is None or normalize_uuid(warning.project_id) != normalize_uuid(project_id):
            raise ForbiddenException("通知关联的预警不属于当前项目")
        if row.status != OutboxStatus.failed or row.attempt != expected_attempt:
            raise ConflictException("投递状态或尝试次数已变化，请刷新后重新核对")
        changed = await db.execute(update(OutboxDelivery).where(OutboxDelivery.id == row.id,
            OutboxDelivery.status == OutboxStatus.failed, OutboxDelivery.attempt == expected_attempt)
            .values(status=OutboxStatus.pending, next_attempt_at=utcnow_naive())
            .execution_options(synchronize_session=False))
        if changed.rowcount != 1:
            raise ConflictException("投递已被其他人处理，请刷新后重新核对")
        db.add(WarningEvent(warning_id=warning.id, round=warning.round,
            action="notification_retry", actor_id=actor.id, actor_name=actor.full_name,
            from_status=warning.status.value, to_status=warning.status.value,
            note=json.dumps({"delivery_id": str(row.id), "channel": row.channel,
                "attempt": expected_attempt, "reason": note.strip()}, ensure_ascii=False)))
        await db.flush()
        return {"id": str(row.id), "status": "pending", "attempt": expected_attempt, "sent": False}
