"""T11 AI 观察、证据引用与确认的行为测试。

依据 01 §8 与 R03/R04/R16。覆盖：
只追加（重识别不改旧观察）、字段级证据引用、充分性/矛盾只作建议、
确认前不得进入实绩、不编置信度、失败留痕、拒绝后可人工通路继续、被正式记录引用后不可改。
"""
import asyncio
import uuid
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.exceptions import ConflictException, NotFoundException, ValidationException
from app.database import async_session_factory
from app.main import app
from app.models.ai_observation import AIObservation, ObservationFieldConfirmation, ObservationStatus
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.project import Project
from app.models.recognition_job import RecognitionJob
from app.models.user import User, UserRole
from app.services.ai_observation_service import AIObservationService


def test_normal_recognition_keeps_attempts_and_referenced_confirmation(monkeypatch, tmp_path):
    """正常识别入口保存历史；引用后确认不可改，重识别及失败均不改旧依据。"""
    import hashlib
    import json
    from app.ai.base_provider import RecognitionElements
    from app.ai.factory import AIServiceFactory, AIServiceUnavailable
    from app.ai.json_guard import RecognitionParseError
    from app.models.image import SiteImage
    from app.models.recognition import RecognitionResult
    from app.models.workpoint import Workpoint
    from app.services.recognition_service import RecognitionService

    class Provider:
        model = "isolated-test-model"
        calls = 0

        def get_provider_name(self):
            return "isolated-provider"

        async def recognize(self, _path, _metadata):
            self.calls += 1
            if self.calls == 3:
                raise RecognitionParseError("isolated-format-error")
            return RecognitionElements(process=f"attempt-{self.calls}", rationale="visible test fixture")

    provider = Provider()
    monkeypatch.setattr(AIServiceFactory, "get_active_provider", lambda: provider)
    path = tmp_path / "isolated-image.jpg"
    path.write_bytes(b"isolated-image-fixture")

    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            wp = Workpoint(project_id=project_id, name="AI history", code=uuid.uuid4().hex,
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            image = SiteImage(project_id=project_id, workpoint_id=wp.id, file_path=str(path),
                              original_filename="isolated.jpg", uploaded_by=admin_id)
            log = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 10, 1),
                           created_by=admin_id, status=DailyLogStatus.draft)
            db.add_all([image, log])
            await db.flush()
            await RecognitionService.recognize_single(str(image.id), db)
            first = (await db.execute(select(AIObservation).where(
                AIObservation.primary_image_id == image.id))).scalar_one()
            assert first.attempt == 1
            assert json.loads(first.fields)["process"] == "attempt-1"
            assert json.loads(first.field_citations)["process"] == [str(image.id)]
            assert json.loads(first.field_citations)["quantity_done"] == []
            assert json.loads(first.input_image_sha256)[str(image.id)] == hashlib.sha256(path.read_bytes()).hexdigest()
            assert first.provider == "isolated-provider"
            await AIObservationService.confirm_fields(
                db, observation_id=str(first.id), actor_id=admin_id,
                decisions=[{"field_key": "process", "confirmed_value": "human-reviewed"}],
            )
            await AIObservationService.reference_from_daily_log(
                db, observation_id=str(first.id), daily_log_id=str(log.id),
            )
            await db.commit()
            with pytest.raises(ConflictException, match="确认记录不可覆盖"):
                await AIObservationService.confirm_fields(
                    db, observation_id=str(first.id), actor_id=admin_id,
                    decisions=[{"field_key": "process", "confirmed_value": "overwritten"}],
                )
            await RecognitionService.recognize_single(str(image.id), db)
            await db.commit()
            with pytest.raises(AIServiceUnavailable):
                await RecognitionService.recognize_single(str(image.id), db)
            rows = (await db.execute(select(AIObservation).where(
                AIObservation.primary_image_id == image.id).order_by(AIObservation.attempt))).scalars().all()
            assert len(rows) == 3
            assert [r.attempt for r in rows] == [1, 2, 3]
            assert json.loads(rows[0].fields)["process"] == "attempt-1"
            assert json.loads(rows[1].fields)["process"] == "attempt-2"
            assert rows[2].status == ObservationStatus.failed
            assert rows[2].failure_code == "AI_OUTPUT_UNPARSABLE"
            assert rows[2].fields is None
            confirmations = await AIObservationService.confirmed_values(db, str(first.id))
            assert confirmations["process"]["value"] == "human-reviewed"
            current = (await db.execute(select(RecognitionResult).where(
                RecognitionResult.image_id == image.id))).scalar_one()
            assert current.process == "attempt-2"

    asyncio.run(run())


@pytest.fixture(scope="module", autouse=True)
def _prepare_tables():
    from tests.test_workpoint_tree import login
    with TestClient(app) as client:
        login(client, "admin", "admin123")
        yield


async def _ctx():
    """建项目 + 一个业主用户，返回 (project_id, admin_id)。

    识别作业在各用例内单独建（需要先有影像，`recognition_jobs.image_id` 非空）。
    """
    async with async_session_factory() as db:
        admin = (await db.execute(select(User).where(User.role == UserRole.admin))).scalars().first()
        project = Project(
            name=f"T11-{uuid.uuid4().hex[:6]}", code=f"T11-{uuid.uuid4().hex[:6]}",
            status="active", is_active=True,
        )
        db.add(project)
        await db.commit()
        return str(project.id), str(admin.id)


async def _job_with_image(db, project_id: str, admin_id: str, attempt: int = 1) -> RecognitionJob:
    """建一张影像 + 一个识别作业（`recognition_jobs.image_id` 非空）。"""
    from app.models.image import SiteImage

    image = SiteImage(
        project_id=project_id, workpoint_id=None, file_path=f"t11/{uuid.uuid4().hex}.jpg",
        original_filename="t11.jpg", uploaded_by=admin_id,
    )
    db.add(image)
    await db.flush()
    job = RecognitionJob(
        project_id=project_id, image_id=image.id, created_by=admin_id, attempt=attempt,
    )
    db.add(job)
    await db.flush()
    return job


def _fields():
    return {
        "construction_part": "路基 K1+200",
        "process": "级配碎石摊铺",
        "personnel_count": 12,
        "machinery_count": 3,
        "quantity_done": 200,
    }


def test_record_attempt_is_append_only():
    """同一 job 重复上报返回同一行；新 job（重试）产生**新**观察，旧的不被覆盖。"""
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job_a = await _job_with_image(db, project_id, admin_id, attempt=1)
            job_b = await _job_with_image(db, project_id, admin_id, attempt=2)
            image_id = str(job_a.image_id)

            first = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job_a.id), attempt=1,
                fields=_fields(),
                field_citations={"process": [image_id], "quantity_done": [image_id]},
                rationale="画面可见级配碎石摊铺与压路机",
                sufficiency={"level": "partial", "missing": ["quantity_unit"]},
                contradictions=[{"kind": "unit_missing", "note": "未见单位说明"}],
                input_images=[{"id": image_id, "sha256": "a" * 64}],
            )
            await db.commit()
            replay = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job_a.id), attempt=1, fields={"process": "被覆盖了吗"},
            )
            await db.commit()
            assert str(replay.id) == str(first.id)

            second = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job_b.id), attempt=2, fields=_fields(),
            )
            await db.commit()
            assert str(second.id) != str(first.id)
            total = await db.scalar(
                select(func.count()).select_from(AIObservation).where(AIObservation.project_id == project_id)
            )
            assert total == 2, "重识别必须新增观察，不得覆盖旧观察"

            # 旧观察内容未变
            await db.refresh(first)
            assert first.fields and "路基" in first.fields
    asyncio.run(run())


def test_field_citations_and_no_fabricated_confidence():
    """字段级引用落库；模型没给置信度就不写（本表没有置信度列，是刻意的）。"""
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            image_id = str(job.image_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id),
                fields=_fields(),
                field_citations={"process": [image_id], "personnel_count": []},
                input_images=[{"id": image_id, "sha256": "c" * 64}],
            )
            await db.commit()
            data = AIObservationService.to_dict(observation)
            assert data["field_citations"]["process"] == [image_id]
            assert data["field_citations"]["personnel_count"] == [], "无证据的字段必须是空引用而不是省略"
            assert "confidence" not in data, "不得输出编造的置信度"
            assert data["input_image_sha256"][image_id] == "c" * 64
    asyncio.run(run())


def test_sufficiency_and_contradictions_are_advisory_only():
    """充分性/矛盾只作建议：确认前不得进入实绩（quantity 门禁会拒绝）。"""
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), fields=_fields(),
                sufficiency={"level": "sufficient", "missing": []},
                contradictions=[{"kind": "conflict", "note": "与昨日计划不一致"}],
            )
            await db.commit()
            with pytest.raises(ValidationException, match="尚未经人工确认"):
                await AIObservationService.assert_quantity_releasable(db, str(observation.id))
            data = AIObservationService.to_dict(observation)
            assert data["sufficiency"]["level"] == "sufficient"
            assert data["contradictions"][0]["kind"] == "conflict"
            assert data["status"] == "pending", "建议不得把状态推进为已确认"
    asyncio.run(run())


def test_confirmation_tracks_modification_and_unknown():
    """确认记录修改痕迹；'无法判断'与'填 0'严格区分。"""
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), fields=_fields(),
            )
            await db.flush()
            result = await AIObservationService.confirm_fields(
                db, observation_id=str(observation.id), actor_id=admin_id,
                decisions=[
                    {"field_key": "process", "confirmed_value": "级配碎石摊铺（人工核定）"},
                    {"field_key": "quantity_unit", "confirmed_value": "m3"},
                    {"field_key": "machinery_count", "unknown": True, "note": "画面遮挡看不清"},
                ],
            )
            await db.commit()
            assert result["status"] == "confirmed"
            assert result["confirmed_values"]["process"] == "级配碎石摊铺（人工核定）"
            assert result["modified_fields"] == ["process"] or "process" in result["modified_fields"]
            assert result["unknown_fields"] == ["machinery_count"]

            rows = (await db.execute(
                select(ObservationFieldConfirmation).where(
                    ObservationFieldConfirmation.observation_id == observation.id
                )
            )).scalars().all()
            by_key = {row.field_key: row for row in rows}
            assert by_key["process"].is_modified is True
            # AI 没提过该字段（ai_value=None），人工补上 → 也记为"人工修改过"，
            # 否则"AI 字段修改率"会漏掉全部补充字段。
            assert by_key["quantity_unit"].is_modified is True
            assert by_key["quantity_unit"].ai_value is None, "AI 没提过该字段，ai_value 留空以便区分补充"
            assert by_key["machinery_count"].unknown is True
            assert by_key["machinery_count"].confirmed_value is None, "无法判断不得写成 0"

            # 缺值又不标 unknown：拒绝
            with pytest.raises(ValidationException, match="既未给确认值也未标记"):
                await AIObservationService.confirm_fields(
                    db, observation_id=str(observation.id), actor_id=admin_id,
                    decisions=[{"field_key": "personnel_count"}],
                )
    asyncio.run(run())


def test_quantity_gate_requires_confirmed_unit_and_value():
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), fields=_fields(),
            )
            await db.flush()
            # 只确认数量、不确认单位 → 仍不可发布
            await AIObservationService.confirm_fields(
                db, observation_id=str(observation.id), actor_id=admin_id,
                decisions=[{"field_key": "quantity_done", "confirmed_value": "200"}],
            )
            with pytest.raises(ValidationException, match="单位未确认"):
                await AIObservationService.assert_quantity_releasable(db, str(observation.id))
            await AIObservationService.confirm_fields(
                db, observation_id=str(observation.id), actor_id=admin_id,
                decisions=[{"field_key": "quantity_unit", "confirmed_value": "m3"}],
            )
            released = await AIObservationService.assert_quantity_releasable(db, str(observation.id))
            assert released == {"quantity_done": "200", "quantity_unit": "m3"}
    asyncio.run(run())


def test_unknown_quantity_cannot_be_released():
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), fields=_fields(),
            )
            await db.flush()
            await AIObservationService.confirm_fields(
                db, observation_id=str(observation.id), actor_id=admin_id,
                decisions=[
                    {"field_key": "quantity_done", "unknown": True},
                    {"field_key": "quantity_unit", "confirmed_value": "m3"},
                ],
            )
            with pytest.raises(ValidationException, match="无法判断"):
                await AIObservationService.assert_quantity_releasable(db, str(observation.id))
    asyncio.run(run())


def test_failure_is_recorded_not_disguised():
    """模型失败必须留痕为 failed，而不是伪造成空结果。"""
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id),
                failure_code="ai_unavailable", failure_reason="未配置密钥",
            )
            await db.commit()
            assert observation.status == ObservationStatus.failed
            data = AIObservationService.to_dict(observation)
            assert data["status"] == "failed"
            assert data["failure_code"] == "ai_unavailable"
            assert data["fields"] == {}, "失败不得留下编造的字段"
            with pytest.raises(ConflictException, match="没有可确认字段"):
                await AIObservationService.confirm_fields(
                    db, observation_id=str(observation.id), actor_id=admin_id,
                    decisions=[{"field_key": "process", "confirmed_value": "x"}],
                )
    asyncio.run(run())


def test_rejected_cannot_be_confirmed_and_reason_required():
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), fields=_fields(),
            )
            await db.flush()
            with pytest.raises(ValidationException, match="必须写明原因"):
                await AIObservationService.reject(
                    db, observation_id=str(observation.id), reason="  ", actor_id=admin_id,
                )
            await AIObservationService.reject(
                db, observation_id=str(observation.id), reason="识别内容与现场不符", actor_id=admin_id,
            )
            with pytest.raises(ConflictException, match="判定不可用"):
                await AIObservationService.confirm_fields(
                    db, observation_id=str(observation.id), actor_id=admin_id,
                    decisions=[{"field_key": "process", "confirmed_value": "x"}],
                )
    asyncio.run(run())


def test_referenced_observation_is_locked():
    """被正式记录引用后：不得改挂别的日报，也不得标记为不可用（要走更正流程）。"""
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T11 分项", code=f"T11-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            log_a = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 9, 1),
                             created_by=admin_id, status=DailyLogStatus.draft, process="p", completion="c")
            log_b = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 9, 2),
                             created_by=admin_id, status=DailyLogStatus.draft, process="p", completion="c")
            db.add_all([log_a, log_b])
            await db.flush()
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), fields=_fields(),
            )
            await db.flush()
            await AIObservationService.reference_from_daily_log(
                db, observation_id=str(observation.id), daily_log_id=str(log_a.id),
            )
            await db.commit()

            with pytest.raises(ConflictException, match="已被另一条日报引用"):
                await AIObservationService.reference_from_daily_log(
                    db, observation_id=str(observation.id), daily_log_id=str(log_b.id),
                )
            with pytest.raises(ConflictException, match="已被正式记录引用"):
                await AIObservationService.reject(
                    db, observation_id=str(observation.id), reason="想删掉", actor_id=admin_id,
                )
    asyncio.run(run())


def test_failed_observation_cannot_be_referenced():
    async def run():
        project_id, admin_id = await _ctx()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T11B 分项", code=f"T11B-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            log = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 9, 3),
                           created_by=admin_id, status=DailyLogStatus.draft, process="p", completion="c")
            db.add(log)
            await db.flush()
            job = await _job_with_image(db, project_id, admin_id)
            observation = await AIObservationService.record_attempt(
                db, project_id=project_id, job_id=str(job.id), failure_code="timeout",
            )
            await db.flush()
            with pytest.raises(ConflictException, match="失败的识别观察不能被正式记录引用"):
                await AIObservationService.reference_from_daily_log(
                    db, observation_id=str(observation.id), daily_log_id=str(log.id),
                )
    asyncio.run(run())


def test_missing_observation_is_not_found():
    async def run():
        async with async_session_factory() as db:
            with pytest.raises(NotFoundException):
                await AIObservationService.get_observation(db, str(uuid.uuid4()))
    asyncio.run(run())
