"""真实隔离PG事务门槛；仅M11临时数据库、合成资料，不调用运行态API或seed。

由mainline_pg_acceptance.py执行。无PG DSN或显式合成夹具开关时整模块skip。
每例新UUID项目、账号、任务及证据；独立session提交/回滚，不复用SQLite入口。
"""
import asyncio
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import hashlib
import os
from pathlib import Path
import uuid

import pytest


if not os.environ.get("ZHIMOU_TEST_PG_DSN") or os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
    pytest.skip("requires isolated PG DSN and explicit synthetic fixture opt-in", allow_module_level=True)

from PIL import Image
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app import database
from app.config import settings
from app.core.exceptions import ConflictException, ValidationException
from app.core.security import hash_password
from app.models.archive_signature import ArchiveSignature
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models import fact_ledger as ledger_models
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind, TaskPlanMapping
from app.models.image import SiteImage
from app.models.operation_log import OperationLog
from app.models.p6 import P6Import, P6Task
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.user_project_link import UserProjectLink
from app.models.workpoint import NodeType, Workpoint
from app.schemas.daily_log import DailyLogCreate, DailyLogUpdate
from app.services.daily_fact_service import DailyFactService
from app.services.daily_log_service import DailyLogService
from app.services.fact_ledger_service import FactLedgerService
from app.services import p6_service
from app.services.task_configuration_service import TaskConfigurationService


DAY_A = date(2026, 9, 29)
DAY_B = date(2026, 9, 30)


@dataclass(frozen=True)
class Scenario:
    project: str
    workpoint: str
    task: str
    creator: str
    reviewers: tuple[str, str]
    files: Path


async def _transaction(operation):
    """使用conftest已绑定的工厂，成功提交；任何错误均回滚并保留原异常。"""
    async with database.async_session_factory() as db:
        try:
            result = await operation(db)
            await db.commit()
            return result
        except BaseException:
            await db.rollback()
            raise


def _assert_owned_target():
    """连接之前核对目标，断言消息不包含URL、口令或原始环境。"""
    expected = make_url(os.environ["ZHIMOU_TEST_PG_DSN"])
    assert expected.get_backend_name() == "postgresql", "requires PostgreSQL dialect"
    assert expected.host == "127.0.0.1", "requires local isolated loopback target"
    assert expected.database and expected.database.startswith("m11_"), "requires executor-owned temporary database"
    assert expected.username and expected.username.startswith("m11_"), "requires temporary PG user"
    assert database.engine.url == expected, "global test engine target differs"
    assert isinstance(database.engine.pool, NullPool), "PG test factory must use NullPool"
    runtime_value = os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT")
    assert runtime_value, "requires executor-owned runtime directory"
    runtime = Path(runtime_value).resolve()
    repository = Path(__file__).resolve().parents[3]
    assert runtime.is_relative_to(repository / ".runtime"), "runtime directory escaped repository .runtime"
    assert runtime.name.startswith("mainline-pg-"), "requires a unique executor runtime directory"
    return runtime


@pytest.fixture
def pg_scenario(tmp_path):
    runtime = _assert_owned_target()
    assert tmp_path.resolve().is_relative_to(runtime), "pytest temporary files escaped this isolated run"

    async def prepare(db):
        actual = await db.scalar(text("SELECT current_database()"))
        assert actual == os.environ["DB_NAME"], "connected database is not the executor-owned target"
        token = uuid.uuid4().hex
        files = Path(settings.UPLOAD_DIR).resolve() / f"synthetic-{token}"
        assert files.is_relative_to(runtime), "synthetic uploads escaped this isolated run"
        files.mkdir(exist_ok=False)
        project = Project(id=uuid.uuid4(), name="Synthetic PG transaction acceptance",
            code=f"SYN-PG-{token}", description="synthetic isolated acceptance only")
        creator = User(id=uuid.uuid4(), username=f"syn-author-{token}",
            password_hash=hash_password("synthetic-local-test-password"), full_name="Synthetic author",
            role=UserRole.technician, is_active=True)
        reviewers = [User(id=uuid.uuid4(), username=f"syn-review-{i}-{token}",
            password_hash=hash_password("synthetic-local-test-password"), full_name=f"Synthetic reviewer {i}",
            role=UserRole.manager, is_active=True) for i in range(2)]
        db.add_all([project, creator, *reviewers])
        await db.flush()
        db.add_all([UserProjectLink(user_id=user.id, project_id=project.id) for user in [creator, *reviewers]])
        workpoint = Workpoint(id=uuid.uuid4(), project_id=project.id, name="Synthetic PG workpoint",
            code=f"SYN-WP-{token[:16]}", description="synthetic acceptance only", node_type=NodeType.unit,
            quantity_unit="m³", unit_price=Decimal("99.00"))
        db.add(workpoint)
        await db.flush()
        task = await FactLedgerService.create_work_task(db, project_id=str(project.id),
            workpoint_id=str(workpoint.id), process_code=f"FILL-{token[:16]}", process_name="Synthetic fill",
            unit="m3", target_quantity=Decimal("200"), source_kind=SourceKind.synthetic,
            created_by=str(reviewers[0].id), owner_id=str(creator.id), unit_price=Decimal("2.50"),
            currency="NGN", price_basis="synthetic BOQ fixture v1; no real valuation")
        image_id = uuid.uuid4()
        path = files / f"synthetic-context-{image_id}.png"
        Image.new("RGB", (8, 8), (30, 40, 90)).save(path)
        payload = path.read_bytes()
        db.add(SiteImage(id=image_id, project_id=project.id, workpoint_id=workpoint.id,
            uploaded_by=creator.id, file_path=str(path), original_filename=path.name,
            capture_time=datetime(2026, 9, 29, 12), file_type="image/png", file_size_bytes=len(payload),
            content_sha256=hashlib.sha256(payload).hexdigest(), source_kind="synthetic",
            remark="synthetic standalone PG scenario evidence"))
        return Scenario(str(project.id), str(workpoint.id), str(task.id), str(creator.id),
                        tuple(str(user.id) for user in reviewers), files)

    return asyncio.run(_transaction(prepare))


async def _pending_log(scenario, *, quantity=Decimal("100"), day=DAY_A):
    image_id = uuid.uuid4()
    path = scenario.files / f"synthetic-{image_id}.png"
    Image.new("RGB", (8, 8), (image_id.int % 256, 40, 90)).save(path)
    payload = path.read_bytes()

    async def create(db):
        image = SiteImage(id=image_id, project_id=scenario.project, workpoint_id=scenario.workpoint,
            uploaded_by=scenario.creator, file_path=str(path), original_filename=path.name,
            capture_time=datetime.combine(day, datetime.min.time()).replace(hour=12),
            file_type="image/png", file_size_bytes=len(payload), content_sha256=hashlib.sha256(payload).hexdigest(),
            source_kind="synthetic", remark="synthetic PG transaction fixture")
        db.add(image)
        await db.flush()
        result = await DailyLogService.create_daily_log(DailyLogCreate(
            date=day, workpoint_id=scenario.workpoint, work_task_id=scenario.task,
            process="Synthetic fill", completion="Synthetic quantity record", personnel_count=2,
            machinery_count=1, quantity_done=quantity, quantity_unit="m3", image_ids=[str(image.id)]),
            scenario.creator, db)
        log = await db.get(DailyLog, result["id"])
        log.source_kind = "synthetic"
        await DailyLogService.submit_daily_log(str(log.id), scenario.creator, db)
        return str(log.id), int(log.version)

    return await _transaction(create)


async def _approve(log_id, reviewer, version):
    return await _transaction(lambda db: DailyLogService.approve_daily_log(
        log_id, reviewer, db, expected_version=version))


async def _net(scenario, *, as_of=None, cutoff=None):
    async def read(db):
        return await FactLedgerService.net_quantity(db, work_task_id=scenario.task,
                                                    as_of=as_of, fact_cutoff=cutoff)
    return await _transaction(read)


async def _race(operations):
    """两物理连接/两事务均就绪后再竞争；仅业务冲突记为输家，DB错误直接失败。"""
    barrier = asyncio.Barrier(len(operations))

    async def contender(operation):
        async with database.async_session_factory() as db:
            try:
                await db.execute(text("SET LOCAL statement_timeout = '15s'"))
                await db.execute(text("SET LOCAL lock_timeout = '10s'"))
                identity = (await db.execute(text("SELECT pg_backend_pid(), txid_current()"))).one()
                await barrier.wait()
                try:
                    value = await operation(db)
                except (ConflictException, ValidationException) as exc:
                    await db.rollback()
                    return {"ok": False, "code": exc.code, "message": exc.message,
                            "pid": identity[0], "transaction": identity[1]}
                await db.commit()
                return {"ok": True, "value": value, "pid": identity[0], "transaction": identity[1]}
            except BaseException:
                await db.rollback()
                raise

    results = await asyncio.wait_for(asyncio.gather(*(contender(op) for op in operations)), timeout=30)
    assert len({result["pid"] for result in results}) == len(operations), "concurrency requires independent connections"
    assert len({result["transaction"] for result in results}) == len(operations), "concurrency requires independent transactions"
    return results


def _xer():
    return ("\r\n".join([
        "%T\tPROJECT", "%F\tproj_id\tproj_name", "%R\t1\tSynthetic PG plan",
        "%T\tTASK", "%F\ttask_id\ttask_code\ttask_name\ttarget_work_qty\tqty_unit",
        "%R\tSYN-A\tSYN-A\tSynthetic activity A\t100\tm3",
        "%R\tSYN-B\tSYN-B\tSynthetic activity B\t100\tm3", "%E",
    ]) + "\r\n").encode("utf-8")


def test_pg_normal_approval_withdraw_and_reapproval_preserve_history(pg_scenario):
    scenario = pg_scenario

    async def check():
        log_id, version = await _pending_log(scenario)
        first = await _approve(log_id, scenario.reviewers[0], version)
        assert first["actual_state"] == "published"
        assert first["daily_output_value"] == 250  # 使用任务2.50，而非部位99.00。
        assert (await _net(scenario))[0]["net_quantity"] == Decimal("100")
        withdrawn = await _transaction(lambda db: DailyLogService.correct_approval(
            log_id, "Synthetic withdrawal for quantity correction", scenario.reviewers[0], db))
        assert len(withdrawn["correction"]["reversal_ids"]) == 1
        assert (await _net(scenario))[0]["net_quantity"] == 0

        async def change(db):
            current = await db.get(DailyLog, log_id)
            assert current.status == DailyLogStatus.returned
            assert current.output_value_published_at is None and current.confirmed_facts is None
            assert str(current.approved_by) == scenario.reviewers[0]
            assert current.approved_at is not None  # 原批准信息保留。
            await DailyLogService.update_daily_log(log_id, DailyLogUpdate(quantity_done=80), scenario.creator, db)
            await DailyLogService.submit_daily_log(log_id, scenario.creator, db)
            return int(current.version)

        next_version = await _transaction(change)
        second = await _approve(log_id, scenario.reviewers[1], next_version)
        assert second["actual_entry_id"] != first["actual_entry_id"]
        assert (await _net(scenario))[0]["net_quantity"] == Decimal("80")

        async def inspect(db):
            entries = (await db.execute(select(ActualEntry).where(ActualEntry.source_log_id == log_id))).scalars().all()
            assert len(entries) == 3
            original = next(entry for entry in entries if str(entry.id) == first["actual_entry_id"])
            assert original.kind == ActualEntryKind.original and original.quantity == 100 and original.source_revision == 1
            reversal = next(entry for entry in entries if entry.kind == ActualEntryKind.reversal)
            assert reversal.quantity == -100 and str(reversal.corrects_entry_id) == str(original.id)
            fresh = next(entry for entry in entries if str(entry.id) == second["actual_entry_id"])
            assert fresh.quantity == 80 and fresh.source_revision == next_version
            assert all(entry.source_kind == SourceKind.synthetic for entry in entries)
            signatures = (await db.execute(select(ArchiveSignature).where(
                ArchiveSignature.entity_type == "daily_log", ArchiveSignature.entity_id == log_id))).scalars().all()
            assert len(signatures) >= 2 and len({sig.content_sha256 for sig in signatures}) >= 2
            approvals = (await db.execute(select(OperationLog).where(
                OperationLog.entity_id == log_id, OperationLog.action == "approve"))).scalars().all()
            assert len(approvals) == 2 and {str(row.operator_id) for row in approvals} == set(scenario.reviewers)
            assert await db.scalar(select(func.count()).select_from(OperationLog).where(
                OperationLog.entity_id == log_id, OperationLog.action == "correct_approval")) == 1

        await _transaction(inspect)

    asyncio.run(check())


def test_pg_concurrent_approval_has_one_ledger_signature_and_audit(pg_scenario, monkeypatch):
    scenario = pg_scenario

    async def check():
        log_id, version = await _pending_log(scenario)
        original_readiness = DailyLogService.get_readiness
        both_prechecks = asyncio.Barrier(2)

        async def simultaneous_readiness(current_id, db):
            result = await original_readiness(current_id, db)
            if str(current_id) == log_id:
                await both_prechecks.wait()  # 两方均已读到pending_review，再竞争CAS。
            return result

        monkeypatch.setattr(DailyLogService, "get_readiness", staticmethod(simultaneous_readiness))

        def operation(reviewer):
            async def approve(db):
                result = await DailyLogService.approve_daily_log(log_id, reviewer, db, expected_version=version)
                return {"reviewer": reviewer, "entry": result["actual_entry_id"]}
            return approve

        results = await _race([operation(actor) for actor in scenario.reviewers])
        winners = [result for result in results if result["ok"]]
        losers = [result for result in results if not result["ok"]]
        assert len(winners) == 1 and len(losers) == 1
        assert losers[0]["code"] in (409, 422)
        winner = winners[0]["value"]

        async def inspect(db):
            log = await db.get(DailyLog, log_id)
            assert log.status == DailyLogStatus.submitted and str(log.approved_by) == winner["reviewer"]
            entries = (await db.execute(select(ActualEntry).where(ActualEntry.source_log_id == log_id))).scalars().all()
            signatures = (await db.execute(select(ArchiveSignature).where(
                ArchiveSignature.entity_type == "daily_log", ArchiveSignature.entity_id == log_id))).scalars().all()
            audits = (await db.execute(select(OperationLog).where(
                OperationLog.entity_type == "daily_log", OperationLog.entity_id == log_id,
                OperationLog.action == "approve"))).scalars().all()
            assert len(entries) == len(signatures) == len(audits) == 1
            assert str(entries[0].id) == winner["entry"] and entries[0].quantity == 100
            assert entries[0].source_kind == SourceKind.synthetic
            assert str(entries[0].released_by) == str(signatures[0].signed_by) == str(audits[0].operator_id) == winner["reviewer"]

        await _transaction(inspect)

    asyncio.run(check())


def test_pg_same_hash_concurrent_p6_import_returns_one_snapshot_and_task_ids(pg_scenario):
    scenario = pg_scenario
    raw = _xer()

    async def check():
        def operation(index):
            async def import_plan(db):
                imported = await p6_service.import_xer(db, scenario.project, raw,
                    f"synthetic-concurrent-{index}.xer", scenario.reviewers[index])
                tasks = (await db.execute(select(P6Task).where(P6Task.import_id == imported["id"])
                                         .order_by(P6Task.task_id))).scalars().all()
                return {"snapshot": imported["id"], "tasks": [str(task.id) for task in tasks]}
            return import_plan

        results = await _race([operation(0), operation(1)])
        assert all(result["ok"] for result in results)
        assert results[0]["value"] == results[1]["value"]
        assert len(results[0]["value"]["tasks"]) == 2

        async def inspect(db):
            imports = (await db.execute(select(P6Import).where(P6Import.project_id == scenario.project))).scalars().all()
            tasks = (await db.execute(select(P6Task).where(P6Task.project_id == scenario.project))).scalars().all()
            assert len(imports) == 1 and len(tasks) == 2
            assert imports[0].sha256 == hashlib.sha256(raw).hexdigest()
            assert str(imports[0].id) == results[0]["value"]["snapshot"]
            assert sorted(str(task.id) for task in tasks) == sorted(results[0]["value"]["tasks"])

        await _transaction(inspect)

    asyncio.run(check())


def test_pg_concurrent_mapping_ratios_cannot_exceed_one(pg_scenario):
    scenario = pg_scenario

    async def check():
        async def prepare(db):
            imported = await p6_service.import_xer(db, scenario.project, _xer(), "synthetic-mapping.xer", scenario.reviewers[0])
            tasks = (await db.execute(select(P6Task).where(P6Task.import_id == imported["id"])
                                     .order_by(P6Task.task_id))).scalars().all()
            return imported["id"], [str(task.id) for task in tasks]

        snapshot, activities = await _transaction(prepare)

        def operation(index):
            return lambda db: TaskConfigurationService.map_plan(db, work_task_id=scenario.task,
                p6_task_id=activities[index], allocation_ratio=Decimal("0.6"), actor_id=scenario.reviewers[index],
                note=f"synthetic concurrent mapping {index}")

        results = await _race([operation(0), operation(1)])
        assert sum(result["ok"] for result in results) == 1
        loser = next(result for result in results if not result["ok"])
        assert loser["code"] == 409 and "100%" in loser["message"]

        async def inspect(db):
            mappings = (await db.execute(select(TaskPlanMapping).where(
                TaskPlanMapping.work_task_id == scenario.task, TaskPlanMapping.import_id == snapshot,
                TaskPlanMapping.is_active.is_(True)))).scalars().all()
            assert len(mappings) == 1 and mappings[0].allocation_ratio == Decimal("0.600000")
            assert sum(mapping.allocation_ratio for mapping in mappings) <= 1
            assert await db.scalar(select(func.count()).select_from(OperationLog).where(
                OperationLog.entity_type == "p6_mapping", OperationLog.action == "confirm",
                OperationLog.entity_id.in_(activities))) == 1

        await _transaction(inspect)

    asyncio.run(check())


def test_pg_two_source_logs_on_same_day_each_publish_once(pg_scenario):
    scenario = pg_scenario

    async def check():
        a, va = await _pending_log(scenario, quantity=Decimal("10"))
        b, vb = await _pending_log(scenario, quantity=Decimal("20"))
        first = await _approve(a, scenario.reviewers[0], va)
        second = await _approve(b, scenario.reviewers[1], vb)
        assert first["actual_entry_id"] != second["actual_entry_id"]
        assert (await _net(scenario))[0]["net_quantity"] == 30

        async def replay_and_inspect(db):
            original = await db.get(DailyLog, a)
            replay = await DailyFactService.publish(db, original, scenario.reviewers[0])
            assert str(replay.id) == first["actual_entry_id"]
            rows = (await db.execute(select(ActualEntry).where(ActualEntry.work_task_id == scenario.task))).scalars().all()
            assert len(rows) == 2 and len({row.release_key for row in rows}) == 2
            assert {str(row.source_log_id) for row in rows} == {a, b}
            assert all(row.occurrence_date == DAY_A and row.source_revision == 1
                       and row.source_kind == SourceKind.synthetic for row in rows)
            assert all(row.unit == "m³" and row.unit_price == Decimal("2.50") and row.currency == "NGN" for row in rows)

        await _transaction(replay_and_inspect)
        assert (await _net(scenario))[0]["entry_count"] == 2

    asyncio.run(check())


def test_pg_occurrence_date_and_fact_cutoff_rebuild_pre_correction_history(pg_scenario, monkeypatch):
    scenario = pg_scenario
    time_a = datetime(2026, 9, 29, 13)
    time_b = datetime(2026, 9, 30, 13)
    corrected_at = datetime(2026, 10, 1, 13)
    clock = [time_a]
    # 合成插入时钟：不UPDATE已发布账本，不依赖sleep或墙钟先后。
    monkeypatch.setattr(ledger_models, "utcnow_naive", lambda: clock[0])

    async def check():
        a, va = await _pending_log(scenario, quantity=Decimal("100"), day=DAY_A)
        first = await _approve(a, scenario.reviewers[0], va)
        clock[0] = time_b
        b, vb = await _pending_log(scenario, quantity=Decimal("50"), day=DAY_B)
        await _approve(b, scenario.reviewers[1], vb)
        clock[0] = corrected_at
        correction = await _transaction(lambda db: FactLedgerService.correct_actual_entry(
            db, entry_id=first["actual_entry_id"], reason="synthetic post-cutoff correction",
            corrected_by=scenario.reviewers[0], new_quantity=Decimal("80")))

        # 日期维度过滤发生事实，cutoff维度过滤当时已知事实；两个条件均为<=。
        for day, cutoff, quantity, count in (
            (DAY_A, time_b, Decimal("100"), 1),
            (DAY_B, time_b, Decimal("150"), 2),
            (DAY_A, corrected_at, Decimal("80"), 3),
            (DAY_B, corrected_at, Decimal("130"), 4),
        ):
            rows = await _net(scenario, as_of=day, cutoff=cutoff)
            assert len(rows) == 1 and rows[0]["unit"] == "m³"
            assert rows[0]["net_quantity"] == quantity and rows[0]["entry_count"] == count
        assert await _net(scenario, as_of=DAY_A, cutoff=datetime(2026, 9, 29, 12)) == []

        async def inspect(db):
            rows = (await db.execute(select(ActualEntry).where(ActualEntry.work_task_id == scenario.task))).scalars().all()
            assert len(rows) == 4 and all(row.source_kind == SourceKind.synthetic for row in rows)
            original = await db.get(ActualEntry, first["actual_entry_id"])
            assert original.quantity == 100 and original.released_at == time_a and original.occurrence_date == DAY_A
            reversal = await db.get(ActualEntry, correction["reversal_id"])
            replacement = await db.get(ActualEntry, correction["replacement_id"])
            assert reversal.released_at == replacement.released_at == corrected_at
            assert reversal.occurrence_date == replacement.occurrence_date == DAY_A
            assert reversal.quantity == -100 and replacement.quantity == 80
            assert str(reversal.corrects_entry_id) == str(replacement.corrects_entry_id) == str(original.id)
            assert (await db.get(DailyLog, a)).quantity_done == 100  # 来源旧正文也未被覆盖。

        await _transaction(inspect)

    asyncio.run(check())
