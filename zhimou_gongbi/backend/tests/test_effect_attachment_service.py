"""合成内存库、临时自建PNG/PDF；无原始资料、业务库或外部请求。"""
import asyncio
import io
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image
from pydantic import ValidationError
from pypdf import PdfWriter
from sqlalchemy import select, update

from app.config import settings
from app.core.exceptions import ForbiddenException
from app.models.effect_attachment import EffectAttachment, EffectCostReview
from app.models.effect_measurement import EffectMeasurement, EffectStudy
from app.models.fact_ledger import ActualEntry
from app.schemas.effect_attachment import AttachmentUpload, CostAttachmentReview
from app.services.effect_attachment_service import EffectAttachmentService as Attachments
from app.services.effect_measurement_service import EffectMeasurementService as Measurements
from tests.test_effect_measurement_service import _add, _scenario, _study, _timed


def _png(format="PNG", animated=False):
    stream = io.BytesIO()
    image = Image.new("RGB", (12, 10), "blue")
    kwargs = {"save_all": True, "append_images": [Image.new("RGB", (12, 10), "red")]} if animated else {}
    image.save(stream, format=format, **kwargs)
    return stream.getvalue()


def _pdf(pages=1, encrypted=False):
    writer = PdfWriter()
    for _ in range(pages): writer.add_blank_page(width=200, height=200)
    if encrypted: writer.encrypt("synthetic-password")
    stream = io.BytesIO(); writer.write(stream); return stream.getvalue()


def _file(raw=None, filename="合成账单.png"):
    return UploadFile(io.BytesIO(raw if raw is not None else _png()), filename=filename)


async def _upload(env, study, measurement, *, actor="tech", **kwargs):
    output = await Attachments.upload(env.db, env.users[actor], env.p, study["id"], measurement["id"],
        {"expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"]}, _file(**kwargs))
    study["version"] = output["study_version"]
    return output


async def _check(env, study, attachment, *, actor="manager", **kwargs):
    data = {"expected_version": study["version"], "expected_measurement_sha256": attachment["measurement_sha256"],
        "expected_byte_sha256": attachment["byte_sha256"], "result": "consistent", "observed_amount": "12.345678",
        "observed_currency": "NGN", "page_numbers": [1], "verification_basis": "合成账单第1页金额与本条申报逐项人工核对"}
    data.update(kwargs)
    output = await Attachments.review(env.db, env.users[actor], env.p, attachment["id"], data)
    study["version"] = output["study_version"]
    return output


def _configure(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "EFFECT_ATTACHMENT_DIR", str(tmp_path / "private-attachments"))


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "PDF"])
def test_real_type_private_original_exact_measurement_review_and_no_original_changes(monkeypatch, tmp_path, kind):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study, actual_cost="12.345678", currency="NGN", bill_reference="synthetic-invoice")
        original_snapshot = dict(measurement)
        raw = _pdf(2) if kind == "PDF" else _png(kind)
        attachment = await _upload(env, study, measurement, raw=raw, filename="../../../must-not-use-path.fake")
        expected_type = {"PNG": "image/png", "JPEG": "image/jpeg", "PDF": "application/pdf"}[kind]
        assert attachment["mime_type"] == expected_type and attachment["page_count"] == (2 if kind == "PDF" else 1)
        assert attachment["size_bytes"] == len(raw) and attachment["original_filename"] == "must-not-use-path.fake"
        assert attachment["uploaded_by"] == str(env.users["tech"].id) and attachment["source_kind"] == "synthetic"
        assert "storage_key" not in attachment and str(tmp_path) not in str(attachment)
        downloaded = await Attachments.download(env.db, env.users["documenter"], env.p, attachment["id"])
        assert downloaded["bytes"] == raw and downloaded["mime_type"] == expected_type
        assert uuid.UUID(downloaded["filename"].split(".")[0]) == uuid.UUID(attachment["id"])
        reviewed = await _check(env, study, attachment)
        assert reviewed["observed_amount"] == "12.345678" and reviewed["observed_currency"] == "NGN"
        assert reviewed["reviewed_by"] == str(env.users["manager"].id)
        rows = await Attachments.list_attachments(env.db, env.users["documenter"], env.p, study["id"], measurement["id"])
        assert rows[0]["cost_evidence_status"] == "human_checked_consistent" and rows[0]["all_reviews"][0]["current_match"]
        assert rows[0]["verified_actual_cost"] is None and not rows[0]["certified_cost"]
        current = await env.db.get(EffectMeasurement, measurement["id"], populate_existing=True)
        assert current.measurement_sha256 == original_snapshot["measurement_sha256"] and current.snapshot["actual_cost"] == "12.345678"
        assert not list((await env.db.execute(select(ActualEntry))).scalars())
    _scenario(scenario)


@pytest.mark.parametrize("mutation", ["garbage", "fake_pdf", "encrypted_pdf", "zero_pages", "gif", "webp", "animated_png", "oversize", "empty"])
def test_invalid_type_and_size_do_not_write_files_or_advance_cas(monkeypatch, tmp_path, mutation):
    _configure(monkeypatch, tmp_path)
    raw = {"garbage": b"private-not-a-file", "fake_pdf": b"%PDF-1.7\nprivate invalid PDF", "encrypted_pdf": _pdf(encrypted=True),
        "zero_pages": _pdf(0), "gif": _png("GIF"), "webp": _png("WEBP"), "animated_png": _png(animated=True),
        "oversize": b"x" * (10 * 1024 * 1024 + 1), "empty": b""}[mutation]
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        version = study["version"]
        with pytest.raises(HTTPException) as failure:
            await _upload(env, study, measurement, raw=raw)
        assert failure.value.status_code == 422
        assert not list((await env.db.execute(select(EffectAttachment))).scalars())
        assert (await Measurements.get_study(env.db, env.users["tech"], env.p, study["id"]))["version"] == version
        assert not list(tmp_path.rglob("*.png")) and not list(tmp_path.rglob("*.pdf"))
    _scenario(scenario)


@pytest.mark.parametrize("operation", ["upload", "download", "list", "review"])
def test_cross_project_membership_and_explicit_project_are_required(monkeypatch, tmp_path, operation):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        attachment = await _upload(env, study, measurement)
        async def invoke(actor, project):
            if operation == "upload":
                return await Attachments.upload(env.db, actor, project, study["id"], measurement["id"],
                    {"expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"]}, _file())
            if operation == "download": return await Attachments.download(env.db, actor, project, attachment["id"])
            if operation == "list": return await Attachments.list_attachments(env.db, actor, project, study["id"], measurement["id"])
            return await Attachments.review(env.db, actor, project, attachment["id"], {
                "expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"],
                "expected_byte_sha256": attachment["byte_sha256"], "result": "insufficient", "verification_basis": "合成"})
        with pytest.raises(ForbiddenException): await invoke(env.users["outsider"], env.p)
        with pytest.raises(HTTPException) as failure: await invoke(env.users["admin"], env.q)
        assert failure.value.status_code == 404
        with pytest.raises(HTTPException) as failure: await invoke(env.users["admin"], None)
        assert failure.value.status_code == 422
    _scenario(scenario)


@pytest.mark.parametrize("actor", ["other_tech", "documenter"])
def test_only_original_operator_or_manager_can_upload(monkeypatch, tmp_path, actor):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        with pytest.raises(HTTPException) as failure: await _upload(env, study, measurement, actor=actor)
        assert failure.value.status_code == 403
    _scenario(scenario)


@pytest.mark.parametrize("self_type", ["operator", "uploader"])
def test_manager_cannot_review_their_own_measurement_or_upload(monkeypatch, tmp_path, self_type):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study, actor="manager" if self_type == "operator" else "tech", actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement, actor="other_manager" if self_type == "operator" else "manager")
        with pytest.raises(HTTPException) as failure: await _check(env, study, attachment)
        assert failure.value.status_code == 403
    _scenario(scenario)


@pytest.mark.parametrize("mutation", ["amount", "currency", "unknown_amount", "unknown_currency", "page"])
def test_consistent_requires_exact_declared_amount_currency_and_valid_page(monkeypatch, tmp_path, mutation):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study, actual_cost=None if mutation == "unknown_amount" else "12.345678",
            currency=None if mutation == "unknown_currency" else "NGN")
        attachment = await _upload(env, study, measurement)
        changed = {"observed_amount": "12.345677"} if mutation == "amount" else {"observed_currency": "USD"} if mutation == "currency" else {"page_numbers": [2]} if mutation == "page" else {}
        with pytest.raises(HTTPException) as failure: await _check(env, study, attachment, **changed)
        assert failure.value.status_code == 422 and not list((await env.db.execute(select(EffectCostReview))).scalars())
    _scenario(scenario)


def test_measured_zero_retained_and_insufficient_keeps_unknown_amount(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); zero = await _add(env, study, actual_cost="0", currency="NGN")
        attachment = await _upload(env, study, zero)
        reviewed = await _check(env, study, attachment, observed_amount="0")
        assert reviewed["observed_amount"] == "0"
        unknown = await _add(env, study, pair="UNKNOWN")
        unknown_attachment = await _upload(env, study, unknown)
        reviewed = await _check(env, study, unknown_attachment, result="insufficient", observed_amount=None, observed_currency=None, page_numbers=[])
        assert reviewed["observed_amount"] is None and reviewed["observed_currency"] is None
    _scenario(scenario)


@pytest.mark.parametrize("mutation", ["bytes", "missing", "storage_key", "review_hash"])
def test_changed_attachment_bytes_or_record_cannot_reuse_accepted_review(monkeypatch, tmp_path, mutation):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement); reviewed = await _check(env, study, attachment)
        row = await env.db.get(EffectAttachment, attachment["id"])
        path = Path(settings.EFFECT_ATTACHMENT_DIR) / row.storage_key
        if mutation == "bytes": path.write_bytes(_png("JPEG"))
        elif mutation == "missing": path.unlink()
        elif mutation == "storage_key":
            await env.db.execute(update(EffectAttachment).where(EffectAttachment.id == row.id).values(storage_key="../../private.png")); await env.db.commit()
        else:
            await env.db.execute(update(EffectCostReview).where(EffectCostReview.id == reviewed["id"]).values(review_sha256="f"*64)); await env.db.commit()
        if mutation in {"bytes", "missing"}:
            rows = await Attachments.list_attachments(env.db, env.users["documenter"], env.p, study["id"], measurement["id"])
            assert rows[0]["cost_evidence_status"] == "unavailable" and not rows[0]["all_reviews"][0]["current_match"]
        else:
            with pytest.raises(HTTPException) as failure: await Attachments.list_attachments(env.db, env.users["documenter"], env.p, study["id"], measurement["id"])
            assert failure.value.status_code == 409
        if mutation != "review_hash":
            with pytest.raises(HTTPException) as failure: await Attachments.download(env.db, env.users["tech"], env.p, attachment["id"])
            assert failure.value.status_code == 409
    _scenario(scenario)


def test_new_measurement_revision_does_not_inherit_old_attachment_approval(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement); await _check(env, study, attachment)
        revised = await Measurements.revise_measurement(env.db, env.users["tech"], env.p, study["id"], measurement["id"],
            {**_timed(study["version"], actual_cost="12.345678", currency="NGN"), "expected_measurement_sha256": measurement["measurement_sha256"]})
        study["version"] = revised["study_version"]
        rows = await Attachments.list_attachments(env.db, env.users["tech"], env.p, study["id"], measurement["id"])
        assert rows[0]["cost_evidence_status"] == "superseded_revision" and not rows[0]["all_reviews"][0]["current_match"]
        assert await Attachments.list_attachments(env.db, env.users["tech"], env.p, study["id"], revised["id"]) == []
        with pytest.raises(HTTPException) as failure: await _check(env, study, attachment)
        assert failure.value.status_code == 409
    _scenario(scenario)


@pytest.mark.parametrize("rollback_fails", [False, True])
def test_commit_failure_cleans_only_new_orphan_and_rolls_back_version(monkeypatch, tmp_path, rollback_fails):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        keep = await _upload(env, study, measurement)
        version = study["version"]
        original = env.db.commit
        original_rollback = env.db.rollback
        async def fail(): raise RuntimeError("SECRET-storage-error")
        monkeypatch.setattr(env.db, "commit", fail)
        if rollback_fails: monkeypatch.setattr(env.db, "rollback", fail)
        with pytest.raises(HTTPException) as failure: await _upload(env, study, measurement)
        assert failure.value.status_code == 503 and "SECRET" not in failure.value.detail
        monkeypatch.setattr(env.db, "commit", original)
        monkeypatch.setattr(env.db, "rollback", original_rollback)
        await original_rollback()
        assert (await Measurements.get_study(env.db, env.users["tech"], env.p, study["id"]))["version"] == version
        assert len(list(tmp_path.rglob("*.png"))) == 1
        assert (await Attachments.download(env.db, env.users["tech"], env.p, keep["id"]))["bytes"] == _png()
    _scenario(scenario)


@pytest.mark.parametrize("kind", ["upload", "review"])
def test_expired_study_cas_cannot_add_attachment_or_review(monkeypatch, tmp_path, kind):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement); current = study["version"]
        study["version"] -= 1
        with pytest.raises(HTTPException) as failure:
            if kind == "upload": await _upload(env, study, measurement)
            else: await _check(env, study, attachment)
        assert failure.value.status_code == 409
        assert (await Measurements.get_study(env.db, env.users["tech"], env.p, study["id"]))["version"] == current
        assert len(list(tmp_path.rglob("*.png"))) == 1
    _scenario(scenario)


@pytest.mark.parametrize("mutation", ["upload_measurement", "review_measurement", "review_bytes"])
def test_exact_hash_mismatch_is_rejected_without_writing(monkeypatch, tmp_path, mutation):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement)
        version = study["version"]
        with pytest.raises(HTTPException) as failure:
            if mutation == "upload_measurement":
                await Attachments.upload(env.db, env.users["tech"], env.p, study["id"], measurement["id"],
                    {"expected_version": version, "expected_measurement_sha256": "f"*64}, _file())
            else:
                changed = {"expected_measurement_sha256": "f"*64} if mutation == "review_measurement" else {"expected_byte_sha256": "f"*64}
                await _check(env, study, attachment, **changed)
        assert failure.value.status_code == 409
        assert not list((await env.db.execute(select(EffectCostReview))).scalars())
        assert (await Measurements.get_study(env.db, env.users["tech"], env.p, study["id"]))["version"] == version
    _scenario(scenario)


def test_forged_in_memory_manager_and_inactive_actor_cannot_write_or_download(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        from app.models.user import User, UserRole
        study = await _study(env); measurement = await _add(env, study)
        attachment = await _upload(env, study, measurement)
        forged = SimpleNamespace(id=env.users["other_tech"].id, role=UserRole.admin, is_active=True)
        with pytest.raises(HTTPException) as failure:
            await Attachments.upload(env.db, forged, env.p, study["id"], measurement["id"],
                {"expected_version": study["version"], "expected_measurement_sha256": measurement["measurement_sha256"]}, _file())
        assert failure.value.status_code == 403
        documenter_id = env.users["documenter"].id
        await env.db.execute(update(User).where(User.id == documenter_id).values(is_active=False)); await env.db.commit()
        with pytest.raises(HTTPException) as failure:
            await Attachments.download(env.db, env.users["documenter"], env.p, attachment["id"])
        assert failure.value.status_code == 403
    _scenario(scenario)


@pytest.mark.parametrize("operation", ["upload", "review"])
def test_closed_study_disallows_attachment_mutations(monkeypatch, tmp_path, operation):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement)
        closed = await Measurements.close_study(env.db, env.users["manager"], env.p, study["id"], expected_version=study["version"])
        study["version"] = closed["version"]
        with pytest.raises(HTTPException) as failure:
            if operation == "upload": await _upload(env, study, measurement)
            else: await _check(env, study, attachment)
        assert failure.value.status_code == 409
    _scenario(scenario)


def test_later_inconsistent_check_supersedes_previous_consistent_conclusion(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement); await _check(env, study, attachment)
        await _check(env, study, attachment, result="inconsistent", observed_amount="13", verification_basis="合成补查发现申报不同")
        rows = await Attachments.list_attachments(env.db, env.users["documenter"], env.p, study["id"], measurement["id"])
        assert rows[0]["cost_evidence_status"] == "inconsistent" and len(rows[0]["all_reviews"]) == 2
        assert not rows[0]["all_reviews"][0]["current_match"] and rows[0]["all_reviews"][1]["current_match"]
    _scenario(scenario)


@pytest.mark.parametrize("record", ["attachment", "review"])
def test_records_are_orm_append_only(monkeypatch, tmp_path, record):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement); review = await _check(env, study, attachment)
        row = await env.db.get(EffectAttachment if record == "attachment" else EffectCostReview, attachment["id"] if record == "attachment" else review["id"])
        if record == "attachment": row.original_filename = "must not rewrite"
        else: row.verification_basis = "must not rewrite"
        with pytest.raises(ValueError, match="append-only"): await env.db.flush()
        await env.db.rollback()
    _scenario(scenario)


def test_image_pixels_and_per_revision_quota_are_bounded(monkeypatch, tmp_path):
    import app.services.effect_attachment_service as attachment_service
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        monkeypatch.setattr(attachment_service, "MAX_ATTACHMENT_PIXELS", 100)
        with pytest.raises(HTTPException) as failure: await _upload(env, study, measurement)
        assert failure.value.status_code == 422
        monkeypatch.setattr(attachment_service, "MAX_ATTACHMENT_PIXELS", 25_000_000)
        await _upload(env, study, measurement)
        monkeypatch.setattr(attachment_service, "MAX_ATTACHMENTS_PER_MEASUREMENT", 1)
        with pytest.raises(HTTPException) as failure: await _upload(env, study, measurement)
        assert failure.value.status_code == 422
    _scenario(scenario)


def test_private_attachment_root_cannot_be_inside_public_upload_root(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path / "public-uploads"))
    monkeypatch.setattr(settings, "EFFECT_ATTACHMENT_DIR", str(tmp_path / "public-uploads" / "must-not-write"))
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        version = study["version"]
        with pytest.raises(HTTPException) as failure: await _upload(env, study, measurement)
        assert failure.value.status_code == 503
        assert not list(tmp_path.rglob("*.png"))
        assert (await Measurements.get_study(env.db, env.users["tech"], env.p, study["id"]))["version"] == version
    _scenario(scenario)


@pytest.mark.parametrize("root", ["https://must-not-fetch.invalid/receipts", "\\\\must-not-fetch.invalid\\receipts", "//must-not-fetch.invalid/receipts"])
def test_attachment_storage_never_reads_remote_or_unc_roots(monkeypatch, tmp_path, root):
    monkeypatch.setattr(settings, "EFFECT_ATTACHMENT_DIR", root)
    async def scenario(env):
        study = await _study(env); measurement = await _add(env, study)
        with pytest.raises(HTTPException) as failure: await _upload(env, study, measurement)
        assert failure.value.status_code == 503 and root not in failure.value.detail
        assert not list((await env.db.execute(select(EffectAttachment))).scalars())
    _scenario(scenario)


@pytest.mark.parametrize("extra", ["uploaded_by", "reviewed_by", "storage_key", "project_id"])
def test_inputs_never_accept_forged_identity_or_paths(extra):
    with pytest.raises(ValidationError):
        AttachmentUpload.model_validate({"expected_version": 1, "expected_measurement_sha256": "a"*64, extra: str(uuid.uuid4())})
    with pytest.raises(ValidationError):
        CostAttachmentReview.model_validate({"expected_version": 1, "expected_measurement_sha256": "a"*64,
            "expected_byte_sha256": "b"*64, "result": "insufficient", "verification_basis": "合成", extra: str(uuid.uuid4())})


@pytest.mark.parametrize("invalid", ["-1", "NaN", "Infinity", "0.0000001"])
def test_review_amounts_remain_finite_decimal(invalid):
    with pytest.raises(ValidationError):
        CostAttachmentReview.model_validate({"expected_version": 1, "expected_measurement_sha256": "a"*64,
            "expected_byte_sha256": "b"*64, "result": "inconsistent", "observed_amount": invalid, "verification_basis": "合成"})
