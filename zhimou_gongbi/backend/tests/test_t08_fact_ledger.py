"""T08 实绩账本：未确认不入账、编审分离、发布幂等、冲正替代、多工序不互相吞并。

设计依据 `docs/competition-upgrade/domain-contracts.md` 第 2/3.2/6 节与 R04/R05/R06/R08/R11。
全部走服务层直接调用（不经 HTTP），因为这里验的是账本不变量，不是路由。
"""
import asyncio
import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select

from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.database import async_session_factory
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, ActualEntryKind, WorkTask
from app.models.image import SiteImage
from app.services.fact_ledger_service import FactLedgerService, build_release_key

OCCUR = date(2026, 9, 20)


async def _seed(project_id, workpoint_id, manager_id, technician_id):
    """建一个项目/部位下的两个工序任务（同部位两工序），返回 (task_a, task_b, log_id)。"""
    async with async_session_factory() as db:
        task_a = await FactLedgerService.create_work_task(
            db, project_id=project_id, workpoint_id=workpoint_id,
            process_code="FILL", process_name="路基填筑", unit="m3",
        )
        task_b = await FactLedgerService.create_work_task(
            db, project_id=project_id, workpoint_id=workpoint_id,
            process_code="GRAVEL", process_name="级配碎石", unit="m3",
        )
        log = DailyLog(
            project_id=project_id, workpoint_id=workpoint_id, date=OCCUR,
            created_by=technician_id, status=DailyLogStatus.submitted,
            process="填筑", completion="完成", personnel_count=6, machinery_count=1,
            quantity_done=100, quantity_unit="m3", revision_number=3,
        )
        db.add(log)
        await db.commit()
        return str(task_a.id), str(task_b.id), str(log.id)


async def _users():
    """取一个管理员与一个普通技术员（都由种子数据创建）。"""
    from app.models.user import User, UserRole
    async with async_session_factory() as db:
        admin = (await db.execute(select(User).where(User.role == UserRole.admin))).scalars().first()
        tech = (await db.execute(select(User).where(User.role != UserRole.admin))).scalars().first()
        return str(admin.id), str(tech.id)


@pytest.fixture(scope="module")
def scenario():
    """用一次性项目/分项准备数据（复用既有测试工具，避免自造目录树逻辑）。"""
    from fastapi.testclient import TestClient
    from app.main import app
    from tests.test_workpoint_tree import create_project, create_workpoint, login

    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        project = create_project(client, admin, f"T08-{uuid.uuid4().hex[:8]}")
        workpoint = create_workpoint(client, admin, {
            "project_id": project,
            "name": "T08 账本分项",
            "code": f"T08-{uuid.uuid4().hex[:8]}",
            "node_type": "subdivision",
        })
    admin_id, tech_id = asyncio.run(_users())
    task_a, task_b, log_id = asyncio.run(
        _seed(project, workpoint["id"], admin_id, tech_id)
    )
    yield {
        "project": project, "workpoint": workpoint["id"], "admin": admin_id,
        "tech": tech_id, "task_a": task_a, "task_b": task_b, "log": log_id,
    }


def test_release_requires_evidence_and_unit(scenario):
    task_id = _fresh_task(scenario, "UNIT")

    async def run():
        async with async_session_factory() as db:
            # 单位缺失：拒绝（缺单位的量值不可入账）
            with pytest.raises(ValidationException, match="单位"):
                await FactLedgerService.release_actual_entry(
                    db, work_task_id=task_id, quantity=10, unit="",
                    occurrence_date=OCCUR, released_by=scenario["admin"],
                )
            # 单位与任务不一致：拒绝（跨单位不得相加）
            with pytest.raises(ValidationException, match="单位与任务不一致"):
                await FactLedgerService.release_actual_entry(
                    db, work_task_id=task_id, quantity=10, unit="t",
                    occurrence_date=OCCUR, released_by=scenario["admin"],
                )
    asyncio.run(run())


def _fresh_task(scenario, process_code: str):
    """为单个用例建一个全新任务：保证发布键不与其它用例共用，用例之间互不依赖执行顺序。"""
    async def run():
        async with async_session_factory() as db:
            task = await FactLedgerService.create_work_task(
                db, project_id=scenario["project"], workpoint_id=scenario["workpoint"],
                process_code=f"{process_code}-{uuid.uuid4().hex[:6]}", unit="m3",
            )
            await db.commit()
            return str(task.id)
    return asyncio.run(run())


def test_unapproved_source_log_cannot_release(scenario):
    """未确认量不入账：来源日报不是 submitted 时拒绝。"""
    task_id = _fresh_task(scenario, "DRAFTLOG")

    async def run():
        async with async_session_factory() as db:
            draft = DailyLog(
                project_id=scenario["project"], workpoint_id=scenario["workpoint"],
                date=OCCUR, created_by=scenario["tech"], status=DailyLogStatus.draft,
                process="填筑", completion="草稿", quantity_done=50, quantity_unit="m3",
            )
            db.add(draft)
            await db.commit()
            with pytest.raises(ValidationException, match="未确认量不入账"):
                await FactLedgerService.release_actual_entry(
                    db, work_task_id=task_id, quantity=50, unit="m3",
                    occurrence_date=OCCUR, released_by=scenario["admin"],
                    source_log_id=str(draft.id),
                )
    asyncio.run(run())


def test_releaser_cannot_be_the_author(scenario):
    """编审分离：发布人不得是来源日报的编制人。"""
    task_id = _fresh_task(scenario, "SEP")

    async def run():
        async with async_session_factory() as db:
            with pytest.raises(ForbiddenException, match="编审分离"):
                await FactLedgerService.release_actual_entry(
                    db, work_task_id=task_id, quantity=100, unit="m3",
                    occurrence_date=OCCUR, released_by=scenario["tech"],
                    source_log_id=scenario["log"],
                )
    asyncio.run(run())


def test_release_then_replay_is_idempotent(scenario):
    """同一发布键重复发布：返回同一行，不产生第二笔实绩。"""
    task_id = _fresh_task(scenario, "REPLAY")

    async def run():
        async with async_session_factory() as db:
            first = await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=100, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
                source_log_id=scenario["log"], evidence_image_ids=["img-1", "img-2"],
            )
            await db.commit()
            first_id = str(first.id)
            second = await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=100, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
                source_log_id=scenario["log"],
            )
            assert str(second.id) == first_id
            rows = (await db.execute(
                select(ActualEntry).where(ActualEntry.work_task_id == task_id)
            )).scalars().all()
            assert len(rows) == 1, "重试不得产生第二笔实绩"
            # 两张影像只计一次
            net = await FactLedgerService.net_quantity(db, work_task_id=task_id)
            assert len(net) == 1
            assert net[0]["net_quantity"] == 100
    asyncio.run(run())


def test_same_key_different_quantity_conflicts(scenario):
    task_id = _fresh_task(scenario, "CONFLICT")

    async def run():
        async with async_session_factory() as db:
            await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=100, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
            )
            await db.commit()
            with pytest.raises(ConflictException, match="不允许改写历史量"):
                await FactLedgerService.release_actual_entry(
                    db, work_task_id=task_id, quantity=999, unit="m3",
                    occurrence_date=OCCUR, released_by=scenario["admin"],
                )
    asyncio.run(run())


def test_two_processes_same_workpoint_do_not_merge(scenario):
    """同部位两工序：各自累计，不互相吞并。"""
    task_x = _fresh_task(scenario, "PROC-X")
    task_y = _fresh_task(scenario, "PROC-Y")

    async def run():
        async with async_session_factory() as db:
            await FactLedgerService.release_actual_entry(
                db, work_task_id=task_x, quantity=100, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
            )
            await FactLedgerService.release_actual_entry(
                db, work_task_id=task_y, quantity=40, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
            )
            await db.commit()
            a = await FactLedgerService.net_quantity(db, work_task_id=task_x)
            b = await FactLedgerService.net_quantity(db, work_task_id=task_y)
            assert a[0]["net_quantity"] == 100
            assert b[0]["net_quantity"] == 40
            # 项目级汇总应把两个任务分开列，不合并成一行
            project_rows = await FactLedgerService.net_quantity(
                db, project_id=scenario["project"], as_of=OCCUR,
            )
            units = {row["work_task_id"] for row in project_rows}
            assert {task_x, task_y} <= units
    asyncio.run(run())


def test_correction_keeps_history_and_net_is_correct(scenario):
    """更正：冲正 + 替代；原行保留；净量为正确值；原因必填。"""
    task_id = _fresh_task(scenario, "CORRECT")

    async def run():
        async with async_session_factory() as db:
            entry = await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=100, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
                source_log_id=scenario["log"],
            )
            await db.commit()
            with pytest.raises(ValidationException, match="更正必须填写原因"):
                await FactLedgerService.correct_actual_entry(
                    db, entry_id=str(entry.id), reason="  ", corrected_by=scenario["admin"],
                )
            result = await FactLedgerService.correct_actual_entry(
                db, entry_id=str(entry.id), reason="复核后按 80 m3 计入",
                corrected_by=scenario["admin"], new_quantity=80,
            )
            await db.commit()
            assert result["replacement_id"] is not None

            # 原行未被改动
            await db.refresh(entry)
            assert str(entry.id) == result["original_id"]
            assert entry.quantity == 100
            assert entry.kind == ActualEntryKind.original

            net = await FactLedgerService.net_quantity(db, work_task_id=task_id)
            assert net[0]["net_quantity"] == 80, "净量应为 100 - 100 + 80 = 80"

            # 历史行仍可查
            kinds = {
                r[0] for r in (await db.execute(
                    select(ActualEntry.kind).where(ActualEntry.work_task_id == task_id)
                )).all()
            }
            assert kinds == {ActualEntryKind.original, ActualEntryKind.reversal, ActualEntryKind.replacement}

            # 重复更正：拒绝
            with pytest.raises(ConflictException, match="已被冲正"):
                await FactLedgerService.correct_actual_entry(
                    db, entry_id=str(entry.id), reason="重复更正", corrected_by=scenario["admin"],
                )
    asyncio.run(run())


def test_price_without_currency_is_rejected_and_unpriced_entries_are_listed(scenario):
    """缺依据不出正式金额：单价与币种成对；无单价的行单列，不补零。"""
    task_id = _fresh_task(scenario, "PRICE")

    async def run():
        async with async_session_factory() as db:
            with pytest.raises(ValidationException, match="单价与币种必须成对"):
                await FactLedgerService.release_actual_entry(
                    db, work_task_id=task_id, quantity=1, unit="m3",
                    occurrence_date=date(2026, 9, 21), released_by=scenario["admin"],
                    unit_price=12.5,
                )
            await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=3, unit="m3",
                occurrence_date=date(2026, 9, 22), released_by=scenario["admin"],
            )
            await db.commit()
            summary = await FactLedgerService.task_output_value(db, work_task_id=task_id)
            assert summary["total_amount"] is None
            assert summary["entries_without_price"] == 1
            assert summary["priced_entries"] == 0

            # 有单价依据的行才产生正式金额
            await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=2, unit="m3",
                occurrence_date=date(2026, 9, 23), released_by=scenario["admin"],
                unit_price="10.50", currency="CNY",
            )
            await db.commit()
            summary2 = await FactLedgerService.task_output_value(db, work_task_id=task_id)
            assert summary2["priced_entries"] == 1
            assert summary2["total_amount"] is None  # 另有未计价实绩，21只是有依据的分组小计
            assert summary2["amounts"][0]["amount"] == 21
            assert summary2["currency"] == "CNY"
            assert summary2["entries_without_price"] == 1
    asyncio.run(run())


def test_release_key_is_stable_and_bounded():
    task_id = str(uuid.uuid4())
    key1 = build_release_key(task_id, "quantity", "m3", OCCUR)
    key2 = build_release_key(task_id, "quantity", "m3", OCCUR)
    assert key1 == key2
    assert len(key1) <= 80
    assert build_release_key(task_id, "quantity", "t", OCCUR) != key1


def test_duplicate_process_task_is_rejected(scenario):
    """同一部位同一工序+计量项不能重复建任务；不同工序可以共存。"""
    async def run():
        async with async_session_factory() as db:
            with pytest.raises(ConflictException, match="已存在任务"):
                await FactLedgerService.create_work_task(
                    db, project_id=scenario["project"], workpoint_id=scenario["workpoint"],
                    process_code="FILL", unit="m3",
                )
    asyncio.run(run())


def test_net_quantity_respects_as_of_and_cutoff(scenario):
    """as_of 与 fact_cutoff 必须发生作用（历史重现口径）。"""
    task_id = _fresh_task(scenario, "ASOF")

    async def run():
        async with async_session_factory() as db:
            await FactLedgerService.release_actual_entry(
                db, work_task_id=task_id, quantity=7, unit="m3",
                occurrence_date=OCCUR, released_by=scenario["admin"],
            )
            await db.commit()
            # as_of 早于发生日期：不计入
            early = await FactLedgerService.net_quantity(
                db, work_task_id=task_id, as_of=date(2026, 9, 1),
            )
            assert early == []
            # as_of 覆盖发生日期：计入
            covered = await FactLedgerService.net_quantity(
                db, work_task_id=task_id, as_of=OCCUR,
            )
            assert covered[0]["net_quantity"] == 7
            # fact_cutoff 早于入账时间：不计入
            before_release = await FactLedgerService.net_quantity(
                db, work_task_id=task_id, fact_cutoff=datetime(2000, 1, 1),
            )
            assert before_release == []
    asyncio.run(run())
