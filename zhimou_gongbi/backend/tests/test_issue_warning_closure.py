"""M08 合成隔离验收：真实 ORM 证据、独立复查、单一权威与本人消息。"""
import asyncio
import json
import os
import uuid
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import Base
from app.core.exceptions import AppException, ConflictException, ForbiddenException, ValidationException
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import Workpoint
from app.models.image import SiteImage
from app.models.fact_ledger import WorkTask, SourceKind
from app.models.issue import Issue, IssueStatus
from app.models.operation_log import OperationLog
from app.models.warning import Warning, WarningEvent, WarningStatus, OutboxDelivery, OutboxStatus
from app.schemas.issue import IssueCreate, IssueUpdate, IssueTransitionRequest
from app.services.issue_service import IssueService
from app.services.issue_warning_service import link_warning_issue
from app.services.warning_service import WarningService
from app.services.notification_service import list_personal, mark_read


async def _base(db):
    suffix = uuid.uuid4().hex
    project = Project(name="M08 synthetic", code=f"M08-{suffix[:20]}")
    other = Project(name="M08 other synthetic", code=f"M08-O-{suffix[:18]}")
    admin = User(username=f"m08a-{suffix}", password_hash="synthetic", full_name="发现人", role=UserRole.admin)
    tech = User(username=f"m08t-{suffix}", password_hash="synthetic", full_name="整改人", role=UserRole.technician)
    reviewer = User(username=f"m08r-{suffix}", password_hash="synthetic", full_name="独立复查人", role=UserRole.project_manager)
    outsider = User(username=f"m08o-{suffix}", password_hash="synthetic", full_name="其他项目责任人", role=UserRole.technician)
    db.add_all([project, other, admin, tech, reviewer, outsider])
    await db.flush()
    db.add_all([UserProjectLink(user_id=tech.id, project_id=project.id),
        UserProjectLink(user_id=reviewer.id, project_id=project.id),
        UserProjectLink(user_id=outsider.id, project_id=other.id)])
    wp = Workpoint(project_id=project.id, name="合成施工部位")
    other_wp = Workpoint(project_id=other.id, name="另一项目合成部位")
    db.add_all([wp, other_wp])
    await db.flush()
    task = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="M08-SYNTHETIC",
        metric_code="quantity", unit="m", source_kind=SourceKind.synthetic, created_by=admin.id)
    db.add(task)
    images = [SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=user.id,
        file_path=f"synthetic://m08/{suffix}/{index}.png", source_kind="synthetic")
        for index, user in enumerate((admin, tech, reviewer, tech, reviewer))]
    wrong_image = SiteImage(project_id=other.id, workpoint_id=other_wp.id, uploaded_by=outsider.id,
        file_path=f"synthetic://m08/{suffix}/other.png", source_kind="synthetic")
    db.add_all(images + [wrong_image])
    await db.flush()
    ids = {"project": str(project.id), "other": str(other.id), "admin": str(admin.id),
        "tech": str(tech.id), "reviewer": str(reviewer.id), "outsider": str(outsider.id),
        "wp": str(wp.id), "task": str(task.id), "other_wp": str(other_wp.id),
        "images": [str(image.id) for image in images], "wrong_image": str(wrong_image.id)}
    await db.commit()
    return ids


def _run(case):
    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as db:
                ids = await _base(db)
                await case(db, ids)
        finally:
            await engine.dispose()
    asyncio.run(run())


async def _create(db, ids, **overrides):
    data = dict(project_id=ids["project"], workpoint_id=ids["wp"], work_task_id=ids["task"],
        title="M08 合成防护缺失", owner_id=ids["tech"], discovery_image_id=ids["images"][0])
    data.update(overrides)
    return await IssueService.create_issue(IssueCreate(**data), ids["admin"], db)


async def _action(db, ids, issue_id, action, actor=None, **fields):
    current = await IssueService.get_issue(issue_id, db)
    data = {"action": action, "expected_version": current["version"], **fields}
    return await IssueService.transition_issue(issue_id, IssueTransitionRequest(**data), db, actor or ids["admin"])


async def _ready(db, ids):
    issue = await _create(db, ids)
    iid = issue["id"]
    await _action(db, ids, iid, "dispatch")
    await _action(db, ids, iid, "start", actor=ids["tech"])
    issue = await _action(db, ids, iid, "submit_review", actor=ids["tech"],
        rectification_note="本轮整改完成", rectification_image_id=ids["images"][1])
    return issue


async def _warning(db, ids, **changes):
    fields = dict(project_id=ids["project"], rule_code="M08_SYNTHETIC", rule_version="1",
        subject_type="work_task", subject_id=ids["task"], title="M08 合成预警",
        dedup_key=f"m08:{uuid.uuid4()}", owner_id=ids["tech"], status=WarningStatus.open, round=1, version=1)
    fields.update(changes)
    warning = Warning(**fields)
    db.add(warning)
    await db.flush()
    return str(warning.id)


def test_independent_review_round_history_and_reopen_require_new_submission():
    async def case(db, ids):
        issue = await _ready(db, ids)
        iid = issue["id"]
        assert issue["version"] == 4 and issue["round"] == 1
        with pytest.raises(ForbiddenException):
            await _action(db, ids, iid, "close", actor=ids["tech"],
                review_note="自复查", review_image_id=ids["images"][2])
        # 有复查权限的原提交人也不能自签；权限与独立性是两道门。
        tech = await db.get(User, ids["tech"])
        tech.role = UserRole.project_manager
        await db.flush()
        with pytest.raises(ForbiddenException, match="同一责任人"):
            await _action(db, ids, iid, "close", actor=ids["tech"],
                review_note="自复查", review_image_id=ids["images"][2])
        closed = await _action(db, ids, iid, "close", actor=ids["reviewer"],
            review_note="独立复查通过", review_image_id=ids["images"][2])
        assert closed["reviewed_by"] == ids["reviewer"]
        with pytest.raises(ValidationException, match="原因"):
            await _action(db, ids, iid, "reopen", actor=ids["reviewer"])
        reopened = await _action(db, ids, iid, "reopen", actor=ids["reviewer"], reason="现场复查再次发现问题")
        assert reopened["round"] == 2 and reopened["review_submitted_by"] is None
        assert reopened["review_image_id"] is None and reopened["rectification_image_id"] is None
        with pytest.raises(ValidationException):
            await _action(db, ids, iid, "close", actor=ids["reviewer"],
                review_note="不能沿用旧轮次", review_image_id=ids["images"][2])
        await _action(db, ids, iid, "submit_review", actor=ids["tech"],
            rectification_note="第二轮整改", rectification_image_id=ids["images"][3])
        closed2 = await _action(db, ids, iid, "close", actor=ids["reviewer"],
            review_note="第二轮独立复查", review_image_id=ids["images"][4])
        assert closed2["round"] == 2
        history = await IssueService.history(iid, db)
        assert len(history) == 8
        first_close = next(row for row in history if row["action"] == "close")
        assert first_close["detail"]["after"]["review_image_id"] == ids["images"][2]
        assert first_close["detail"]["after"]["rectification_image_id"] == ids["images"][1]
        assert {row["detail"]["round"] for row in history} == {1, 2}
    _run(case)


def test_fake_cross_project_evidence_owner_and_task_are_rejected():
    async def case(db, ids):
        for changes, exc in (
            ({"discovery_image_id": "fake-image"}, ValidationException),
            ({"discovery_image_id": str(uuid.uuid4())}, ValidationException),
            ({"discovery_image_id": ids["wrong_image"]}, ForbiddenException),
            ({"owner_id": ids["outsider"]}, ForbiddenException),
            ({"workpoint_id": ids["other_wp"]}, ForbiddenException),
        ):
            with pytest.raises(exc):
                await _create(db, ids, **changes)
        assert await db.scalar(select(func.count()).select_from(Issue)) == 0
        issue = await _ready(db, ids)
        for image, exc in ((str(uuid.uuid4()), ValidationException), (ids["wrong_image"], ForbiddenException)):
            with pytest.raises(exc):
                await _action(db, ids, issue["id"], "close", actor=ids["reviewer"],
                    review_note="不能使用假证据", review_image_id=image)
        current = await IssueService.get_issue(issue["id"], db)
        assert current["version"] == issue["version"] and current["status"] == "resolved"
    _run(case)


def test_stale_missing_version_and_invalid_action_do_not_rollback_prior_work():
    async def case(db, ids):
        first = await _create(db, ids)
        second = await _create(db, ids, title="另一个已完成登记")
        with pytest.raises(ValidationException, match="expected_version"):
            await IssueService.update_issue(first["id"], IssueUpdate(status=IssueStatus.dispatched), db, ids["admin"])
        await _action(db, ids, first["id"], "dispatch")
        with pytest.raises(ConflictException):
            await _action(db, ids, first["id"], "start", actor=ids["tech"], expected_version=1)
        with pytest.raises(ValidationException):
            await IssueService.update_issue(second["id"], IssueUpdate(expected_version=1,
                title="错误操作不能先改标题", status=IssueStatus.closed,
                review_note="跳步", review_image_id=ids["images"][2]), db, ids["admin"])
        await db.commit()
        assert (await IssueService.get_issue(first["id"], db))["status"] == "dispatched"
        assert (await IssueService.get_issue(second["id"], db))["title"] == "另一个已完成登记"
        assert await db.scalar(select(func.count()).select_from(Issue)) == 2
        assert await db.scalar(select(func.count()).select_from(OperationLog)) == 3
    _run(case)


def test_legacy_resolved_without_submitter_cannot_be_countersigned():
    async def case(db, ids):
        issue = await _ready(db, ids)
        row = await db.get(Issue, issue["id"])
        row.review_submitted_by = None
        row.review_submitted_at = None
        await db.flush()
        with pytest.raises(ValidationException, match="不能补签"):
            await _action(db, ids, issue["id"], "close", actor=ids["reviewer"],
                review_note="不得猜测旧提交人", review_image_id=ids["images"][2])
        returned = await _action(db, ids, issue["id"], "return", actor=ids["reviewer"], reason="本轮提交信息不足")
        assert returned["round"] == 2
        await _action(db, ids, issue["id"], "submit_review", actor=ids["tech"],
            rectification_note="重新确认处置", rectification_image_id=ids["images"][3])
        assert (await _action(db, ids, issue["id"], "close", actor=ids["reviewer"],
            review_note="有真实本轮提交后独立复查", review_image_id=ids["images"][4]))["status"] == "closed"
    _run(case)


def test_owner_and_submitter_cannot_return_or_approve_another_persons_submission():
    async def case(db, ids):
        issue = await _create(db, ids)
        iid = issue["id"]
        await _action(db, ids, iid, "dispatch")
        await _action(db, ids, iid, "start", actor=ids["tech"])
        # 管理人代为提交仍不允许已知责任人作为独立复查人。
        await _action(db, ids, iid, "submit_review", actor=ids["admin"],
            rectification_note="管理人记录整改提交", rectification_image_id=ids["images"][1])
        owner = await db.get(User, ids["tech"])
        owner.role = UserRole.project_manager
        await db.flush()
        for actor in (ids["admin"], ids["tech"]):
            with pytest.raises(ForbiddenException, match="同一责任人"):
                await _action(db, ids, iid, "return_review", actor=actor, reason="不能自己退回复查")
            with pytest.raises(ForbiddenException, match="同一责任人"):
                await _action(db, ids, iid, "approve_review", actor=actor,
                    review_note="不能自己批准", review_image_id=ids["images"][2])
        returned = await _action(db, ids, iid, "return_review", actor=ids["reviewer"], reason="独立复查未通过")
        assert returned["round"] == 2 and returned["review_submitted_by"] is None
    _run(case)


def test_voided_reopen_requires_reason_and_terminal_issue_rejects_new_warning():
    async def case(db, ids):
        issue = await _create(db, ids)
        iid = issue["id"]
        await _action(db, ids, iid, "void", reason="合成误报核实")
        wid = await _warning(db, ids)
        with pytest.raises(ConflictException, match="不能接收新预警"):
            await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1, issue_id=iid)
        assert (await WarningService.get_warning(db, wid)).linked_issue_id is None
        with pytest.raises(ValidationException, match="原因"):
            await _action(db, ids, iid, "reopen", actor=ids["reviewer"])
        reopened = await _action(db, ids, iid, "reopen", actor=ids["reviewer"], reason="经现场核验需重新处置")
        assert reopened["status"] == "rectifying" and reopened["round"] == 2
        await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1, issue_id=iid)
    _run(case)


def test_warning_evidence_and_same_project_other_workpoint_image_are_rejected():
    async def case(db, ids):
        wid = await _warning(db, ids, evidence_refs=json.dumps({"image_id": ids["wrong_image"]}))
        with pytest.raises(ForbiddenException):
            await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1,
                create_issue=IssueCreate(project_id=ids["project"], title="跨项目风险引用不能入台账"))
        assert await db.scalar(select(func.count()).select_from(Issue)) == 0
        wp = Workpoint(project_id=ids["project"], name="同项目另一部位")
        db.add(wp)
        await db.flush()
        image = SiteImage(project_id=ids["project"], workpoint_id=wp.id, uploaded_by=ids["admin"],
            file_path="synthetic://m08/another-workpoint.png", source_kind="synthetic")
        db.add(image)
        await db.flush()
        image_id = str(image.id)
        with pytest.raises(ForbiddenException, match="分项不一致"):
            await _create(db, ids, discovery_image_id=image_id)
    _run(case)


def test_sync_failure_rolls_back_whole_issue_change_but_preserves_neighbor_change():
    async def case(db, ids):
        issue = await _create(db, ids)
        neighbor = await _create(db, ids, title="同一事务独立合法工作")
        # 合成旧坏关联模拟同步中途失败，不能留下 Issue 已派发、Warning 未同步。
        wid = await _warning(db, ids, project_id=ids["other"], linked_issue_id=issue["id"], owner_id=None)
        before_events = await db.scalar(select(func.count()).select_from(WarningEvent))
        before_messages = await db.scalar(select(func.count()).select_from(OutboxDelivery))
        with pytest.raises(ForbiddenException, match="项目异常"):
            await _action(db, ids, issue["id"], "dispatch")
        await db.commit()
        current = await IssueService.get_issue(issue["id"], db)
        assert current["status"] == "open" and current["version"] == 1
        assert (await IssueService.get_issue(neighbor["id"], db))["title"] == "同一事务独立合法工作"
        assert (await WarningService.get_warning(db, wid)).status == WarningStatus.open
        assert await db.scalar(select(func.count()).select_from(WarningEvent)) == before_events
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == before_messages
        assert await db.scalar(select(func.count()).select_from(OperationLog)) == 2
    _run(case)


def test_warning_issue_link_is_idempotent_and_issue_controls_all_states():
    async def case(db, ids):
        wid = await _warning(db, ids)
        data = IssueCreate(project_id=ids["project"], workpoint_id=ids["wp"], work_task_id=ids["task"],
            owner_id=ids["tech"], discovery_image_id=ids["images"][0], title="预警登记问题")
        linked = await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1, create_issue=data)
        retry = await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1, create_issue=data)
        assert linked["issue"]["id"] == retry["issue"]["id"] and retry["created"] is False
        assert await db.scalar(select(func.count()).select_from(Issue)) == 1
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 1
        iid = linked["issue"]["id"]
        with pytest.raises(ConflictException, match="问题台账"):
            await WarningService.transition(db, warning_id=wid, action="dismiss", actor_id=ids["admin"], note="不能独立处置")
        with pytest.raises(ConflictException):
            await IssueService.delete_issue(iid, db)
        for action, actor, fields, expected in (
            ("dispatch", ids["admin"], {}, "in_progress"),
            ("start", ids["tech"], {}, "in_progress"),
            ("submit_review", ids["tech"], {"rectification_note": "已整改", "rectification_image_id": ids["images"][1]}, "pending_review"),
            ("close", ids["reviewer"], {"review_note": "独立核查", "review_image_id": ids["images"][2]}, "closed"),
            ("reopen", ids["reviewer"], {"reason": "重开验证"}, "in_progress"),
        ):
            issue = await _action(db, ids, iid, action, actor=actor, **fields)
            warning = await WarningService.get_warning(db, wid)
            assert warning.status.value == expected and warning.round == issue["round"]
        events = (await db.execute(select(WarningEvent).where(WarningEvent.warning_id == wid))).scalars().all()
        assert len(events) == 6 and {e.round for e in events} == {1, 2}
        history = await IssueService.history(iid, db)
        assert any(row["action"] == "reopen" and row["detail"]["reason"] == "重开验证" for row in history)
    _run(case)


def test_cross_project_link_and_retarget_leave_no_partial_issue_or_event():
    async def case(db, ids):
        wid = await _warning(db, ids)
        before = await db.scalar(select(func.count()).select_from(OperationLog))
        with pytest.raises(ForbiddenException):
            await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1,
                create_issue=IssueCreate(project_id=ids["other"], title="跨项目不得创建"))
        assert await db.scalar(select(func.count()).select_from(Issue)) == 0
        assert await db.scalar(select(func.count()).select_from(OperationLog)) == before
        issue = await _create(db, ids)
        await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1, issue_id=issue["id"])
        other = await _create(db, ids, title="另一个问题")
        with pytest.raises(ConflictException, match="其他问题"):
            await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=2, issue_id=other["id"])
    _run(case)


def test_normal_issue_creates_readable_message_without_scheduler_and_idempotent_read():
    async def case(db, ids):
        issue = await _create(db, ids)
        assert (await list_personal(db, project_id=ids["project"], user_id=ids["tech"]))["total"] == 1
        result = await WarningService.deliver_pending(db)
        assert result["delivered"] == 0  # 正常站内消息已随问题登记事务落地，不依赖定时器。
        messages = await list_personal(db, project_id=ids["project"], user_id=ids["tech"])
        assert messages["unread"] == messages["total"] == 1
        message = messages["items"][0]
        assert message["payload"]["issue_id"] == issue["id"] and message["read_at"] is None
        assert (await list_personal(db, project_id=ids["project"], user_id=ids["admin"]))["total"] == 0
        with pytest.raises(ForbiddenException):
            await mark_read(db, delivery_id=message["id"], project_id=ids["project"], user_id=ids["admin"])
        with pytest.raises(ForbiddenException):
            await mark_read(db, delivery_id=message["id"], project_id=ids["other"], user_id=ids["outsider"])
        read = await mark_read(db, delivery_id=message["id"], project_id=ids["project"], user_id=ids["tech"])
        again = await mark_read(db, delivery_id=message["id"], project_id=ids["project"], user_id=ids["tech"])
        assert read["read_at"] == again["read_at"]
        assert (await list_personal(db, project_id=ids["project"], user_id=ids["tech"], unread_only=True))["total"] == 0
        assert (await WarningService.deliver_pending(db))["delivered"] == 0
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) == 1
    _run(case)


def test_external_channel_without_sender_is_not_falsely_delivered():
    async def case(db, ids):
        wid = await _warning(db, ids)
        warning = await WarningService.get_warning(db, wid)
        await WarningService.enqueue_notification(db, warning=warning, event_key="m08:external",
            channel="webhook", recipient_ref="synthetic-receiver", payload={"synthetic": True})
        result = await WarningService.deliver_pending(db)
        assert result["delivered"] == 0 and result["failed"] == 1
        row = await db.scalar(select(OutboxDelivery))
        assert row.status == OutboxStatus.pending and row.receipt is None
    _run(case)


def test_warning_due_date_and_dispatch_time_normalize_aware_datetime_for_pg():
    async def case(db, ids):
        from datetime import datetime, timedelta, timezone
        wid = await _warning(db, ids)
        warning = await WarningService.transition(db, warning_id=wid, action="acknowledge",
            actor_id=ids["tech"], due_date=datetime(2026, 10, 2, 10, tzinfo=timezone(timedelta(hours=1))))
        assert warning.due_date == datetime(2026, 10, 2, 9)
        await WarningService.enqueue_notification(db, warning=warning, event_key="aware-pending-synthetic",
            payload={"synthetic": True})
        now = datetime.now(timezone.utc) + timedelta(seconds=1)
        assert (await WarningService.deliver_pending(db, now=now))["delivered"] == 1
        row = await db.scalar(select(OutboxDelivery).where(OutboxDelivery.event_key == "aware-pending-synthetic"))
        assert row.delivered_at == now.replace(tzinfo=None)
    _run(case)


def test_warning_current_round_review_and_start_alias_require_reason_and_clear_close():
    async def case(db, ids):
        wid = await _warning(db, ids)
        for action in ("acknowledge", "start", "submit_review"):
            await WarningService.transition(db, warning_id=wid, action=action, actor_id=ids["tech"], note="真实本轮记录")
        closed = await WarningService.transition(db, warning_id=wid, action="close", actor_id=ids["reviewer"], note="独立复查")
        with pytest.raises(ValidationException, match="原因"):
            await WarningService.transition(db, warning_id=wid, action="start", actor_id=ids["reviewer"])
        restarted = await WarningService.transition(db, warning_id=wid, action="start", actor_id=ids["reviewer"], note="重新处置")
        assert restarted.round == 2 and restarted.close_note is None and restarted.closed_at is None
        # 历史轮次提交不能为当前 pending_review 补签。
        restarted.status = WarningStatus.pending_review
        await db.flush()
        with pytest.raises(ValidationException, match="本轮"):
            await WarningService.transition(db, warning_id=wid, action="close", actor_id=ids["reviewer"], note="不得沿用旧提交")
    _run(case)


def test_standalone_warning_owner_submitter_review_separation_and_explicit_return():
    async def case(db, ids):
        wid = await _warning(db, ids)
        for action in ("acknowledge", "start", "submit_review"):
            await WarningService.transition(db, warning_id=wid, action=action, actor_id=ids["admin"], note="管理人登记本轮提交")
        for actor in (ids["admin"], ids["tech"]):
            for action in ("close", "return_review", "start"):
                with pytest.raises(ForbiddenException, match="同一责任人"):
                    await WarningService.transition(db, warning_id=wid, action=action, actor_id=actor, note="不能自行复查")
        with pytest.raises(ConflictException, match="不允许重开"):
            await WarningService.transition(db, warning_id=wid, action="reopen", actor_id=ids["reviewer"], note="待复查只允许退回")
        warning = await WarningService.transition(db, warning_id=wid, action="return_review", actor_id=ids["reviewer"], note="独立复查退回")
        assert warning.round == 2 and warning.status == WarningStatus.in_progress
        await WarningService.transition(db, warning_id=wid, action="submit_review", actor_id=ids["tech"], note="第二轮实际整改人提交")
        warning = await WarningService.transition(db, warning_id=wid, action="close", actor_id=ids["reviewer"], note="第二轮独立核验")
        assert warning.round == 2 and warning.status == WarningStatus.closed
    _run(case)


def test_scan_refresh_preserves_closed_state_and_invalidates_stale_action_version():
    async def case(db, ids):
        from datetime import datetime
        item = {"task_id": ids["task"], "task_name": "合成计划偏差", "workpoint_id": ids["wp"],
            "planned_percent": 100, "actual_percent": 50, "percent_gap": -50,
            "baseline_start": "2026-09-01", "baseline_finish": "2026-11-01"}
        variance = {"as_of": "2026-10-01", "items": [item]}
        result = await WarningService.scan_from_variance(db, project_id=ids["project"], variance=variance,
            as_of=datetime(2026, 10, 1), owner_map={ids["task"]: {"id": ids["tech"]}})
        assert result["created"] == 1
        wid = result["warning_ids"][0]
        for action in ("acknowledge", "start", "submit_review"):
            await WarningService.transition(db, warning_id=wid, action=action, actor_id=ids["tech"], note="真实处置记录")
        closed = await WarningService.transition(db, warning_id=wid, action="close", actor_id=ids["reviewer"], note="独立关闭")
        old_version = closed.version
        item.update(actual_percent=45, percent_gap=-55)
        await WarningService.scan_from_variance(db, project_id=ids["project"], variance=variance, as_of=datetime(2026, 10, 1))
        current = await WarningService.get_warning(db, wid)
        assert current.status == WarningStatus.closed and current.round == 1 and current.version == old_version + 1
        await WarningService.scan_from_variance(db, project_id=ids["project"], variance=variance, as_of=datetime(2026, 10, 1))
        assert (await WarningService.get_warning(db, wid)).version == old_version + 1
        with pytest.raises(ConflictException, match="版本"):
            await WarningService.transition(db, warning_id=wid, action="reopen", actor_id=ids["reviewer"],
                note="旧上下文不能办理", expected_version=old_version)
    _run(case)


def test_new_p6_warning_uses_internal_task_uuid_and_keeps_snapshot_version():
    async def case(db, ids):
        from datetime import datetime
        internal_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
        imports = [str(uuid.uuid4()), str(uuid.uuid4())]
        for index in range(2):
            item = {"task_id": "same-external-number", "p6_task_id": internal_ids[index],
                "task_name": "相同源编号的不同计划版本", "workpoint_id": ids["wp"],
                "planned_percent": 100, "actual_percent": 50, "percent_gap": -50,
                "baseline_start": "2026-09-01", "baseline_finish": "2026-11-01"}
            variance = {"as_of": "2026-10-01", "items": [item],
                "import": {"id": imports[index], "sha256": str(index) * 64}}
            result = await WarningService.scan_from_variance(db, project_id=ids["project"], variance=variance,
                plan_version=imports[index], as_of=datetime(2026, 10, 1),
                owner_map={"same-external-number": {"id": ids["tech"]}})
            assert result["created"] == 1
            warning = await WarningService.get_warning(db, result["warning_ids"][0])
            assert warning.subject_id == internal_ids[index] and warning.owner_id is not None
            refs = json.loads(warning.evidence_refs)
            assert refs["p6_task_id"] == internal_ids[index] and refs["source_task_id"] == "same-external-number"
            assert refs["import_id"] == imports[index] and refs["source_sha"] == str(index) * 64
            assert refs["subject_reference"] == "internal_uuid"
            assert (await WarningService.scan_from_variance(db, project_id=ids["project"], variance=variance,
                plan_version=imports[index], as_of=datetime(2026, 10, 1)))["created"] == 0
        assert await db.scalar(select(func.count()).select_from(Warning)) == 2
    _run(case)


def test_http_requires_version_and_scopes_inbox_without_expanding_permissions():
    async def case(db, ids):
        import httpx
        from fastapi import FastAPI
        from app.api.issues import router as issue_router
        from app.api.warnings import router as warning_router
        from app.dependencies import get_current_user, get_db
        from app.core.exceptions import app_exception_handler
        app = FastAPI()
        app.include_router(issue_router, prefix="/issues")
        app.include_router(warning_router, prefix="/warnings")
        app.add_exception_handler(AppException, app_exception_handler)
        actor_id = ids["admin"]
        async def current_user():
            return await db.get(User, actor_id)
        async def database():
            yield db
        app.dependency_overrides[get_current_user] = current_user
        app.dependency_overrides[get_db] = database
        issue = await _create(db, ids)
        wid = await _warning(db, ids)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            response = await client.post(f"/issues/{issue['id']}/transition", json={"action": "dispatch"})
            assert response.status_code == 422
            response = await client.post(f"/warnings/{wid}/transition", params={"project_id": ids["project"]}, json={"action": "acknowledge"})
            assert response.status_code == 422
            await WarningService.deliver_pending(db)
            actor_id = ids["tech"]
            response = await client.get("/warnings/inbox/messages", params={"project_id": ids["project"]})
            assert response.status_code == 200 and response.json()["data"]["total"] == 1
            response = await client.get("/warnings/inbox/messages", params={"project_id": ids["other"]})
            assert response.status_code == 403
            response = await client.post(f"/warnings/{wid}/transition", params={"project_id": ids["project"]},
                json={"action": "acknowledge", "expected_version": 1})
            assert response.status_code == 403, "技术员无 P6 管理权，新增收件箱不能扩权"
    _run(case)


@pytest.mark.skipif(not os.getenv("ZHIMOU_TEST_PG_DSN") or os.getenv("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1",
                    reason="仅在执行器创建的隔离 PG 合成环境验收真实并发")
@pytest.mark.parametrize("competing_action", ["close", "return_review"])
def test_pg_concurrent_close_has_one_winner_one_audit_and_notification(competing_action):
    async def run():
        from app.database import async_session_factory
        from tests.test_mainline_pg_transactions import _assert_owned_target
        _assert_owned_target()
        async with async_session_factory() as db:
            ids = await _base(db)
            issue = await _ready(db, ids)
            await db.commit()
        async def close_once(action):
            async with async_session_factory() as db:
                try:
                    fields = {"action": action, "expected_version": issue["version"]}
                    if action == "close":
                        fields.update(review_note="合成并发独立复查", review_image_id=ids["images"][2])
                    else:
                        fields["reason"] = "合成独立复查退回"
                    result = await IssueService.transition_issue(issue["id"], IssueTransitionRequest(**fields), db, ids["reviewer"])
                    await db.commit()
                    return result["status"]
                except ConflictException:
                    await db.rollback()
                    return "conflict"
        outcomes = await asyncio.gather(close_once("close"), close_once(competing_action))
        assert outcomes.count("conflict") == 1
        assert any(state in {"closed", "rectifying"} for state in outcomes)
        async with async_session_factory() as db:
            assert await db.scalar(select(func.count()).select_from(OperationLog).where(
                OperationLog.entity_id == issue["id"], OperationLog.action.in_(
                    ["status:resolved->closed", "status:resolved->rectifying"]))) == 1
            assert await db.scalar(select(func.count()).select_from(OutboxDelivery).where(
                OutboxDelivery.event_key.in_([f"issue:{issue['id']}:5:close", f"issue:{issue['id']}:5:return"]))) == 1
    asyncio.run(run())


@pytest.mark.skipif(not os.getenv("ZHIMOU_TEST_PG_DSN") or os.getenv("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1",
                    reason="仅隔离 PG 合成环境运行关联竞争")
def test_pg_concurrent_warning_registration_creates_one_issue_event_and_message():
    async def run():
        from app.database import async_session_factory
        from tests.test_mainline_pg_transactions import _assert_owned_target
        _assert_owned_target()
        async with async_session_factory() as db:
            ids = await _base(db)
            wid = await _warning(db, ids)
            await db.commit()
        async def register_once():
            async with async_session_factory() as db:
                try:
                    result = await link_warning_issue(db, warning_id=wid, actor_id=ids["admin"], expected_version=1,
                        create_issue=IssueCreate(project_id=ids["project"], title="合成同一预警竞争登记",
                            owner_id=ids["tech"], workpoint_id=ids["wp"], work_task_id=ids["task"],
                            discovery_image_id=ids["images"][0]))
                    await db.commit()
                    return result["issue"]["id"]
                except BaseException:
                    await db.rollback()
                    raise
        results = await asyncio.gather(register_once(), register_once())
        assert len(set(results)) == 1
        async with async_session_factory() as db:
            assert await db.scalar(select(func.count()).select_from(Issue).where(Issue.project_id == ids["project"])) == 1
            assert await db.scalar(select(func.count()).select_from(WarningEvent).where(
                WarningEvent.warning_id == wid, WarningEvent.action == "issue:link")) == 1
            assert await db.scalar(select(func.count()).select_from(OutboxDelivery).where(
                OutboxDelivery.project_id == ids["project"])) == 1
    asyncio.run(run())
