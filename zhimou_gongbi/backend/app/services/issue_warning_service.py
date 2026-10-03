"""预警登记到 Issue 后，Issue 是唯一状态权威；关联只追加审计。"""
import json
from sqlalchemy import select, update
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.time_utils import utcnow_naive
from app.core.ids import normalize_uuid
from app.models.issue import Issue, IssueStatus
from app.models.warning import Warning, WarningEvent, WarningStatus
from app.services.notification_service import project_user, mutation_savepoint


async def _validate_warning_evidence(db, warning):
    from app.services.issue_service import _resource
    from app.models.image import SiteImage
    from app.models.daily_log import DailyLog
    from app.models.workpoint import Workpoint
    from app.models.fact_ledger import WorkTask
    try:
        refs = json.loads(warning.evidence_refs or "{}")
    except (TypeError, ValueError):
        raise ValidationException("预警证据引用无法解析")
    if not isinstance(refs, dict):
        raise ValidationException("预警证据引用必须为结构化对象")
    for singular, plural, model, label in (
        ("image_id", "image_ids", SiteImage, "预警影像"),
        ("daily_log_id", "daily_log_ids", DailyLog, "预警日报"),
        ("workpoint_id", "workpoint_ids", Workpoint, "预警分项"),
        ("work_task_id", "work_task_ids", WorkTask, "预警施工任务"),
    ):
        values = refs.get(plural) or []
        if not isinstance(values, list):
            raise ValidationException("预警证据引用列表不合法")
        for ident in ([refs[singular]] if refs.get(singular) else []) + values:
            await _resource(db, model, ident, warning.project_id, label)
    if refs.get("p6_task_id"):
        from app.models.p6 import P6Task
        task = await _resource(db, P6Task, refs["p6_task_id"], warning.project_id, "预警计划作业")
        import_id = refs.get("import_id") or warning.plan_version
        if import_id and normalize_uuid(task.import_id) != normalize_uuid(import_id):
            raise ForbiddenException("预警作业不属于该计划批次")

_ISSUE_STATUS = {
    IssueStatus.open: WarningStatus.acknowledged,
    IssueStatus.dispatched: WarningStatus.in_progress,
    IssueStatus.rectifying: WarningStatus.in_progress,
    IssueStatus.resolved: WarningStatus.pending_review,
    IssueStatus.closed: WarningStatus.closed,
    IssueStatus.voided: WarningStatus.dismissed,
}


async def _sync(db, *, warning, issue, actor, action, reason=None):
    old_status = warning.status.value
    version = int(warning.version)
    target = _ISSUE_STATUS[IssueStatus(issue.status)]
    values = {"status": target, "round": issue.round, "version": version + 1,
        "owner_id": issue.owner_id, "owner_name": None,
        "due_date": None, "updated_at": utcnow_naive(), "closed_by": issue.reviewed_by,
        "closed_at": issue.resolved_at, "close_note": issue.review_note}
    if issue.owner_id:
        owner = await project_user(db, issue.project_id, issue.owner_id)
        values["owner_name"] = owner.full_name
    if issue.deadline:
        from datetime import datetime, time
        values["due_date"] = datetime.combine(issue.deadline, time.max)
    if issue.status == IssueStatus.dispatched:
        values.update(acknowledged_by=actor.id, acknowledged_at=utcnow_naive())
    cas = await db.execute(update(Warning).where(Warning.id == warning.id,
        Warning.version == version).values(**values).execution_options(synchronize_session=False))
    if cas.rowcount != 1:
        raise ConflictException("关联预警已变化，请刷新后重试")
    await db.refresh(warning)
    db.add(WarningEvent(warning_id=warning.id, round=issue.round, action=f"issue:{action}"[:32],
        from_status=old_status, to_status=target.value, actor_id=actor.id, actor_name=actor.full_name,
        note=json.dumps({"issue_id": str(issue.id), "issue_version": issue.version,
            "warning_version": warning.version, "reason": reason,
            "discovery_image_id": str(issue.discovery_image_id) if issue.discovery_image_id else None,
            "rectification_image_id": str(issue.rectification_image_id) if issue.rectification_image_id else None,
            "review_image_id": str(issue.review_image_id) if issue.review_image_id else None,
            "review_submitted_by": str(issue.review_submitted_by) if issue.review_submitted_by else None,
        }, ensure_ascii=False)))


async def sync_linked_warnings(db, *, issue, actor, action, reason=None):
    # 锁顺序固定为 Issue -> Warning；调用方已锁 Issue。
    rows = (await db.execute(select(Warning).where(Warning.linked_issue_id == issue.id)
        .order_by(Warning.id).with_for_update().execution_options(populate_existing=True))).scalars().all()
    for warning in rows:
        if normalize_uuid(warning.project_id) != normalize_uuid(issue.project_id):
            raise ForbiddenException("关联预警项目异常，未执行状态同步")
        await _sync(db, warning=warning, issue=issue, actor=actor, action=action, reason=reason)
    return [str(row.id) for row in rows]


async def link_warning_issue(db, *, warning_id, actor_id, expected_version, issue_id=None, create_issue=None):
    from app.services.issue_service import IssueService, _issue_to_dict, _uuid, _validate_context
    async with mutation_savepoint(db):
        # 已存在 Issue 时先锁 Issue，避免与 Issue 状态同步的锁顺序相反。
        issue = None
        if issue_id:
            issue = await db.scalar(select(Issue).where(Issue.id == _uuid(issue_id, "问题"))
                .with_for_update().execution_options(populate_existing=True))
            if issue is None:
                raise NotFoundException("问题不存在")
        warning = await db.scalar(select(Warning).where(Warning.id == _uuid(warning_id, "预警"))
            .with_for_update().execution_options(populate_existing=True))
        if warning is None:
            raise NotFoundException("预警不存在")
        actor = await project_user(db, warning.project_id, actor_id)
        from app.core.permissions import check_permission
        from app.core.permission_codes import Permissions
        if not check_permission(actor.role, Permissions.ISSUES_DISCOVER):
            raise ForbiddenException("登记或关联问题需要发现权限")
        if warning.linked_issue_id:
            if issue_id and normalize_uuid(warning.linked_issue_id) != normalize_uuid(issue_id):
                raise ConflictException("该预警已关联其他问题，不能覆盖关联")
            existing = await db.get(Issue, warning.linked_issue_id)
            if existing is None or normalize_uuid(existing.project_id) != normalize_uuid(warning.project_id):
                raise ConflictException("已有问题关联异常")
            return {"warning_id": str(warning.id), "warning_version": warning.version,
                    "issue": _issue_to_dict(existing), "created": False}
        if int(warning.version) != expected_version:
            raise ConflictException("预警版本已变化，请刷新后重试")
        await _validate_warning_evidence(db, warning)
        created = False
        if issue is None:
            if create_issue is None:
                raise ValidationException("请选择问题或填写新问题")
            if normalize_uuid(create_issue.project_id) != normalize_uuid(warning.project_id):
                raise ForbiddenException("新问题不属于预警项目")
            # 每个预警先锁定再创建；不使用宽泛标题去重把不同部位问题混在一起。
            data = await IssueService.create_issue(create_issue, actor_id, db, deduplicate=False, notify=False)
            issue = await db.get(Issue, data["id"])
            created = True
        if normalize_uuid(issue.project_id) != normalize_uuid(warning.project_id):
            raise ForbiddenException("问题与预警不属于同一项目")
        if issue.status in {IssueStatus.closed, IssueStatus.voided}:
            raise ConflictException("已销项或作废的问题不能接收新预警，请先明确重开或另行登记")
        await _validate_context(db, issue.project_id, {name: getattr(issue, name) for name in (
            "workpoint_id", "work_task_id", "daily_log_id", "owner_id", "discovery_image_id",
            "rectification_image_id", "review_image_id",
        )})
        cas = await db.execute(update(Warning).where(Warning.id == warning.id,
            Warning.version == expected_version, Warning.linked_issue_id.is_(None))
            .values(linked_issue_id=issue.id).execution_options(synchronize_session=False))
        if cas.rowcount != 1:
            raise ConflictException("预警关联已被其他人处理")
        await db.refresh(warning)
        await _sync(db, warning=warning, issue=issue, actor=actor, action="link")
        from app.services.notification_service import enqueue
        await enqueue(db, project_id=warning.project_id,
            event_key=f"warning:{warning.id}:link:{warning.version}", recipient_ref=issue.owner_id, deliver_in_app=True,
            warning_id=warning.id, payload={"issue_id": str(issue.id), "warning_id": str(warning.id),
                "title": issue.title, "action": "link", "status": issue.status.value,
                "round": issue.round, "version": issue.version, "route": f"/issues?focus={issue.id}"})
        await db.flush()
        return {"warning_id": str(warning.id), "warning_version": warning.version,
                "issue": _issue_to_dict(issue), "created": created}
