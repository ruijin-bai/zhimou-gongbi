"""T10 预警、生命周期与事务性通知的行为测试。

依据 01 §7.6/7.7 与 `docs/competition-upgrade/domain-contracts.md` 第 2 节。
覆盖：扫描幂等、证据不足单列、生命周期与自查自纠拦截、轮次保留、
outbox 去重与重试、无责任人时不发明收件人。
"""
import asyncio
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.database import async_session_factory
from app.main import app
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.warning import OutboxDelivery, OutboxStatus, Warning, WarningEvent, WarningStatus
from app.services.warning_service import WarningService

STAMP = datetime(2026, 6, 30)


@pytest.fixture(scope="module", autouse=True)
def _prepare_tables():
    """仅使用隔离运行器预置的合成账号，不启动 lifespan 或 seed。"""
    from tests.test_workpoint_tree import login
    client = TestClient(app)
    try:
        login(client, "admin", "admin123")
        yield
    finally:
        client.close()


async def _base():
    async with async_session_factory() as db:
        admin = (await db.execute(select(User).where(User.role == UserRole.admin))).scalars().first()
        tech = (await db.execute(select(User).where(User.role != UserRole.admin))).scalars().first()
        project = Project(
            name=f"T10-{uuid.uuid4().hex[:6]}", code=f"T10-{uuid.uuid4().hex[:6]}",
            status="active", is_active=True,
        )
        db.add(project)
        await db.flush()
        # 合成责任人必须具备新建项目归属，不放宽服务的 owner 校验。
        db.add(UserProjectLink(user_id=tech.id, project_id=project.id))
        await db.commit()
        return str(project.id), str(admin.id), str(tech.id)


def _variance(items, as_of="2026-06-30"):
    return {"project_id": "x", "as_of": as_of, "items": items, "notes": []}


def _item(**over):
    base = {
        "task_id": "T1", "task_code": "A1010", "task_name": "作业一",
        "workpoint_id": "wp-1", "status": "lagging",
        "planned_percent": 100.0, "actual_percent": 60.0, "percent_gap": -40.0,
        "planned_finish": "2026-04-15", "total_float_hours": None, "note": None,
    }
    base.update(over)
    return base


def test_scan_is_idempotent():
    """同一口径重复扫描：不产生第二条预警。"""
    async def run():
        project_id, admin_id, _tech = await _base()
        async with async_session_factory() as db:
            first = await WarningService.scan_from_variance(
                db, project_id=project_id, variance=_variance([_item()]), as_of=STAMP,
            )
            await db.commit()
            second = await WarningService.scan_from_variance(
                db, project_id=project_id, variance=_variance([_item()]), as_of=STAMP,
            )
            await db.commit()
            total = await db.scalar(select(func.count()).select_from(Warning).where(Warning.project_id == project_id))
            assert first["created"] >= 1
            assert second["created"] == 0, "同口径重复扫描不得新增预警"
            assert second["updated"] >= 1
            assert total == first["created"]
    asyncio.run(run())


def test_evidence_insufficient_is_separate_and_listed_first():
    """证据不足（应报未报）必须单列并排在前面，不得与实际落后混计。

    注意：多个用例共用同一个测试库，所以断言必须按 **本用例的项目 + 本用例的对象** 限定，
    否则会串到别的用例造的数据上（这一点在 T10 我踩过一次）。
    """
    async def run():
        project_id, _admin, _tech = await _base()
        async with async_session_factory() as db:
            await WarningService.scan_from_variance(
                db, project_id=project_id,
                variance=_variance([
                    _item(task_id=f"T1-{project_id[-6:]}", actual_percent=60.0, status="lagging"),
                    _item(task_id=f"T2-{project_id[-6:]}", actual_percent=None, status="no_data",
                          planned_percent=50.0, percent_gap=None),
                ]),
                as_of=STAMP,
            )
            await db.commit()
            listed = await WarningService.list_warnings(db, project_id=project_id, page_size=50)
            # 本项目只含本用例的两条作业：落后作业命中 OVERDUE + BEHIND 两条规则，
            # 未报作业命中 NOT_REPORTED 一条 → 共 3 条，证据不足那条必须排最前。
            assert listed["total"] == 3, listed["items"]
            assert listed["items"][0]["evidence_sufficient"] is False, "证据不足必须排在最前"
            assert listed["items"][0]["rule_code"] == "FACT_NOT_REPORTED"
            assert "证据不足" in listed["items"][0]["evidence_label"]
            assert all(w["evidence_sufficient"] for w in listed["items"][1:])
            assert listed["counts"]["evidence_insufficient_open"] >= 1
    asyncio.run(run())


def test_unit_mismatch_is_info_only_and_not_a_lagging_claim():
    async def run():
        project_id, _admin, _tech = await _base()
        async with async_session_factory() as db:
            await WarningService.scan_from_variance(
                db, project_id=project_id,
                variance=_variance([_item(
                    task_id="T9", status="on_track", actual_percent=20.0,
                    planned_percent=33.0, percent_gap=-13.0,
                    note="单位不一致（计划 t / 实际 m³），不做数量对比，仅对比百分比与产值",
                )]),
                as_of=STAMP,
            )
            await db.commit()
            rows = (await db.execute(select(Warning).where(Warning.project_id == project_id))).scalars().all()
            codes = {w.rule_code for w in rows}
            assert "FACT_UNIT_INCOMPARABLE" in codes
            assert "P6_TASK_OVERDUE" not in codes, "单位不一致不得被当成落后"
    asyncio.run(run())


def test_lifecycle_and_self_review_blocked():
    """完整生命周期：确认→处置→提交复查→关闭；提交人不得自己关闭。"""
    async def run():
        project_id, admin_id, tech_id = await _base()
        async with async_session_factory() as db:
            scanned = await WarningService.scan_from_variance(
                db, project_id=project_id,
                variance=_variance([_item(task_id="LC1")]),
                as_of=STAMP,
                owner_map={"LC1": {"id": tech_id, "name": "技术员"}},
            )
            await db.commit()
            warning_id = scanned["warning_ids"][0]

            warning = await WarningService.transition(
                db, warning_id=warning_id, action="acknowledge", actor_id=tech_id,
                actor_name="技术员", note="已知悉",
            )
            assert warning.status == WarningStatus.acknowledged
            assert warning.owner_id is not None

            warning = await WarningService.transition(
                db, warning_id=warning_id, action="start", actor_id=tech_id, note="安排抢工",
            )
            assert warning.status == WarningStatus.in_progress

            warning = await WarningService.transition(
                db, warning_id=warning_id, action="submit_review", actor_id=tech_id, note="已加派班组",
            )
            assert warning.status == WarningStatus.pending_review

            # 自查自纠拦截：同一人提交也不能自己关闭
            with pytest.raises(ForbiddenException, match="不得独立复查"):
                await WarningService.transition(
                    db, warning_id=warning_id, action="close", actor_id=tech_id, note="我确认没问题",
                )
            # 缺复查结论也拒绝
            with pytest.raises(ValidationException, match="复查结论"):
                await WarningService.transition(
                    db, warning_id=warning_id, action="close", actor_id=admin_id, note="  ",
                )
            # 他人复查可以关闭
            warning = await WarningService.transition(
                db, warning_id=warning_id, action="close", actor_id=admin_id,
                actor_name="管理员", note="现场已复核，偏差收敛",
            )
            assert warning.status == WarningStatus.closed
            assert warning.close_note and warning.closed_at is not None
            await db.commit()

            # 事件轨迹完整（只追加）
            events = (await db.execute(
                select(WarningEvent).where(WarningEvent.warning_id == warning_id)
            )).scalars().all()
            actions = [e.action for e in events]
            assert actions[0] == "create"
            assert {"acknowledge", "start", "submit_review", "close"} <= set(actions)
    # 原测试遗漏入口导致闭环断言未执行；补回实际异步运行，不放宽任何断言。
    asyncio.run(run())


def test_reopen_keeps_round_and_history():
    async def run():
        project_id, admin_id, tech_id = await _base()
        async with async_session_factory() as db:
            scanned = await WarningService.scan_from_variance(
                db, project_id=project_id,
                variance=_variance([_item(task_id="RE1")]),
                as_of=STAMP,
                owner_map={"RE1": {"id": tech_id, "name": "技术员"}},
            )
            await db.commit()
            wid = scanned["warning_ids"][0]
            for action, actor in (("acknowledge", tech_id), ("start", tech_id), ("submit_review", tech_id)):
                await WarningService.transition(db, warning_id=wid, action=action, actor_id=actor, note="x")
            closed = await WarningService.transition(
                db, warning_id=wid, action="close", actor_id=admin_id, note="关闭",
            )
            assert closed.round == 1
            await db.commit()

            reopened = await WarningService.transition(
                db, warning_id=wid, action="reopen", actor_id=admin_id, note="复查发现未根治，重开",
            )
            assert reopened.status == WarningStatus.in_progress
            assert reopened.round == 2, "重开必须保留轮次并 +1"
            assert reopened.closed_at is None
            await db.commit()

            rounds = {e.round for e in (await db.execute(
                select(WarningEvent).where(WarningEvent.warning_id == wid)
            )).scalars().all()}
            assert rounds == {1, 2}, "历史轮次不得删除"
    asyncio.run(run())


def test_evidence_insufficient_is_listed_first_within_same_project():
    """同一项目内：证据不足的预警必须排在"实际落后"之前，并给出可区分标签。"""
    async def run():
        project_id, _admin, _tech = await _base()
        async with async_session_factory() as db:
            await WarningService.scan_from_variance(
                db, project_id=project_id,
                variance=_variance([
                    _item(task_id="E1", status="lagging", actual_percent=60.0),
                    _item(task_id="E2", status="no_data", actual_percent=None, percent_gap=None),
                ]),
                as_of=STAMP,
            )
            await db.commit()
            listed = await WarningService.list_warnings(db, project_id=project_id, page_size=50)
            assert listed["total"] == 3, listed["items"]
            assert listed["items"][0]["evidence_sufficient"] is False
            assert listed["items"][0]["rule_code"] == "FACT_NOT_REPORTED"
            assert all(w["evidence_sufficient"] for w in listed["items"][1:])
            assert listed["counts"]["evidence_insufficient_open"] >= 1
    asyncio.run(run())


def test_illegal_transition_is_conflict():
    async def run():
        project_id, _admin_id, tech_id = await _base()
        async with async_session_factory() as db:
            scanned = await WarningService.scan_from_variance(
                db, project_id=project_id, variance=_variance([_item(task_id="IL1")]), as_of=STAMP,
            )
            await db.commit()
            wid = scanned["warning_ids"][0]
            # open 不能直接 close
            with pytest.raises(ConflictException, match="不允许"):
                await WarningService.transition(
                    db, warning_id=wid, action="close", actor_id=tech_id, note="跳步",
                )
            # dismiss 必须写原因
            with pytest.raises(ValidationException, match="原因"):
                await WarningService.transition(
                    db, warning_id=wid, action="dismiss", actor_id=tech_id, note="",
                )
            warning = await WarningService.transition(
                db, warning_id=wid, action="dismiss", actor_id=tech_id, note="阈值误报，已核对",
            )
            assert warning.status == WarningStatus.dismissed
    asyncio.run(run())


def test_outbox_dedup_and_retry_backoff():
    """同一事件同一渠道同一收件人只投一次；失败重试并退避；超限标记 failed。"""
    async def run():
        project_id, admin_id, tech_id = await _base()
        async with async_session_factory() as db:
            scanned = await WarningService.scan_from_variance(
                db, project_id=project_id,
                variance=_variance([_item(task_id="OB1")]),
                as_of=STAMP,
                owner_map={"OB1": {"id": tech_id, "name": "技术员"}},
            )
            await db.commit()
            wid = scanned["warning_ids"][0]
            await WarningService.transition(
                db, warning_id=wid, action="acknowledge", actor_id=tech_id, note="知悉",
            )
            await db.commit()

            rows = (await db.execute(
                select(OutboxDelivery).where(OutboxDelivery.warning_id == wid,
                    OutboxDelivery.event_key == f"{wid}:acknowledge:1")
            )).scalars().all()
            assert len(rows) == 1
            assert rows[0].channel == "in_app"
            assert rows[0].recipient_ref == tech_id

            # 重复入队同一目标：仍然只有一行（同事件不重复打扰）
            warning = await WarningService.get_warning(db, wid)
            again = await WarningService.enqueue_notification(
                db, warning=warning, event_key=f"{wid}:acknowledge:1",
            )
            await db.commit()
            assert again is not None
            assert (await db.scalar(
                select(func.count()).select_from(OutboxDelivery).where(OutboxDelivery.warning_id == wid,
                    OutboxDelivery.event_key == f"{wid}:acknowledge:1")
            )) == 1

            # 投递失败：重试计数 + 退避，不丢
            # 正常站内消息已随事务可读；故障重试使用独立模拟运输事件。
            await WarningService.enqueue_notification(db, warning=warning, event_key=f"{wid}:retry",
                channel="retry_transport", recipient_ref="test-receiver", payload={"synthetic": True})
            def failing(_delivery):
                raise RuntimeError("channel down")

            # 入队时 next_attempt_at = 真实 now，这里取实际值作为投递时刻，
            # 避免用固定日期与真实时钟不一致导致"还没到点"。
            row = (await db.execute(
                select(OutboxDelivery).where(OutboxDelivery.warning_id == wid,
                    OutboxDelivery.channel == "retry_transport")
            )).scalars().one()
            now = row.next_attempt_at or datetime.utcnow()
            first = await WarningService.deliver_pending(db, now=now, sender=failing)
            await db.commit()
            # 断言只看本用例这条投递（其它用例可能也有待投递，global 计数会串）
            row = (await db.execute(
                select(OutboxDelivery).where(OutboxDelivery.warning_id == wid,
                    OutboxDelivery.channel == "retry_transport")
            )).scalars().one()
            assert row.attempt == 1
            assert row.status == OutboxStatus.pending
            assert row.next_attempt_at is not None and row.next_attempt_at > now
            assert first["failed"] >= 1

            # 到点前不重复投递
            early = await WarningService.deliver_pending(db, now=now + timedelta(seconds=30), sender=failing)
            row = (await db.execute(
                select(OutboxDelivery).where(OutboxDelivery.warning_id == wid,
                    OutboxDelivery.channel == "retry_transport")
            )).scalars().one()
            assert row.attempt == 1, "未到退避时间不得重试"

            # 到点后继续重试，超过上限标记 failed（不再无限打扰）
            await WarningService.deliver_pending(db, now=now + timedelta(minutes=5), sender=failing)
            await WarningService.deliver_pending(db, now=now + timedelta(minutes=20), sender=failing)
            await db.commit()
            row = (await db.execute(
                select(OutboxDelivery).where(OutboxDelivery.warning_id == wid,
                    OutboxDelivery.channel == "retry_transport")
            )).scalars().one()
            assert row.attempt >= 3
            assert row.status == OutboxStatus.failed
            assert row.last_error

            # 成功路径：另一种渠道独立投递成功并留回执
            warning = await WarningService.get_warning(db, wid)
            await WarningService.enqueue_notification(
                db, warning=warning, event_key=f"{wid}:acknowledge:1", channel="webhook",
                recipient_ref="test-receiver", payload={"dry_run": True},
            )
            await db.commit()
            ok = await WarningService.deliver_pending(
                db, now=now + timedelta(hours=1), sender=lambda d: "receipt-1",
            )
            await db.commit()
            assert ok["delivered"] >= 1
            delivered = (await db.execute(
                select(OutboxDelivery).where(
                    OutboxDelivery.warning_id == wid,
                    OutboxDelivery.channel == "webhook",
                )
            )).scalars().one()
            assert delivered.status == OutboxStatus.delivered
            assert delivered.receipt == "receipt-1"
    asyncio.run(run())


def test_no_owner_means_no_invented_recipient():
    """没有责任人时不发明收件人：宁可不发，也不发给一个猜出来的人。"""
    async def run():
        project_id, _admin_id, _tech = await _base()
        async with async_session_factory() as db:
            scanned = await WarningService.scan_from_variance(
                db, project_id=project_id, variance=_variance([_item(task_id="NOOWNER")]), as_of=STAMP,
            )
            await db.commit()
            wid = scanned["warning_ids"][0]
            rows = (await db.execute(
                select(OutboxDelivery).where(OutboxDelivery.warning_id == wid)
            )).scalars().all()
            assert rows == []
    asyncio.run(run())


def test_rule_catalog_exposes_versions_and_thresholds():
    from app.services.warning_rules import rule_catalog

    catalog = {rule["code"]: rule for rule in rule_catalog()}
    assert "P6_TASK_OVERDUE" in catalog
    assert catalog["P6_PROGRESS_BEHIND"]["params"]["percent_gap_pp"] == 10.0
    assert catalog["P6_FLOAT_EXHAUSTED"]["params"]["total_float_hours_max"] == 8.0
    assert all(rule["version"] for rule in catalog.values()), "每条规则必须带版本"
