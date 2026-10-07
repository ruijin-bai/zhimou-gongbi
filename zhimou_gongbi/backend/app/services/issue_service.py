"""IssueService — 现场问题闭环管理（发现/派发/整改/销项）"""
import logging
import json
import uuid
from datetime import datetime, timezone, date
from typing import List, Optional

from sqlalchemy import select, func, update, delete, exists
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundException, ValidationException, ConflictException, ForbiddenException
from app.models.issue import Issue, IssueStatus
from app.models.daily_log import DailyLog
from app.models.image import SiteImage
from app.models.recognition import RecognitionResult
from app.schemas.issue import IssueCreate, IssueUpdate, IssueTransitionRequest
from app.models.operation_log import OperationLog
from app.models.workpoint import Workpoint
from app.models.project import Project
from app.models.fact_ledger import WorkTask
from app.core.permission_codes import Permissions
from app.core.permissions import check_permission
from app.services.notification_service import project_user, enqueue, mutation_savepoint
from app.core.time_utils import utcnow_naive
from app.core.ids import normalize_uuid

logger = logging.getLogger(__name__)

# 问题类别
ISSUE_CATEGORIES = ["质量", "安全", "进度", "资源", "其他"]
RISK_LEVELS = {"low", "medium", "high", "critical"}
_STATUS_TRANSITIONS = {
    IssueStatus.open: {IssueStatus.dispatched, IssueStatus.voided},
    IssueStatus.dispatched: {IssueStatus.rectifying, IssueStatus.voided},
    IssueStatus.rectifying: {IssueStatus.resolved, IssueStatus.voided},
    IssueStatus.resolved: {IssueStatus.closed, IssueStatus.rectifying, IssueStatus.voided},
    IssueStatus.closed: set(),
    IssueStatus.voided: set(),
}

_ACTIONS = {
    "dispatch": ({IssueStatus.open}, IssueStatus.dispatched, Permissions.ISSUES_DISPATCH),
    "start": ({IssueStatus.dispatched}, IssueStatus.rectifying, Permissions.ISSUES_RECTIFY),
    "submit_review": ({IssueStatus.rectifying}, IssueStatus.resolved, Permissions.ISSUES_RECTIFY),
    "close": ({IssueStatus.resolved}, IssueStatus.closed, Permissions.ISSUES_CLOSE),
    "return": ({IssueStatus.resolved}, IssueStatus.rectifying, Permissions.ISSUES_REVIEW),
    "reopen": ({IssueStatus.closed, IssueStatus.voided}, IssueStatus.rectifying, Permissions.ISSUES_REVIEW),
    "void": ({IssueStatus.open, IssueStatus.dispatched, IssueStatus.rectifying, IssueStatus.resolved}, IssueStatus.voided, Permissions.ISSUES_CLOSE),
}


def _uuid(value, label):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise ValidationException(f"{label}标识不合法")


async def _resource(db, model, ident, project_id, label):
    if not ident:
        return None
    row = await db.get(model, _uuid(ident, label))
    if row is None:
        raise ValidationException(f"{label}不存在")
    if normalize_uuid(row.project_id) != normalize_uuid(project_id):
        raise ForbiddenException(f"{label}不属于当前项目")
    return row


async def _validate_context(db, project_id, fields):
    wp = await _resource(db, Workpoint, fields.get("workpoint_id"), project_id, "分项")
    task = await _resource(db, WorkTask, fields.get("work_task_id"), project_id, "施工任务")
    if wp is not None and task is not None and normalize_uuid(task.workpoint_id) != normalize_uuid(wp.id):
        raise ValidationException("施工任务与分项不一致")
    await _resource(db, DailyLog, fields.get("daily_log_id"), project_id, "来源日报")
    for name in ("discovery_image_id", "rectification_image_id", "review_image_id"):
        image = await _resource(db, SiteImage, fields.get(name), project_id, "影像")
        # 未分项影像可由本次显式证据引用归入上下文；已绑定影像不能跨部位复用。
        if wp is not None and image is not None and image.workpoint_id and normalize_uuid(image.workpoint_id) != normalize_uuid(wp.id):
            raise ForbiddenException("影像与问题分项不一致")
    if fields.get("owner_id"):
        owner = await project_user(db, project_id, fields["owner_id"])
        if not check_permission(owner.role, Permissions.ISSUES_RECTIFY):
            raise ValidationException("整改责任人须具有本项目整改权限，资料员不能代为整改")


def _snapshot(issue):
    return {name: str(getattr(issue, name)) if getattr(issue, name) is not None else None for name in (
        "project_id", "workpoint_id", "work_task_id", "daily_log_id", "title", "category", "risk_level",
        "control_measures", "responsibility", "owner_id", "deadline", "status", "version", "round",
        "discovery_image_id", "rectification_image_id", "review_image_id", "rectification_note", "review_note",
        "review_submitted_by", "review_submitted_at", "reviewed_by", "reviewed_at", "resolved_at",
    )} | {"status": _status_value(issue.status)}


async def _record_change(db, issue, actor, action, before, reason=None, *, notify=True):
    after = _snapshot(issue)
    audit_action = f"status:{before['status']}->{after['status']}" if before and action not in {"create", "edit"} else action
    db.add(OperationLog(entity_type="issue", entity_id=issue.id, action=audit_action,
        operator_id=actor.id, remark=json.dumps({"round": issue.round, "version": issue.version,
        "action": action, "actor_name": actor.full_name, "reason": reason,
        "before": before, "after": after}, ensure_ascii=False)))
    # 导入置于函数内，避免 Issue / Warning 双向服务依赖。
    from app.services.issue_warning_service import sync_linked_warnings
    warning_ids = await sync_linked_warnings(db, issue=issue, actor=actor, action=action, reason=reason)
    if notify:
        await enqueue(db, project_id=issue.project_id, event_key=f"issue:{issue.id}:{issue.version}:{action}",
            recipient_ref=issue.owner_id, deliver_in_app=True, payload={"issue_id": str(issue.id), "warning_ids": warning_ids,
            "preference_category": "result" if action in {"close", "void"} else "mandatory",
            "title": issue.title, "action": action, "status": _status_value(issue.status), "round": issue.round,
            "version": issue.version, "reason": reason, "route": f"/issues?focus={issue.id}"})
    await db.flush()


def _status_value(s) -> str:
    """枚举成员/字符串统一取字符串值（str(枚举) 会带类名前缀，需 .value）"""
    return s.value if hasattr(s, "value") else str(s)


class IssueService:
    @staticmethod
    async def get_issue(issue_id: str, db: AsyncSession) -> dict:
        result = await db.execute(select(Issue).where(Issue.id == issue_id))
        issue = result.scalar_one_or_none()
        if not issue:
            raise NotFoundException("问题不存在")
        return _issue_to_dict(issue)

    @staticmethod
    async def list_issues(
        db: AsyncSession,
        project_id: Optional[str] = None,
        status: Optional[IssueStatus] = None,
        workpoint_id: Optional[str] = None,
    ) -> List[dict]:
        query = select(Issue).order_by(Issue.status, Issue.created_at.desc())
        if project_id:
            query = query.where(Issue.project_id == project_id)
        if status:
            query = query.where(Issue.status == status)
        if workpoint_id:
            query = query.where(Issue.workpoint_id == workpoint_id)
        result = await db.execute(query)
        return [_issue_to_dict(i) for i in result.scalars().all()]

    @staticmethod
    async def my_todo(
        db: AsyncSession, project_id: str, user, page: int = 1, page_size: int = 50
    ) -> dict:
        """「待我办」最小角色口径（白总 2026-09-23）。

        按**真实权限能力**定义，不伪造"分配给我的复核"：
        - 具备 issues:review（复核/销项权，如项目经理）→ 待我办 = 待复核（resolved）；
        - 仅具备 issues:rectify（整改权，如技术员）→ 待我办 = 需要整改（open/dispatched/rectifying）；
        - 两者皆无（如纯查看）→ 空集。
        已销项/作废永不进入。「仅我创建」不算待我办。
        数量与集合同源（同一查询构造），保证 count == 返回集大小。
        """
        from app.core.permissions import check_permission
        from app.core.permission_codes import Permissions

        if check_permission(user.role, Permissions.ISSUES_REVIEW):
            scope = "review"
            statuses = [IssueStatus.resolved]
            scope_note = "待复核（你的角色具备复核权）"
        elif check_permission(user.role, Permissions.ISSUES_RECTIFY):
            scope = "rectify"
            statuses = [IssueStatus.open, IssueStatus.dispatched, IssueStatus.rectifying]
            scope_note = "待整改（你的角色具备整改权）"
        else:
            return {"scope": "none", "scope_note": "当前角色无待办事项", "total": 0, "items": []}

        base = select(Issue).where(
            Issue.project_id == normalize_uuid(project_id),
            Issue.status.in_(statuses),
        )
        if scope == "rectify":
            base = base.where(Issue.owner_id == user.id)
            scope_note = "待整改（已指定你为责任人）"
        elif scope == "review":
            base = base.where((Issue.review_submitted_by.is_(None)) | (Issue.review_submitted_by != user.id))
        total = (await db.execute(
            select(func.count()).select_from(base.subquery())
        )).scalar() or 0
        rows = (await db.execute(
            base.order_by(Issue.deadline.is_(None), Issue.deadline.asc(), Issue.created_at.desc())
            .offset((page - 1) * page_size).limit(page_size)
        )).scalars().all()
        return {
            "scope": scope,
            "scope_note": scope_note,
            "total": total,
            "items": [_issue_to_dict(i) for i in rows],
        }

    @staticmethod
    async def get_stats(db: AsyncSession, project_id: Optional[str] = None) -> dict:
        """问题状态统计：待整改/整改中/待复查/已销项（供周报量化与看板）"""
        query = select(Issue.status, func.count()).group_by(Issue.status)
        if project_id:
            query = query.where(Issue.project_id == project_id)
        rows = (await db.execute(query)).all()
        counts = {_status_value(r[0]): r[1] for r in rows}
        overdue_query = select(func.count()).select_from(Issue).where(
            Issue.deadline < date.today(),
            Issue.status.notin_([IssueStatus.closed, IssueStatus.voided]),
        )
        if project_id:
            overdue_query = overdue_query.where(Issue.project_id == project_id)
        overdue = (await db.execute(overdue_query)).scalar() or 0
        return {
            "open": counts.get("open", 0),
            "rectifying": counts.get("rectifying", 0),
            "resolved": counts.get("resolved", 0),
            "closed": counts.get("closed", 0),
            "voided": counts.get("voided", 0),
            "dispatched": counts.get("dispatched", 0),
            "total": sum(counts.values()),
            "active": sum(counts.get(status, 0) for status in ("open", "dispatched", "rectifying", "resolved")),
            "overdue": overdue,
        }

    @staticmethod
    async def create_issue(data: IssueCreate, user_id: str, db: AsyncSession, *, deduplicate: bool = True, notify: bool = True) -> dict:
        async with mutation_savepoint(db):
            actor = await project_user(db, data.project_id, user_id)
            if await db.get(Project, _uuid(data.project_id, "项目")) is None:
                raise ValidationException("项目不存在")
            if not check_permission(actor.role, Permissions.ISSUES_DISCOVER):
                raise ForbiddenException("无问题发现权限")
            if not data.title.strip():
                raise ValidationException("问题描述不能为空")
            if data.risk_level not in RISK_LEVELS:
                raise ValidationException("风险等级不合法")
            fields = data.model_dump()
            await _validate_context(db, data.project_id, fields)
            if data.owner_id and normalize_uuid(data.owner_id) != normalize_uuid(actor.id) and not check_permission(actor.role, Permissions.ISSUES_DISPATCH):
                raise ForbiddenException("指定责任人需要派发权限")
            if deduplicate:
                existing = await db.scalar(select(Issue).where(
                    Issue.project_id == data.project_id, Issue.title == data.title.strip(),
                    Issue.workpoint_id == data.workpoint_id, Issue.work_task_id == data.work_task_id,
                    Issue.status.in_([IssueStatus.open, IssueStatus.dispatched, IssueStatus.rectifying, IssueStatus.resolved]),
                ).order_by(Issue.created_at).limit(1))
                if existing is not None:
                    return _issue_to_dict(existing)
            fields["title"] = data.title.strip()
            issue = Issue(**fields, created_by=actor.id, status=IssueStatus.open, version=1, round=1)
            db.add(issue)
            await db.flush()
            await _record_change(db, issue, actor, "create", None, notify=notify)
            return _issue_to_dict(issue)

    @staticmethod
    async def update_issue(issue_id: str, data: IssueUpdate, db: AsyncSession,
                           user_id: Optional[str] = None) -> dict:
        """旧 PATCH 也进入同一有界处理器，不能绕过版本、轮次或复查门槛。"""
        return await IssueService._change(issue_id, data, db, user_id=user_id)

    @staticmethod
    async def transition_issue(issue_id: str, data: IssueTransitionRequest, db: AsyncSession,
                               user_id: str) -> dict:
        updates = IssueUpdate(**data.model_dump(exclude={"action"}))
        action = {"approve_review": "close", "return_review": "return"}.get(data.action, data.action)
        return await IssueService._change(issue_id, updates, db, user_id=user_id, action=action)

    @staticmethod
    async def _change(issue_id, data, db, *, user_id, action=None, _decision_review_id=None):
        # 保存点内校验和写入；单项失败不会回滚调用者此前已完成的其他业务。
        async with mutation_savepoint(db):
            issue = await db.scalar(select(Issue).where(Issue.id == _uuid(issue_id, "问题"))
                .with_for_update().execution_options(populate_existing=True))
            if issue is None:
                raise NotFoundException("问题不存在")
            if not user_id:
                raise ValidationException("必须记录真实操作人，不能使用发现人补签")
            actor = await project_user(db, issue.project_id, user_id)
            current = IssueStatus(issue.status)
            version = int(issue.version)
            if data.expected_version is None:
                raise ValidationException("必须提交 expected_version，请刷新后重试")
            if data.expected_version != version:
                raise ConflictException("该问题已被其他人处理，请刷新最新版本", data={"version": version})
            if action is None and data.status is not None:
                action = {
                    IssueStatus.dispatched: "dispatch", IssueStatus.resolved: "submit_review",
                    IssueStatus.closed: "close", IssueStatus.voided: "void",
                    IssueStatus.rectifying: "return" if current == IssueStatus.resolved else "start",
                }.get(data.status)
                if action is None:
                    raise ValidationException("不允许的问题状态流转")
            if action is None:
                if current in {IssueStatus.closed, IssueStatus.voided}:
                    raise ValidationException("已销项或已作废的问题不可修改，闭环记录已固化")
                if current == IssueStatus.resolved:
                    raise ValidationException("问题已提交复查，必须由复核人退回后修改")
                if not check_permission(actor.role, Permissions.ISSUES_RECTIFY):
                    raise ForbiddenException("无整改权限")
                target = current
                action_name = "edit"
            else:
                sources, target, permission = _ACTIONS[action]
                if current not in sources:
                    raise ValidationException("不允许的问题状态流转")
                if not check_permission(actor.role, permission):
                    raise ForbiddenException(f"无权限：需要 {permission} 权限")
                action_name = action
            if action in {"start", "submit_review"} or action is None:
                if issue.owner_id and normalize_uuid(issue.owner_id) != normalize_uuid(actor.id) and not check_permission(actor.role, Permissions.ISSUES_MANAGE):
                    raise ForbiddenException("只能办理本人负责的问题")
            values = data.model_dump(exclude_unset=True, exclude={"status", "expected_version", "reason"})
            values = {k: v for k, v in values.items() if v is not None}
            # A measure decision freezes task/location/measure semantics. Public
            # transition/PATCH APIs cannot supply the private review credential.
            from app.models.measure_decision import MeasureDecision, MeasureDecisionReview
            decision = await db.scalar(select(MeasureDecision).where(MeasureDecision.issue_id == issue.id))
            if decision is not None:
                for name in ("work_task_id", "workpoint_id", "control_measures"):
                    if name in values and str(values[name]) != str(getattr(issue, name)):
                        raise ConflictException("已关联处置决定，不能改变原任务、工点或措施；请新增调整决定")
                if action in {"close", "return"}:
                    review = await db.get(MeasureDecisionReview, _decision_review_id) if _decision_review_id else None
                    expected_action = "approve_review" if action == "close" else "return_review"
                    if (review is None or normalize_uuid(review.decision_id) != normalize_uuid(decision.id)
                        or normalize_uuid(review.issue_id) != normalize_uuid(issue.id)
                        or normalize_uuid(review.project_id) != normalize_uuid(issue.project_id)
                        or normalize_uuid(review.created_by) != normalize_uuid(actor.id)
                        or review.context_sha256 != decision.context_sha256
                        or review.issue_version != version or review.issue_round != issue.round
                        or review.action != expected_action):
                        raise ConflictException("关联处置决定的事项必须通过本轮决定实施复查入口办理")
                    if (action == "close" and (values.get("review_note") != review.note
                        or normalize_uuid(values.get("review_image_id")) != normalize_uuid(review.review_image_id))
                        or action == "return" and data.reason != review.note):
                        raise ConflictException("决定复查凭证与本次事项处理不一致")
            if values.get("risk_level") is not None and values["risk_level"] not in RISK_LEVELS:
                raise ValidationException("风险等级不合法")
            if "title" in values:
                if not values["title"].strip():
                    raise ValidationException("问题描述不能为空")
                values["title"] = values["title"].strip()
            if "owner_id" in values and normalize_uuid(values["owner_id"]) != normalize_uuid(issue.owner_id):
                if not check_permission(actor.role, Permissions.ISSUES_DISPATCH):
                    raise ForbiddenException("变更责任人需要派发权限")
            # 待复查的整改上下文只能先退回，退回本身也不改证据或责任人。
            if current in {IssueStatus.resolved, IssueStatus.closed, IssueStatus.voided}:
                allowed = {"review_note", "review_image_id"} if action == "close" else set()
                for name, value in values.items():
                    if name not in allowed and str(value) != str(getattr(issue, name)):
                        raise ValidationException("复查上下文已固化，退回或重开后再修改")
            context = {name: values.get(name, getattr(issue, name, None)) for name in (
                "workpoint_id", "work_task_id", "daily_log_id", "owner_id", "discovery_image_id",
                "rectification_image_id", "review_image_id",
            )}
            await _validate_context(db, issue.project_id, context)
            reason = (data.reason or "").strip()
            if action in {"return", "reopen", "void"} and not reason:
                raise ValidationException("退回、重开或作废必须填写原因")
            if action == "dispatch" and not context["owner_id"]:
                raise ValidationException("派发前必须指定项目内责任人")
            if action == "submit_review":
                note = (values.get("rectification_note", issue.rectification_note) or "").strip()
                if not note or not context["rectification_image_id"] or not context["discovery_image_id"]:
                    raise ValidationException("提交复查前必须填写整改说明并上传发现、整改影像")
                values.update(rectification_note=note, review_submitted_by=actor.id,
                              review_submitted_at=utcnow_naive(), review_note=None, review_image_id=None,
                              reviewed_by=None, reviewed_at=None)
            if action in {"close", "return"}:
                if any(normalize_uuid(ident) == normalize_uuid(actor.id) for ident in (
                    issue.review_submitted_by, issue.owner_id,
                ) if ident):
                    raise ForbiddenException("同一责任人不得独立复查、关闭或退回自己的处置")
            if action == "close":
                if not issue.review_submitted_by or not issue.review_submitted_at:
                    raise ValidationException("本轮缺少真实提交复查人，旧记录不能补签销项；请退回重新提交")
                note = (values.get("review_note") or "").strip()
                if not note or not values.get("review_image_id"):
                    raise ValidationException("销项前必须填写复查结论并上传复查影像")
                if not context["discovery_image_id"] or not context["rectification_image_id"]:
                    raise ValidationException("本轮发现或整改影像不完整")
                values.update(review_note=note, reviewed_by=actor.id, reviewed_at=utcnow_naive(), resolved_at=utcnow_naive())
            if action in {"return", "reopen"}:
                values.update(round=int(issue.round) + 1, review_submitted_by=None, review_submitted_at=None,
                              reviewed_by=None, reviewed_at=None, resolved_at=None, review_note=None,
                              review_image_id=None, rectification_note=None, rectification_image_id=None)
            before = _snapshot(issue)
            values.update(status=target, version=version + 1, updated_at=utcnow_naive())
            cas = await db.execute(update(Issue).where(Issue.id == issue.id, Issue.version == version,
                Issue.status == current).values(**values).execution_options(synchronize_session=False))
            if cas.rowcount != 1:
                raise ConflictException("该问题已被其他人处理，请刷新后重试")
            await db.refresh(issue)
            await _record_change(db, issue, actor, action_name, before, reason or data.review_note or data.rectification_note)
            return _issue_to_dict(issue)

    @staticmethod
    async def history(issue_id: str, db: AsyncSession) -> list:
        await IssueService.get_issue(issue_id, db)
        rows = (await db.execute(select(OperationLog).where(OperationLog.entity_type == "issue",
            OperationLog.entity_id == issue_id).order_by(OperationLog.created_at, OperationLog.id))).scalars().all()
        result = []
        for row in rows:
            try:
                detail = json.loads(row.remark or "{}")
            except (ValueError, TypeError):
                detail = {"legacy_note": row.remark}
            if not isinstance(detail, dict):
                detail = {"legacy_note": row.remark}
            result.append({"id": str(row.id), "action": detail.get("action", row.action),
                "audit_action": row.action, "actor_id": str(row.operator_id),
                "created_at": row.created_at.isoformat(), "detail": detail,
                "legacy": not all(key in detail for key in ("action", "version", "round", "after"))})
        return result

    @staticmethod
    async def delete_issue(issue_id: str, db: AsyncSession) -> None:
        from app.models.warning import Warning
        async with mutation_savepoint(db):
            issue = await db.scalar(select(Issue).where(Issue.id == _uuid(issue_id, "问题"))
                .with_for_update().execution_options(populate_existing=True))
            if issue is None:
                raise NotFoundException("问题不存在")
            from app.models.measure_decision import MeasureDecision
            if await db.scalar(select(MeasureDecision.id).where(MeasureDecision.issue_id == issue.id)):
                raise ConflictException("关联处置决定的问题不能删除，请保留决定与责任轨迹")
            if issue.status != IssueStatus.open:
                raise ValidationException("该问题已进入整改/复核流程，删除会抹掉责任闭环与证据轨迹；如确无问题请作废（voided）处理")
            linked = exists(select(Warning.id).where(Warning.linked_issue_id == Issue.id))
            if await db.scalar(select(Warning.id).where(Warning.linked_issue_id == issue.id).limit(1)):
                raise ConflictException("关联预警的问题不能删除，请按问题台账作废并保留审计")
            result = await db.execute(delete(Issue).where(Issue.id == issue.id, Issue.status == IssueStatus.open,
                Issue.version == issue.version, ~linked).execution_options(synchronize_session=False))
            if result.rowcount != 1:
                raise ConflictException("问题状态或关联已变化，未执行删除")
            db.expunge(issue)

    @staticmethod
    async def auto_collect_from_logs(project_id: str, db: AsyncSession, user_id: str) -> dict:
        """从区间日报的 issues 文本自动归集问题（去重）到 Issue 实体，返回新增数"""
        logs = (await db.execute(
            select(DailyLog).where(
                DailyLog.project_id == project_id,
                DailyLog.issues.isnot(None),
                DailyLog.issues != "无",
                DailyLog.issues != "",
            )
        )).scalars().all()
        created = 0
        for log in logs:
            # 文本以 '；'/'；' 分隔多条问题
            for text in str(log.issues).replace("；", "；").split("；"):
                text = text.strip()
                if not text or text == "无":
                    continue
                try:
                    await IssueService.create_issue(
                        IssueCreate(
                            project_id=project_id,
                            workpoint_id=str(log.workpoint_id) if log.workpoint_id else None,
                            daily_log_id=str(log.id),
                            title=text[:200],
                        ),
                        user_id,
                        db,
                    )
                    created += 1
                except ValidationException:
                    continue
        await db.flush()
        return {"collected": created}

    @staticmethod
    async def create_from_recognition(image_id: str, user_id: str, db: AsyncSession) -> dict:
        """将 AI 识别出的现场问题转为可闭环问题，并保留来源影像。"""
        image = (await db.execute(select(SiteImage).where(SiteImage.id == image_id))).scalar_one_or_none()
        if not image:
            raise NotFoundException("影像不存在")
        recognition = (await db.execute(
            select(RecognitionResult).where(RecognitionResult.image_id == image.id)
        )).scalar_one_or_none()
        title = (recognition.issues or "") if recognition else ""
        if not title.strip() or title.strip() == "无":
            raise ValidationException("该影像未识别出可归集的现场问题")
        return await IssueService.create_issue(
            IssueCreate(
                project_id=str(image.project_id),
                workpoint_id=str(image.workpoint_id) if image.workpoint_id else None,
                title=title.strip()[:200],
                category="安全" if "安全" in title else "质量",
                discovery_image_id=str(image.id),
            ),
            user_id,
            db,
        )


def _issue_to_dict(i: Issue) -> dict:
    status = i.status.value if i.status else "open"
    overdue = bool(i.deadline and i.deadline < date.today() and status not in {"closed", "voided"})
    return {
        "id": str(i.id),
        "project_id": str(i.project_id),
        "workpoint_id": str(i.workpoint_id) if i.workpoint_id else None,
        "daily_log_id": str(i.daily_log_id) if i.daily_log_id else None,
        "title": i.title,
        "category": i.category,
        "risk_level": i.risk_level or "medium",
        "control_measures": i.control_measures,
        "responsibility": i.responsibility,
        "deadline": i.deadline.isoformat() if i.deadline else None,
        "status": status,
        "overdue": overdue,
        "created_by": str(i.created_by),
        "created_at": i.created_at.isoformat() if i.created_at else None,
        "updated_at": i.updated_at.isoformat() if i.updated_at else None,
        "resolved_at": i.resolved_at.isoformat() if i.resolved_at else None,
        "rectification_note": i.rectification_note,
        "review_note": i.review_note,
        "discovery_image_id": str(i.discovery_image_id) if i.discovery_image_id else None,
        "rectification_image_id": str(i.rectification_image_id) if i.rectification_image_id else None,
        "review_image_id": str(i.review_image_id) if i.review_image_id else None,
        "owner_id": str(i.owner_id) if i.owner_id else None,
        "work_task_id": str(i.work_task_id) if i.work_task_id else None,
        "version": i.version,
        "round": i.round,
        "review_submitted_by": str(i.review_submitted_by) if i.review_submitted_by else None,
        "review_submitted_at": i.review_submitted_at.isoformat() if i.review_submitted_at else None,
        "reviewed_by": str(i.reviewed_by) if i.reviewed_by else None,
        "reviewed_at": i.reviewed_at.isoformat() if i.reviewed_at else None,
    }
