"""J03 真路由 + 内存库 + 当场生成原件 + 单请求多图替身，无真实模型或业务数据。"""
import asyncio
import hashlib
import io
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app.ai.base_provider import UnsupportedMultimodalError
from app.ai.factory import AIServiceFactory, AIServiceUnavailable
from app.config import settings
from app.core.time_utils import utcnow_naive
from app.models.daily_log import DailyLog, DailyLogImage
from app.models.evidence_review import EvidenceReview
from app.models.fact_ledger import ActualEntry
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.workpoint import Workpoint
from app.services.evidence_citation_service import EvidenceCitationService, citation
from app.services.evidence_review_service import EvidenceReviewService
from app.services.joint_evidence_service import JointEvidenceService
from app.services.report_ledger_service import content_digest
from tests.test_archive_http_roundtrip import _run_http


class SyntheticJointProvider:
    supports_joint_images = True
    model = "synthetic-not-real-model"
    def __init__(self, response=None, hook=None):
        self.calls, self.response, self.hook = [], response, hook
    def is_available(self): return True
    def get_provider_name(self): return "synthetic-local"
    async def complete_text(self, *args, **kwargs):
        raise AssertionError("不得逐图或文本回退")
    async def complete_multimodal(self, images, prompt, **kwargs):
        context = json.loads(prompt)
        if self.hook:
            await self.hook(images, context)
        captured = [{"image_id": item["source_image_id"], "path": item["path"],
            "sha256": hashlib.sha256(Path(item["path"]).read_bytes()).hexdigest()} for item in images]
        self.calls.append({"images": captured, "context": context, "kwargs": kwargs})
        if self.response:
            return json.dumps(self.response(context), ensure_ascii=False)
        source = next(source for source in context["sources"] if source["source_kind"] == "image_input")
        log = next(source for source in context["sources"] if source["source_kind"] == "daily_log"
            and source["source_id"] == context["scope"]["daily_log_id"])
        return json.dumps({"findings": [{"title": "合成图件和声明需核对", "detail": "图件 " + source["source_id"] + " 仅为合成色块，人工补证。",
            "evidence_basis": "mixed", "citations": [citation(source, "byte_sha256"), citation(log, "completion")],
            "suggestion": {"field": "next_day_plan", "text": "人工补拍近景并核对完成描述。"}}]}, ensure_ascii=False)


def _install(monkeypatch, tmp_path, provider=None):
    provider = provider or SyntheticJointProvider()
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(AIServiceFactory, "get_active_provider", lambda: provider)
    return provider


async def _review(request, log, **kwargs):
    return await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews",
        json={"expected_version": log["version"], "review_mode": "joint_images", **kwargs})


def test_joint_http_uses_one_call_two_frozen_originals_exact_citations_and_no_fact_writes(monkeypatch, tmp_path):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        photos = [await photo(), await photo()]
        log = await create_log(image_ids=[image["id"] for image in photos])
        before = await request("tech", "GET", f"/daily-logs/{log['id']}")
        result = await _review(request, log)
        assert result["review_mode"] == "joint_images" and result["model_status"] == "completed" and result["current_match"]
        assert len(provider.calls) == 1 and len(provider.calls[0]["images"]) == 2
        snapshot = result["context_snapshot"]
        assert snapshot["review_mode"] == "joint_images" and snapshot["joint_input_state"] == "submitted"
        assert snapshot["context_sha256"] != snapshot["record_context_sha256"]
        inputs = [source for source in snapshot["sources"] if source["source_kind"] == "image_input"]
        assert {source["source_id"] for source in inputs} == {image["id"] for image in photos}
        for source in inputs:
            assert source["content_sha256"] == content_digest(source["data"])
            assert source["source_version"] == source["data"]["byte_sha256"] == source["data"]["recorded_sha256"]
            assert source["data"]["capture_date_basis"] == "recorded_capture_time"
            assert source["authority"] == "invocation_bytes_unconfirmed"
        for item in provider.calls[0]["images"]:
            assert not Path(item["path"]).exists() and not Path(item["path"]).is_relative_to(tmp_path)
            assert item["sha256"] == next(source["data"]["byte_sha256"] for source in inputs if source["source_id"] == item["image_id"])
        serialized = json.dumps(result)
        assert str(tmp_path) not in serialized and "base64" not in serialized and '"path"' not in serialized
        for finding in result["findings"]:
            for ref in finding["citations"]:
                assert EvidenceCitationService.validate(ref, snapshot["sources"]) == ref
        assert [item for item in result["findings"] if item["origin"] == "ai"][0]["evidence_basis"] == "mixed"
        assert before == await request("tech", "GET", f"/daily-logs/{log['id']}")
        assert (await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews"))[0]["current_match"]
        async with factory() as db:
            assert len(list((await db.execute(select(EvidenceReview))).scalars())) == 1
            assert not list((await db.execute(select(ActualEntry))).scalars())
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mutation", ["project", "workpoint", "capture_day", "capture_future", "upload_future", "hash", "missing", "outside", "remote", "corrupt", "gif"])
def test_all_inputs_must_pass_before_any_provider_upload(monkeypatch, tmp_path, mutation):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        first, second = await photo(), await photo()
        log = await create_log(image_ids=[first["id"], second["id"]])
        async with factory() as db:
            row = await db.get(SiteImage, second["id"])
            if mutation == "project":
                other = Project(name="合成另一项目", code="SYN-JOINT-FOREIGN")
                db.add(other); await db.flush(); row.project_id = other.id
            elif mutation == "workpoint":
                other = Workpoint(project_id=row.project_id, name="合成另一部位", code="SYN-OTHER", node_type="subdivision")
                db.add(other); await db.flush(); row.workpoint_id = other.id
            elif mutation == "capture_day": row.capture_time -= timedelta(days=1)
            elif mutation == "capture_future": row.capture_time = utcnow_naive() + timedelta(days=1)
            elif mutation == "upload_future": row.created_at = utcnow_naive() + timedelta(days=1)
            elif mutation == "hash": row.content_sha256 = "a" * 64
            elif mutation == "missing": Path(row.file_path).unlink()
            elif mutation == "outside": row.file_path = str(tmp_path.parent / "unread-private-file.png")
            elif mutation == "remote": row.file_path = "https://must-not-fetch.invalid/private.png"
            else:
                raw = b"not an actual image SECRET-private-bytes"
                if mutation == "gif":
                    content = io.BytesIO(); Image.new("RGB", (8, 8)).save(content, format="GIF"); raw = content.getvalue()
                Path(row.file_path).write_bytes(raw); row.content_sha256 = hashlib.sha256(raw).hexdigest()
            await db.commit()
        result = await _review(request, log)
        assert result["model_status"] == "images_unavailable" and not provider.calls and not result["current_match"]
        assert not any(source["source_kind"] == "image_input" for source in result["context_snapshot"]["sources"])
        assert all(finding["origin"] == "rule" for finding in result["findings"])
        assert str(tmp_path) not in json.dumps(result) and "SECRET-private-bytes" not in json.dumps(result)
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert len(history) == 1 and not history[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_unknown_capture_time_and_original_hash_are_not_fabricated(monkeypatch, tmp_path):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        async with factory() as db:
            row = await db.get(SiteImage, image["id"]); row.capture_time = None; row.content_sha256 = None
            await db.commit()
        result = await _review(request, log)
        assert result["model_status"] == "completed" and result["current_match"]
        source = next(source for source in result["context_snapshot"]["sources"] if source["source_kind"] == "image_input")
        assert source["data"]["capture_time"] is None and source["data"]["recorded_sha256"] is None
        assert source["data"]["capture_date_basis"] == "daily_log_binding_unverified"
        limits = " ".join(result["context_snapshot"]["limits"])
        assert "不能证明上传以来未变" in limits and "拍摄时间未知" in limits
        async with factory() as db:
            row = await db.get(SiteImage, image["id"])
            assert row.capture_time is None and row.content_sha256 is None
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_legacy_original_without_recorded_hash_still_detects_real_byte_drift(monkeypatch, tmp_path):
    _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        async with factory() as db:
            row = await db.get(SiteImage, image["id"]); row.content_sha256 = None; await db.commit()
        result = await _review(request, log); assert result["current_match"]
        async with factory() as db:
            row = await db.get(SiteImage, image["id"])
            replacement = io.BytesIO(); Image.new("RGB", (16, 16), "yellow").save(replacement, format="PNG")
            Path(row.file_path).write_bytes(replacement.getvalue())
            current = await EvidenceReviewService.context(db, log["id"], cutoff=datetime.fromisoformat(result["context_snapshot"]["fact_cutoff"]))
            assert current["context_sha256"] == result["context_snapshot"]["record_context_sha256"]
        assert not (await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews"))[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_known_capture_time_later_on_same_day_is_not_allowed(monkeypatch, tmp_path):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        async with factory() as db:
            current = await db.get(DailyLog, log["id"])
            row = await db.get(SiteImage, image["id"])
            # 固定截点在同日拍摄时间之前，不让“日期相同”绕过未来时间核验。
            row.created_at = datetime(2026, 10, 1, 8)
            row.capture_time = datetime(2026, 10, 1, 10)
            current.date = row.capture_time.date()
            await db.commit()
        import app.services.evidence_review_service as review_service
        monkeypatch.setattr(review_service, "utcnow_naive", lambda: datetime(2026, 10, 1, 9))
        result = await _review(request, log)
        assert result["model_status"] == "images_unavailable" and not provider.calls
        assert not (await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews"))[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mutation", ["bytes", "deleted", "binding", "log_value"])
def test_network_late_mutation_preserves_frozen_inputs_but_marks_review_stale(monkeypatch, tmp_path, mutation):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        images = [await photo(), await photo()]
        log = await create_log(image_ids=[images[0]["id"]])
        async with factory() as db:
            original_sha = (await db.get(SiteImage, images[0]["id"])).content_sha256
        async def hook(prepared, context):
            async with factory() as db:
                row = await db.get(SiteImage, images[0]["id"])
                if mutation == "bytes": Path(row.file_path).write_bytes(b"changed only after freeze")
                elif mutation == "deleted": Path(row.file_path).unlink()
                elif mutation == "binding": db.add(DailyLogImage(daily_log_id=log["id"], image_id=images[1]["id"]))
                else:
                    current = await db.get(DailyLog, log["id"]); current.completion = "late declaration changed"
                await db.commit()
        provider.hook = hook
        result = await _review(request, log)
        assert result["model_status"] == "completed" and not result["current_match"]
        assert provider.calls[0]["images"][0]["sha256"] == original_sha
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert not history[0]["current_match"] and history[0]["context_sha256"] == result["context_sha256"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mutation", ["bytes", "delete", "binding", "meta", "snapshot_hash"])
def test_history_rechecks_original_bytes_and_record_bindings(monkeypatch, tmp_path, mutation):
    _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        result = await _review(request, log); assert result["current_match"]
        async with factory() as db:
            row = await db.get(SiteImage, image["id"])
            if mutation == "bytes": Path(row.file_path).write_bytes(b"late changed bytes")
            elif mutation == "delete": Path(row.file_path).unlink()
            elif mutation == "meta": row.capture_time = None
            elif mutation == "binding":
                association = (await db.execute(select(DailyLogImage))).scalar_one(); await db.delete(association)
            else:
                review = await db.get(EvidenceReview, result["id"])
                review.context_snapshot = review.context_snapshot | {"context_sha256": "f" * 64}
            await db.commit()
        assert not (await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews"))[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mode", ["unsupported", "no_ai", "unavailable", "provider_unsupported"])
def test_unrequested_or_unsupported_never_read_or_send_images_or_change_model(monkeypatch, tmp_path, mode):
    provider = _install(monkeypatch, tmp_path)
    if mode == "unsupported": provider.supports_joint_images = False
    if mode == "unavailable":
        def unavailable(): raise AIServiceUnavailable("SECRET-config")
        monkeypatch.setattr(AIServiceFactory, "get_active_provider", unavailable)
    if mode in ("unsupported", "no_ai", "unavailable"):
        def forbidden(*args, **kwargs): raise AssertionError("不得读取原件")
        monkeypatch.setattr(JointEvidenceService, "freeze", forbidden)
    if mode == "provider_unsupported":
        async def reject(*args, **kwargs): raise UnsupportedMultimodalError("SECRET-path")
        provider.complete_multimodal = reject
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        result = await _review(request, log, use_ai=mode != "no_ai")
        expected = {"unsupported": "unsupported", "no_ai": "not_requested", "unavailable": "unavailable", "provider_unsupported": "unsupported"}[mode]
        assert result["model_status"] == expected and not provider.calls
        assert not any(source["source_kind"] == "image_input" for source in result["context_snapshot"]["sources"])
        assert "SECRET" not in json.dumps(result)
        assert result["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mutation", ["no_image", "mixed_only_image", "records_with_image", "foreign", "version", "value", "hash", "quantity"])
def test_joint_ai_must_cite_sent_image_with_accurate_hash_version_value_and_limited_suggestion(monkeypatch, tmp_path, mutation):
    def response(context):
        image = next(source for source in context["sources"] if source["source_kind"] == "image_input")
        log = next(source for source in context["sources"] if source["source_kind"] == "daily_log")
        ref = citation(image, "byte_sha256")
        refs = [citation(log, "completion")] if mutation == "no_image" else [ref]
        basis = "mixed" if mutation == "mixed_only_image" else "records" if mutation == "records_with_image" else "images"
        if mutation == "foreign": ref["source_id"] = "00000000-0000-0000-0000-000000000000"
        elif mutation == "version": ref["source_version"] = "f" * 64
        elif mutation == "value": ref["value"] = "invented"
        elif mutation == "hash": ref["content_sha256"] = "e" * 64
        return {"findings": [{"title": "不应采纳", "detail": "不正确引用", "evidence_basis": basis, "citations": refs,
            "suggestion": {"field": "quantity_done", "text": "100"} if mutation == "quantity" else None}]}
    provider = _install(monkeypatch, tmp_path, SyntheticJointProvider(response))
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        result = await _review(request, log)
        assert result["model_status"] == "invalid_output" and len(provider.calls) == 1
        assert all(item["origin"] == "rule" for item in result["findings"]) and result["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("boundary", ["count", "single_bytes", "total_bytes", "pixels", "animated_png", "no_images"])
def test_bounded_joint_inputs_are_checked_before_request(monkeypatch, tmp_path, boundary):
    import app.services.joint_evidence_service as joint_service
    provider = _install(monkeypatch, tmp_path)
    limits = {"count": ("MAX_JOINT_IMAGES", 1), "single_bytes": ("MAX_JOINT_IMAGE_BYTES", 10),
        "total_bytes": ("MAX_JOINT_TOTAL_BYTES", 100), "pixels": ("MAX_JOINT_IMAGE_PIXELS", 64)}
    if boundary in limits:
        attr, value = limits[boundary]; monkeypatch.setattr(joint_service, attr, value)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        photos = [] if boundary == "no_images" else [await photo(), await photo()]
        log = await create_log(image_ids=[image["id"] for image in photos])
        if boundary == "animated_png":
            content = io.BytesIO()
            Image.new("RGB", (8, 8), "red").save(content, format="PNG", save_all=True,
                append_images=[Image.new("RGB", (8, 8), "blue")], duration=100, loop=0)
            raw = content.getvalue()
            async with factory() as db:
                row = await db.get(SiteImage, photos[-1]["id"])
                Path(row.file_path).write_bytes(raw); row.content_sha256 = hashlib.sha256(raw).hexdigest()
                await db.commit()
        result = await _review(request, log)
        assert result["model_status"] == "images_unavailable" and not provider.calls
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert len(history) == 1 and not history[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_historical_or_unbound_images_are_not_sent_with_current_originals(monkeypatch, tmp_path):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        old = await photo(); historical = await create_log(image_ids=[old["id"]]); await approve(historical)
        current_image = await photo(); unbound = await photo()
        current = await create_log(image_ids=[current_image["id"]])
        result = await _review(request, current)
        assert result["model_status"] == "completed" and result["current_match"]
        assert {item["image_id"] for item in provider.calls[0]["images"]} == {current_image["id"]}
        assert any(source["source_kind"] == "image" and source["source_id"] == old["id"] for source in result["context_snapshot"]["sources"])
        assert not any(source["source_kind"] == "image_input" and source["source_id"] in (old["id"], unbound["id"])
            for source in result["context_snapshot"]["sources"])
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("basis", ["images", "records", "legacy_records"])
def test_image_only_and_record_only_findings_keep_their_declared_basis(monkeypatch, tmp_path, basis):
    def response(context):
        source = next(source for source in context["sources"] if source["source_kind"] == ("image_input" if basis == "images" else "daily_log"))
        finding = {"title": "合成独立疑点", "detail": "人工核对", "citations": [citation(source, "byte_sha256" if basis == "images" else "completion")]}
        if basis != "legacy_records": finding["evidence_basis"] = basis
        return {"findings": [finding]}
    _install(monkeypatch, tmp_path, SyntheticJointProvider(response))
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        result = await _review(request, log)
        assert result["model_status"] == "completed"
        assert [finding for finding in result["findings"] if finding["origin"] == "ai"][0]["evidence_basis"] == ("records" if basis == "legacy_records" else basis)
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mode", ["failed", "invalid_json"])
def test_joint_model_failure_keeps_append_only_rules_and_safe_diagnostics(monkeypatch, tmp_path, mode):
    provider = _install(monkeypatch, tmp_path)
    async def fail(*args, **kwargs):
        if mode == "invalid_json": return "{invalid json SECRET-private-error"
        raise RuntimeError("SECRET-private-error")
    provider.complete_multimodal = fail
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        result = await _review(request, log)
        assert result["model_status"] == ("failed" if mode == "failed" else "invalid_output")
        assert all(item["origin"] == "rule" for item in result["findings"])
        assert "SECRET-private-error" not in json.dumps(result)
        assert result["current_match"]
        assert len(await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")) == 1
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_old_records_request_and_history_keep_original_v1_fingerprint(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", json={"expected_version": 1, "use_ai": False})
        assert result["review_mode"] == "records" and result["prompt_version"] == "evidence-review-v1"
        snapshot = result["context_snapshot"]
        assert result["context_sha256"] == snapshot["record_context_sha256"]
        async with factory() as db:
            original = await EvidenceReviewService.context(db, log["id"], cutoff=datetime.fromisoformat(snapshot["fact_cutoff"]))
            assert original["context_sha256"] == result["context_sha256"]
            review = await db.get(EvidenceReview, result["id"])
            old = dict(review.context_snapshot); old.pop("review_mode"); old.pop("record_context_sha256")
            review.context_snapshot = old
            await db.commit()
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert history[0]["review_mode"] == "records" and history[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_documenter_and_foreign_project_cannot_generate_joint_review(monkeypatch, tmp_path):
    provider = _install(monkeypatch, tmp_path)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); log = await create_log(image_ids=[image["id"]])
        async with factory() as db:
            tech = (await db.execute(select(User).where(User.username == "synthetic-tech"))).scalar_one()
            tech.role = UserRole.documenter; await db.commit()
        await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", expected=403,
            json={"expected_version": 1, "review_mode": "joint_images"})
        assert not provider.calls
        async with factory() as db:
            from app.models.user_project_link import UserProjectLink
            from sqlalchemy import delete
            tech = (await db.execute(select(User).where(User.username == "synthetic-tech"))).scalar_one()
            tech.role = UserRole.technician
            await db.execute(delete(UserProjectLink).where(UserProjectLink.user_id == tech.id)); await db.commit()
        await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", expected=403,
            json={"expected_version": 1, "review_mode": "joint_images"})
        assert not provider.calls
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
