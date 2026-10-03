"""内容签名留底测试 —— 「数据怎么保证没被改过」

## 为什么要锁死这几条行为

留底签名是回答评委必答题「你怎么证明这份日报自批准后没被改过」的唯一手段。
它有两个容易做错的地方，都必须用测试钉住：

1. **哈希不能覆盖会流转的系统字段**（status / updated_at / approved_*）：
   否则日报走一遍 草稿→待复核→已批准，哈希天天变，
   "校验不一致"成了狼来了，真正的篡改反而被噪音淹没。
2. **篡改不能被合法操作洗白**：
   若只在改完内容后补一条新修订签名，那么"先绕过系统直接改库、再触发任意一次
   合法操作（哪怕只补绑一张影像）"就会把脏内容签成最新版。
   → 因此任何修改之前必须先重算哈希比对，不一致就**拒绝本次修改**。

本测试同时覆盖：批准即签署、直改库必被检出、检出后禁止继续修改、
合法补证据只追加修订号（不覆盖历史）、项目级覆盖率统计。
"""
import asyncio
import pytest
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.exceptions import ValidationException
from app.database import Base
from app.models.archive_signature import ArchiveSignature
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.archive_service import ArchiveService, ENTITY_DAILY_LOG
from app.core.exceptions import ForbiddenException
from app.services.daily_log_service import DailyLogService
from app.core.time_utils import utcnow_naive


async def _seed(db, with_image: bool = True):
    project = Project(name="留底测试", code="ARCH-QA")
    user = User(
        username="arch-qa", password_hash="x", full_name="QA",
        role=UserRole.project_manager,
    )
    creator = User(username="arch-creator", password_hash="x", full_name="编制人", role=UserRole.technician)
    db.add_all([project, user, creator])
    await db.flush()
    workpoint = Workpoint(
        project_id=project.id, name="路基填筑", node_type="subdivision",
        hierarchy_level=2, quantity_unit="m³",
    )
    db.add(workpoint)
    await db.flush()
    log = DailyLog(
        project_id=project.id, workpoint_id=workpoint.id, date=date.today(),
        created_by=creator.id, process="分层填筑", completion="完成当日作业面",
        personnel_count=8, machinery_count=2, quantity_done=120, quantity_unit="m³",
        daily_output_value=1000, status=DailyLogStatus.draft,
    )
    db.add(log)
    await db.flush()
    if with_image:
        image = SiteImage(
            project_id=project.id, workpoint_id=workpoint.id, file_path="qa.jpg",
            original_filename="qa.jpg", uploaded_by=user.id,
            capture_time=utcnow_naive(),
        )
        db.add(image)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
        await db.flush()
    return project, user, log


def _new_engine():
    return create_async_engine("sqlite+aiosqlite:///:memory:")


def test_sign_on_approve_and_verify_intact():
    asyncio.run(_sign_on_approve_and_verify_intact())


async def _sign_on_approve_and_verify_intact():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        _project, user, log = await _seed(db)
        assert await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id)) is None, (
            "草稿阶段不应有留底签名（签名是批准动作的一部分）"
        )

        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        assert await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id)) is None, (
            "提交只是写完，不构成留底"
        )

        result = await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        await db.refresh(log)
        sig = await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id))
        assert sig is not None, "批准必须产生留底签名"
        assert sig.revision == 1
        assert result["signature"]["signed"] is True

        check = await ArchiveService.verify(db, log)
        assert check["status"] == "intact", "刚批准的内容必须与留底一致"

        # 改状态字段（走服务层正常流转）不应让哈希失效
        log.status = DailyLogStatus.pending_review
        await db.flush()
        again = await ArchiveService.verify(db, log)
        assert again["status"] == "intact", (
            "status 等系统字段不参与哈希，状态流转不应导致误报篡改"
        )

    await engine.dispose()


def test_direct_db_edit_is_detected_and_blocks_further_edit():
    asyncio.run(_direct_db_edit_is_detected_and_blocks_further_edit())


async def _direct_db_edit_is_detected_and_blocks_further_edit():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        _project, user, log = await _seed(db)
        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        await db.refresh(log)
        assert (await ArchiveService.verify(db, log))["status"] == "intact"

        # 绕过服务层直接改库（模拟有人直连数据库篡改产值）
        await db.execute(
            update(DailyLog).where(DailyLog.id == log.id).values(daily_output_value=999999)
        )
        await db.flush()
        await db.refresh(log)

        check = await ArchiveService.verify(db, log)
        assert check["status"] == "tampered", "直接改库必须被检出"
        assert check["recorded_sha256"] != check["current_sha256"]

        # 关键：检出后必须**拒绝**任何后续修改，否则篡改会被"补绑影像"洗白。
        # 2026-09-22 起 approved 普通 bind 已被状态闸门整体 403；因此直接验证
        # 完整性闸门本身（它是未来「更正流程」的强制前置）仍然阻断篡改内容。
        with pytest.raises((ValidationException, ForbiddenException), match="留底签名不一致"):
            await DailyLogService._assert_approved_content_intact(db, log)

        # 并确认：状态闸门同样拦住了“补绑影像”这条洗白路径
        with pytest.raises(ForbiddenException):
            await DailyLogService.bind_images(str(log.id), [], db, str(user.id))

        # 也应拒绝解绑（状态闸门：已批准正式证据冻结）
        with pytest.raises(ForbiddenException):
            await DailyLogService.unbind_image(str(log.id), str(uuid.uuid4()), db, str(user.id))

        # 恢复内容后应重新回到 intact，且没有被偷偷追加修订号
        await db.execute(
            update(DailyLog).where(DailyLog.id == log.id).values(daily_output_value=1000)
        )
        await db.flush()
        await db.refresh(log)
        restored = await ArchiveService.verify(db, log)
        assert restored["status"] == "intact", "恢复原内容后应判定为一致"
        assert restored["revision"] == 1, "被拒的修改不应产生新修订号"

    await engine.dispose()


def test_legit_evidence_add_appends_revision_without_overwriting():
    asyncio.run(_legit_evidence_add_appends_revision_without_overwriting())


async def _legit_evidence_add_appends_revision_without_overwriting():
    """2026-09-22 白总裁决变更：approved 日报**普通接口禁止追加证据**（403）。

    原断言（合法补证据 → revision+1）描述的是"重新签名为普通编辑许可"的旧行为，
    已按裁决移除：复核人批准时看到的证据集合必须冻结；重新签名能力保留给未来
    「更正/修订流程」使用，不作为普通编辑许可。
    """
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, user, log = await _seed(db)
        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        await db.refresh(log)
        first = await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id))

        extra = SiteImage(
            project_id=project.id, workpoint_id=log.workpoint_id, file_path="qa2.jpg",
            original_filename="qa2.jpg", uploaded_by=user.id,
            capture_time=utcnow_naive(),
        )
        db.add(extra)
        await db.flush()

        with pytest.raises(ForbiddenException, match="已冻结"):
            await DailyLogService.bind_images(str(log.id), [str(extra.id)], db, str(user.id))

        after = await ArchiveService.get_latest(db, ENTITY_DAILY_LOG, str(log.id))
        assert after.revision == first.revision, "被拒绝的追加不得改变修订号"
        assert after.content_sha256 == first.content_sha256, "被拒绝的追加不得改变哈希"
        assert (await ArchiveService.verify(db, log))["status"] == "intact"

        history = await ArchiveService.history(db, ENTITY_DAILY_LOG, str(log.id))
        assert [h["revision"] for h in history] == [first.revision], (
            "普通接口被拒绝后，正式留底签名集合不得增加"
        )
        assert history[0]["sha256"] == first.content_sha256

        count = (await db.execute(
            ArchiveSignature.__table__.select().where(
                ArchiveSignature.entity_type == ENTITY_DAILY_LOG
            )
        )).all()
        assert len(count) == 1

        # 更正机制能力仍保留：直接调用 ArchiveService.sign 追加修订（模拟未来「更正流程」），
        # 验证历史不被覆盖、降序返回 —— 能力在，但不由普通 CRUD 触发。
        log.process = "更正流程模拟：工序已更正"  # 签名覆盖业务字段，需改业务字段才产生新修订
        await db.flush()
        await ArchiveService.sign(db, log, str(user.id), note="模拟更正流程")
        history2 = await ArchiveService.history(db, ENTITY_DAILY_LOG, str(log.id))
        assert [h["revision"] for h in history2] == [first.revision + 1, first.revision], (
            "更正流程追加修订时历史必须保留并可降序追溯"
        )
        assert history2[1]["sha256"] == first.content_sha256, "旧修订哈希不得被覆盖"

    await engine.dispose()


def test_hash_is_independent_of_python_numeric_type():
    """同一内容，内存对象与库读回对象必须算出**同一个**哈希。

    ⚠️ 这是踩过的真实缺陷：写入时对象里是 `int 120` / `float 1000.0`，
    数据库读回来是 `Decimal('120')` / `Decimal('1000.00')`。
    早期实现按类型分别格式化（Decimal 转字符串、int 原样留数字），
    于是同一份未改动的内容会算出两个哈希 —— 批准后每次重新校验都误报"被篡改"。

    这类缺陷的危害不是漏报而是**误报**：一旦变成狼来了，真篡改就被淹没。
    """
    asyncio.run(_hash_is_independent_of_python_numeric_type())


async def _hash_is_independent_of_python_numeric_type():
    from decimal import Decimal as D

    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        _project, user, log = await _seed(db)
        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)
        # 不 refresh：此时对象上还是写入时的 int/float
        in_memory = await ArchiveService.compute_signature(db, log)

        await db.refresh(log)  # 从库里读回：Numeric 列变成 Decimal
        from_db = await ArchiveService.compute_signature(db, log)

        assert in_memory["sha256"] == from_db["sha256"], (
            "内存对象与库读回对象算出的哈希不一致 —— 会导致每次校验都误报篡改"
        )
        assert (await ArchiveService.verify(db, log))["status"] == "intact"

    # 直接对规范化函数做类型等价性检查（120 / 120.0 / Decimal('120.00') 必须同值）
    from app.services.archive_service import _norm_value
    for value in (120, 120.0, D("120"), D("120.00"), D("1.2E+2")):
        assert _norm_value("quantity_done", value) == "120", f"{value!r} 规范化结果不稳定"
    assert _norm_value("quantity_done", 0) == "0"
    assert _norm_value("quantity_done", -0.0) == "0"
    assert _norm_value("daily_output_value", 1000.5) == "1000.5"

    await engine.dispose()


def test_summary_reports_project_level_coverage():
    asyncio.run(_summary_reports_project_level_coverage())


async def _summary_reports_project_level_coverage():
    engine = _new_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)

    async with Session() as db:
        project, user, log = await _seed(db)
        await DailyLogService.submit_daily_log(str(log.id), str(user.id), db)
        await DailyLogService.approve_daily_log(str(log.id), str(user.id), db)

        blank = await ArchiveService.summary(db, str(uuid.uuid4()))
        assert blank["total"] == 0 and blank["coverage_percent"] == 0.0, "空项目不应报 100%"

        stats = await ArchiveService.summary(db, str(project.id))
        assert stats["total"] == 1
        assert stats["intact"] == 1
        assert stats["tampered"] == 0
        assert stats["unsigned"] == 0
        assert stats["coverage_percent"] == 100.0

    await engine.dispose()
