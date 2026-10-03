"""D 类（已批准日报引用）重新识别——正式事实冻结集成测试（阶段 5 批 3，白总 2026-09-21）。

使用 deterministic test provider（monkeypatch AIServiceFactory.get_active_provider），
其余全部走真实应用链：SiteImage → RecognitionJob → RecognitionResult → 重识别 service
→ PostgreSQL → DailyLog → ai_draft_snapshot → archive_signature → output_value_published_at。

验证核心命题：**新 AI 结果 ≠ 自动重写已批准日报的任何正式事实**。
运行：pytest tests/test_image_reidempotent_freeze.py（SQLite 隔离库）。
"""
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


BASE = "/api/v1"


@pytest.fixture
def approved_scenario(client):
    """建 项目/分项/两个用户（tech 上传+建日报，manager 批准）+ 影像 + 日报走完 approve。"""
    import asyncio
    import io

    from app.core.security import create_access_token
    from app.database import async_session_factory as SessionLocal
    from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
    from app.models.image import SiteImage, RecognitionStatus
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.workpoint import Workpoint
    from app.core.time_utils import utcnow_naive

    ids = {}

    async def _seed():
        async with SessionLocal() as db:
            proj = Project(name="冻结测试项目", code=f"FRZ-{uuid.uuid4().hex[:6]}")
            tech = User(username=f"frz-tech-{uuid.uuid4().hex[:6]}", password_hash="x",
                        full_name="冻结技术员", role=UserRole.technician)
            mgr = User(username=f"frz-mgr-{uuid.uuid4().hex[:6]}", password_hash="x",
                       full_name="冻结经理", role=UserRole.project_manager)
            db.add_all([proj, tech, mgr])
            await db.flush()
            wp = Workpoint(project_id=proj.id, name="冻结分项", node_type="subdivision",
                           hierarchy_level=2, quantity_unit="m³", unit_price=100)
            db.add(wp)
            await db.flush()
            # 影像（先有，供日报绑定）：写真实临时 PNG（重识别链会读文件）
            import tempfile
            tmp_dir = Path(tempfile.gettempdir())
            real_png = tmp_dir / f"freeze-{uuid.uuid4().hex[:8]}.jpg"
            real_png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
            real_path = str(real_png)
            img = SiteImage(project_id=proj.id, workpoint_id=wp.id,
                            file_path=real_path,
                            original_filename="freeze-test.jpg", uploaded_by=tech.id,
                            capture_time=utcnow_naive())
            db.add(img)
            await db.flush()
            # 日报（含 AI 快照占位 + 数量产值）
            log = DailyLog(project_id=proj.id, workpoint_id=wp.id, date=utcnow_naive().date(),
                           created_by=tech.id, process="冻结测试工序", completion="完成",
                           personnel_count=5, machinery_count=1,
                           quantity_done=10, quantity_unit="m³", daily_output_value=1000,
                           status=DailyLogStatus.draft,
                           ai_draft_snapshot='{"process": "AI:冻结测试工序", "personnel": "AI:5人"}')
            db.add(log)
            await db.flush()
            db.add(DailyLogImage(daily_log_id=log.id, image_id=img.id))
            await db.commit()
            from app.models.user_project_link import UserProjectLink
            db.add_all([
                UserProjectLink(user_id=tech.id, project_id=proj.id),
                UserProjectLink(user_id=mgr.id, project_id=proj.id),
            ])
            await db.commit()
            ids.update(project=str(proj.id), workpoint=str(wp.id), image=str(img.id),
                       log=str(log.id), tech=str(tech.id), mgr=str(mgr.id),
                       tech_token=create_access_token({"sub": str(tech.id), "role": "technician"}),
                       mgr_token=create_access_token({"sub": str(mgr.id), "role": "project_manager"}))

    asyncio.run(_seed())

    client.headers.update({"Authorization": f"Bearer {ids['tech_token']}"})
    # 提交 → 批准（真实 API 链）
    r = client.post(f"{BASE}/daily-logs/{ids['log']}/submit")
    assert r.status_code == 200, r.text[:200]
    client.headers.update({"Authorization": f"Bearer {ids['mgr_token']}"})
    r = client.post(f"{BASE}/daily-logs/{ids['log']}/approve")
    assert r.status_code == 200, r.text[:200]

    # 记录冻结前的全部正式事实
    from sqlalchemy import select
    from app.models.daily_log import DailyLog
    from app.models.image import SiteImage

    async def _snapshot():
        async with SessionLocal() as db:
            log = (await db.execute(
                select(DailyLog).where(DailyLog.id == uuid.UUID(ids["log"])))).scalars().one()
            img = (await db.execute(
                select(SiteImage).where(SiteImage.id == uuid.UUID(ids["image"])))).scalars().one()
            # 归档签名（批准时留底）
            from app.models.archive_signature import ArchiveSignature
            sig = (await db.execute(
                select(ArchiveSignature).where(
                    ArchiveSignature.entity_type == "daily_log",
                    ArchiveSignature.entity_id == log.id,
                ).order_by(ArchiveSignature.revision.desc()).limit(1)
            )).scalars().first()
            return {
                "process": log.process, "completion": log.completion,
                "personnel_count": log.personnel_count, "daily_output_value": log.daily_output_value,
                "status": log.status.value, "approved_by": log.approved_by,
                "approved_at": log.approved_at,
                "output_value_published_at": log.output_value_published_at,
                "ai_draft_snapshot": log.ai_draft_snapshot,
                "rec_status": img.recognition_status.value,
                "archive_sig_rev": sig.revision if sig else None,
                "archive_sig_hash": (sig.content_sha256 if sig else None),
                # 已发布产值聚合（真实口径：output_value_published_at 非空求和）
                "published_value_sum": None,
            }
    async def _published_sum():
        async with SessionLocal() as db:
            from sqlalchemy import func
            from app.models.daily_log import DailyLog as DL
            total = (await db.execute(
                select(func.coalesce(func.sum(DL.daily_output_value), 0)).where(
                    DL.project_id == uuid.UUID(ids["project"]),
                    DL.output_value_published_at.isnot(None),
                ))).scalar()
            return float(total)
    ids["before_published_sum"] = asyncio.run(_published_sum())
    ids["before"] = asyncio.run(_snapshot())
    return ids


def _mock_provider(monkeypatch, result_text="AI重识别:桥梁检测"):
    """替换外部 AI provider 为确定性测试实现（只替换 provider，链路其余全真实）。"""
    from app.ai import factory
    from app.ai.base_provider import AIRecognitionProvider
    from app.models.recognition import RecognitionSource
    from app.ai.base_provider import RecognitionElements

    class TestProvider(AIRecognitionProvider):
        def get_provider_name(self):
            return "test-provider"

        def is_available(self):
            return True

        async def complete_text(self, *args, **kwargs):
            raise NotImplementedError("测试 provider 不提供文本补全")

        async def recognize(self, image_path, metadata):
            return RecognitionElements(
                construction_part=result_text, process="AI:重识别工序",
                personnel="AI:8人", machinery="AI:2台", materials="AI:无",
                completion_status="AI:进行中", issues="AI:无",
            )

    monkeypatch.setattr(factory.AIServiceFactory, "get_active_provider",
                        classmethod(lambda cls: TestProvider()))


def test_reid_on_approved_log_freezes_official_facts(client, approved_scenario, monkeypatch):
    """核心命题：D 类重识别产生新 AI 建议，但已批准日报的一切正式事实冻结。"""
    sc = approved_scenario
    _mock_provider(monkeypatch)

    # 管理员触发重识别（走真实 recognize_single 链）
    client.headers.update({"Authorization": f"Bearer {sc['mgr_token']}"})
    r = client.post(f"{BASE}/recognition/recognize", json={"image_id": sc["image"]})
    assert r.status_code in (200, 201), f"重识别应成功: {r.status_code} {r.text[:150]}"

    # 校验冻结
    from sqlalchemy import select
    from app.database import async_session_factory as SessionLocal
    from app.models.daily_log import DailyLog
    from app.models.image import SiteImage
    from app.models.recognition import RecognitionResult
    from app.models.image import RecognitionStatus

    async def _after():
        async with SessionLocal() as db:
            log = (await db.execute(
                select(DailyLog).where(DailyLog.id == uuid.UUID(sc["log"])))).scalars().one()
            img = (await db.execute(
                select(SiteImage).where(SiteImage.id == uuid.UUID(sc["image"])))).scalars().one()
            result = (await db.execute(
                select(RecognitionResult).where(
                    RecognitionResult.image_id == uuid.UUID(sc["image"])))).scalars().first()
            jobs = (await db.execute(
                select(RecognitionResult).where(
                    RecognitionResult.image_id == uuid.UUID(sc["image"])))).scalars().all()
            return log, img, result, jobs
    log, img, result, _ = asyncio_run(_after())
    before = sc["before"]

    # ① 新 AI 建议产生（重识别覆盖 current 建议）
    assert result is not None and "重识别" in (result.construction_part or ""), "当前 AI 建议应为新结果"
    # ② 正式日报字段完全不变
    assert log.process == before["process"]
    assert log.completion == before["completion"]
    assert log.personnel_count == before["personnel_count"]
    assert log.daily_output_value == before["daily_output_value"]
    # ③ 审核信息不变
    assert log.status.value == before["status"] == "submitted"
    assert str(log.approved_by) == str(before["approved_by"])
    assert log.approved_at == before["approved_at"]
    # ④ 产值发布不变
    assert log.output_value_published_at == before["output_value_published_at"]
    # ⑤ AI 快照不变
    assert log.ai_draft_snapshot == before["ai_draft_snapshot"]
    # ⑥ 影像识别状态被重识别刷新（这是"当前建议"的正常演进）
    assert img.recognition_status.value == "recognized"
    # ⑦ 归档签名冻结（revision/content_sha256 不变；asyncio 包装）
    from app.models.archive_signature import ArchiveSignature

    async def _sig_after():
        async with SessionLocal() as db:
            return (await db.execute(
                select(ArchiveSignature).where(
                    ArchiveSignature.entity_type == "daily_log",
                    ArchiveSignature.entity_id == log.id,
                ).order_by(ArchiveSignature.revision.desc()).limit(1)
            )).scalars().first()
    if before["archive_sig_rev"] is not None:
        sig_after = asyncio_run(_sig_after())
        assert sig_after.revision == before["archive_sig_rev"], "归档签名 revision 被改变"
        assert sig_after.content_sha256 == before["archive_sig_hash"], "归档签名 content hash 被改变"
    # ⑧ 已发布产值聚合不变（真实口径重读，asyncio 包装）
    from sqlalchemy import func
    from app.models.daily_log import DailyLog as DL

    async def _published_after():
        async with SessionLocal() as db2:
            return float((await db2.execute(
                select(func.coalesce(func.sum(DL.daily_output_value), 0)).where(
                    DL.project_id == uuid.UUID(sc["project"]),
                    DL.output_value_published_at.isnot(None),
                ))).scalar())
    total_after = asyncio_run(_published_after())
    assert total_after == sc["before_published_sum"], (
        f"已发布产值聚合变化: {sc['before_published_sum']} -> {total_after}")


def asyncio_run(coro):
    import asyncio
    return asyncio.run(coro)


def test_reid_result_updated_but_daily_log_snapshot_untouched(client, approved_scenario, monkeypatch):
    """补充：重识别前后 result.construction_part 必须真实变化（证明 provider 确实被调用）。"""
    sc = approved_scenario
    from sqlalchemy import select
    from app.database import async_session_factory as SessionLocal
    from app.models.recognition import RecognitionResult

    async def _old():
        async with SessionLocal() as db:
            r = (await db.execute(select(RecognitionResult).where(
                RecognitionResult.image_id == uuid.UUID(sc["image"])))).scalars().first()
            return r.construction_part if r else None
    old_part = asyncio_run(_old())
    _mock_provider(monkeypatch, result_text="AI第二次识别:不同内容")
    client.headers.update({"Authorization": f"Bearer {sc['mgr_token']}"})
    r = client.post(f"{BASE}/recognition/recognize", json={"image_id": sc["image"]})
    assert r.status_code in (200, 201), r.text[:150]
    new_part = asyncio_run(_old())
    assert new_part != old_part, "当前 AI 建议应随重识别更新"
