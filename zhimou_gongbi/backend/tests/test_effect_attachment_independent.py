"""Independent E02-A evidence: actual main ASGI, synthetic memory DB and files only.

Execute through run_isolated_tests.py. No lifespan, real session, .env, business
database, original upload, external service or model is used.
"""
import csv
import io
import json
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.main import app
from app.models.effect_attachment import EffectAttachment, EffectCostReview
from app.models.effect_measurement import EffectStudy
from app.models.user import User
from app.services.effect_attachment_service import EffectAttachmentService as Attachments
from app.services.effect_measurement_service import EffectMeasurementService as Measurements
from tests.test_effect_attachment_service import _check, _configure, _pdf, _png, _upload
from tests.test_effect_measurement_http import (
    _measurement as _http_measurement,
    _measurement_payload,
    _scenario as _http_scenario,
    _study as _http_study,
    _study_payload,
)
from tests.test_effect_measurement_service import _add, _scenario, _study, _timed


def _upload_path(study, measurement):
    return f"/studies/{study['id']}/measurements/{measurement['id']}/attachments"


def _form(study, measurement, **extra):
    return {"expected_version": str(study["version"]),
            "expected_measurement_sha256": measurement["measurement_sha256"], **extra}


async def _http_upload(env, study, measurement, *, actor="tech", raw=None, **kwargs):
    response = await env.request(actor, "POST", _upload_path(study, measurement),
        data=_form(study, measurement),
        files={"file": ("../../synthetic-invoice.pdf", raw if raw is not None else _pdf(2), "text/plain")}, **kwargs)
    if response.status_code == 200:
        result = response.json()["data"]
        study["version"] = result["study_version"]
        return response, result
    return response, None


def _cost_review(study, attachment, **extra):
    return {"expected_version": study["version"],
            "expected_measurement_sha256": attachment["measurement_sha256"],
            "expected_byte_sha256": attachment["byte_sha256"],
            "result": "consistent", "observed_amount": "12.345678", "observed_currency": "NGN",
            "page_numbers": [1, 2], "verification_basis": "独立合成附件第1、2页逐项核对声明金额和币种", **extra}


@pytest.mark.parametrize("kind", ["PNG", "PDF"])
def test_actual_main_private_attachment_download_and_headers(monkeypatch, tmp_path, kind):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        assert "/api/v1/effects/attachments/{attachment_id}/file" in app.openapi()["paths"]
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN", bill_reference="synthetic-private")
        raw = _png() if kind == "PNG" else _pdf(2)
        response, attachment = await _http_upload(env, study, measurement, raw=raw)
        assert response.headers.get("cache-control") == "private, no-store"
        assert attachment["mime_type"] == ("image/png" if kind == "PNG" else "application/pdf")
        assert attachment["uploaded_by"] == env.ids["tech"] and attachment["source_kind"] == "synthetic"
        assert attachment["certified_cost"] is False and attachment["verified_actual_cost"] is None
        assert "storage_key" not in attachment and str(tmp_path) not in response.text
        listed = await env.request("doc", "GET", _upload_path(study, measurement))
        assert listed.headers.get("cache-control") == "private, no-store"
        assert listed.json()["data"][0]["cost_evidence_status"] == "attached_unreviewed"
        download = await env.request("doc", "GET", f"/attachments/{attachment['id']}/file")
        assert download.content == raw
        assert download.headers["content-type"] == attachment["mime_type"]
        assert download.headers["cache-control"] == "private, no-store"
        assert download.headers["pragma"] == "no-cache"
        assert download.headers["x-content-type-options"] == "nosniff"
        extension = "png" if kind == "PNG" else "pdf"
        assert download.headers["content-disposition"] == f'attachment; filename="{attachment["id"]}.{extension}"'
        review = await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews",
            json=_cost_review(study, attachment, page_numbers=[1]))
        assert review.headers.get("cache-control") == "private, no-store"
        assert review.json()["data"]["certified_cost"] is False
        assert review.json()["data"]["verified_actual_cost"] is None
    _http_scenario(scenario)


@pytest.mark.parametrize("operation", ["upload", "list", "download", "review"])
def test_actual_main_resource_project_binding_including_global_admin(monkeypatch, tmp_path, operation):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN", bill_reference="synthetic-project")
        _, attachment = await _http_upload(env, study, measurement)
        for actor, status in [("admin", 404), ("outsider", 404)]:
            # Admin has global login/project access, but must still match this resource's project.
            if operation == "upload":
                await _http_upload(env, study, measurement, actor=actor, project=env.q, expected=status)
            elif operation == "list":
                await env.request(actor, "GET", _upload_path(study, measurement), project=env.q, expected=status)
            elif operation == "download":
                await env.request(actor, "GET", f"/attachments/{attachment['id']}/file", project=env.q, expected=status)
            else:
                await env.request(actor, "POST", f"/attachments/{attachment['id']}/reviews", project=env.q,
                    json=_cost_review(study, attachment), expected=status)
        # A user in the resource's other project also cannot use their own authorization to fetch P.
        await env.request("outsider", "GET", f"/attachments/{attachment['id']}/file", expected=403)
        async with env.factory() as db:
            assert len((await db.execute(select(EffectAttachment))).scalars().all()) == 1
            assert not (await db.execute(select(EffectCostReview))).scalars().all()
    _http_scenario(scenario)


def test_actual_main_anonymous_invalid_project_read_only_documenter_and_identity_forgery(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN")
        _, attachment = await _http_upload(env, study, measurement)
        route = f"/attachments/{attachment['id']}/file"
        await env.request(None, "GET", route, expected=401)
        await env.request("doc", "GET", route, include_project=False, expected=422)
        await env.request("doc", "GET", route, project="bad-uuid", expected=422)
        await _http_upload(env, study, measurement, actor="doc", expected=403)
        await env.request("doc", "POST", f"/attachments/{attachment['id']}/reviews",
            json=_cost_review(study, attachment), expected=403)
        await env.request("tech", "POST", _upload_path(study, measurement),
            data=_form(study, measurement, uploaded_by=env.ids["manager"]),
            files={"file": ("synthetic.pdf", _pdf(), "application/pdf")}, expected=422)
        await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews",
            json=_cost_review(study, attachment, reviewed_by=env.ids["pm"]), expected=422)
        assert (await env.request("doc", "GET", route)).content == _pdf(2)
        assert len((await env.request("doc", "GET", _upload_path(study, measurement))).json()["data"]) == 1
    _http_scenario(scenario)


def test_actual_main_unassigned_admin_cannot_be_declared_a_project_participant():
    async def scenario(env):
        available = (await env.request("tech", "GET", "/participants")).json()["data"]
        assert env.ids["admin"] not in {item["id"] for item in available}
        await env.request("tech", "POST", "/studies",
            json=_study_payload(env, participant_ids=[env.ids["tech"], env.ids["admin"]]), expected=422)
        async with env.factory() as db:
            assert not (await db.execute(select(EffectStudy))).scalars().all()
    _http_scenario(scenario)


def test_actual_main_revision_bytes_and_closed_study_never_reuse_previous_cost_check(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN")
        _, attachment = await _http_upload(env, study, measurement)
        reviewed = await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews", json=_cost_review(study, attachment))
        study["version"] = reviewed.json()["data"]["study_version"]
        revision = await env.request("tech", "POST", f"/studies/{study['id']}/measurements/{measurement['id']}/revisions",
            json={**_measurement_payload(study["version"], actual_cost="12.345678", currency="NGN"),
                  "expected_measurement_sha256": measurement["measurement_sha256"]})
        revision = revision.json()["data"]
        study["version"] = revision["study_version"]
        listed = (await env.request("doc", "GET", _upload_path(study, measurement))).json()["data"]
        assert listed[0]["current_revision"] is False and listed[0]["cost_evidence_status"] == "superseded_revision"
        assert listed[0]["all_reviews"][0]["current_match"] is False
        assert (await env.request("doc", "GET", _upload_path(study, revision))).json()["data"] == []
        await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews",
            json=_cost_review(study, attachment), expected=409)
        # Historical exact bytes remain downloadable without attributing them to the newer measurement.
        assert (await env.request("doc", "GET", f"/attachments/{attachment['id']}/file")).content == _pdf(2)
        closed = await env.request("manager", "POST", f"/studies/{study['id']}/close", json={"expected_version": study["version"]})
        study["version"] = closed.json()["data"]["version"]
        await _http_upload(env, study, revision, expected=409)
    _http_scenario(scenario)


def test_shared_invoice_independent_checks_remain_uncertified_and_not_double_summed(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env)
        first = await _add(env, study, actual_cost="12.345678", currency="NGN", bill_reference="same-synthetic-invoice")
        second = await _add(env, study, actor="other_tech", method="system", actual_cost="12.345678", currency="NGN", bill_reference="same-synthetic-invoice")
        for measurement, actor in [(first, "tech"), (second, "other_tech")]:
            attachment = await _upload(env, study, measurement, actor=actor)
            checked = await _check(env, study, attachment)
            assert checked["certified_cost"] is False and checked["verified_actual_cost"] is None
        summary = await Measurements.summary(env.db, env.users["documenter"], env.p, study["id"])
        assert summary["declared_amounts_by_currency"] == {"NGN": None}
        assert len(summary["duplicate_cost_references"]) == 1
        assert set(summary["duplicate_cost_references"][0]["measurement_ids"]) == {first["id"], second["id"]}
        assert summary["verified_actual_cost"] is None and summary["strict_savings_percent"] is None
    _scenario(scenario)


def test_actual_main_changed_private_bytes_invalidate_review_and_download(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN")
        _, attachment = await _http_upload(env, study, measurement)
        review = await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews", json=_cost_review(study, attachment))
        study["version"] = review.json()["data"]["study_version"]
        # This file was generated by this test, under its own temporary private root.
        path = tmp_path / "private-attachments" / env.p / (attachment["id"] + ".pdf")
        assert path.is_file()
        path.write_bytes(_pdf(1))
        listed = (await env.request("doc", "GET", _upload_path(study, measurement))).json()["data"]
        assert listed[0]["original_available"] is False
        assert listed[0]["cost_evidence_status"] == "unavailable"
        assert listed[0]["all_reviews"][0]["current_match"] is False
        await env.request("doc", "GET", f"/attachments/{attachment['id']}/file", expected=409)
        await env.request("pm", "POST", f"/attachments/{attachment['id']}/reviews", json=_cost_review(study, attachment), expected=409)
        async with env.factory() as db:
            assert len((await db.execute(select(EffectCostReview))).scalars().all()) == 1
    _http_scenario(scenario)


@pytest.mark.parametrize("changed", [{"observed_amount": "12.345677"}, {"observed_currency": "USD"}])
def test_actual_main_consistent_requires_each_independently_observed_cost_field(monkeypatch, tmp_path, changed):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN")
        _, attachment = await _http_upload(env, study, measurement)
        await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews",
            json=_cost_review(study, attachment, **changed), expected=422)
        async with env.factory() as db:
            assert not (await db.execute(select(EffectCostReview))).scalars().all()
            current = await db.get(EffectStudy, uuid.UUID(study["id"]))
            assert current.version == study["version"]
    _http_scenario(scenario)


def test_actual_main_json_and_csv_export_keep_exact_attachment_checks_without_cost_certification(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _http_study(env)
        measurement = await _http_measurement(env, study, actual_cost="12.345678", currency="NGN", bill_reference="synthetic-export-original")
        _, attachment = await _http_upload(env, study, measurement)
        reviewed = await env.request("manager", "POST", f"/attachments/{attachment['id']}/reviews", json=_cost_review(study, attachment))
        cost_check = reviewed.json()["data"]
        study["version"] = cost_check["study_version"]
        revised = await env.request("tech", "POST", f"/studies/{study['id']}/measurements/{measurement['id']}/revisions",
            json={**_measurement_payload(study["version"], actual_cost="15.000001", currency="NGN", bill_reference="synthetic-export-revision"),
                  "expected_measurement_sha256": measurement["measurement_sha256"]})
        revision = revised.json()["data"]
        study["version"] = revision["study_version"]

        def assert_cost_attachment(item):
            assert item["id"] == attachment["id"]
            assert item["measurement_sha256"] == measurement["measurement_sha256"]
            assert item["byte_sha256"] == attachment["byte_sha256"]
            assert item["original_available"] is True and item["current_revision"] is False
            assert item["cost_evidence_status"] == "superseded_revision"
            assert item["certified_cost"] is False and item["verified_actual_cost"] is None
            assert len(item["all_reviews"]) == 1
            check = item["all_reviews"][0]
            assert check["review_sha256"] == cost_check["review_sha256"]
            assert check["reviewed_by"] == env.ids["manager"] and check["result"] == "consistent"
            assert check["observed_amount"] == "12.345678" and check["observed_currency"] == "NGN"
            assert check["page_numbers"] == [1, 2] and check["current_match"] is False

        for format in ("json", "csv"):
            response = await env.request("doc", "GET", f"/studies/{study['id']}/export", params={"format": format})
            assert response.headers["cache-control"] == "private, no-store"
            assert response.headers["content-disposition"].endswith(f'.{format}"')
            assert "storage_key" not in response.text and str(tmp_path) not in response.text
            if format == "json":
                exported = response.json()
                assert exported["strict_effectiveness_claim"] is False
                assert exported["summary"]["verified_actual_cost"] is None
                assert exported["summary"]["strict_savings_percent"] is None
                rows = {row["id"]: row for row in exported["measurements"]}
                assert_cost_attachment(rows[measurement["id"]]["cost_attachments"][0])
                assert rows[revision["id"]]["cost_attachments"] == []
                assert rows[measurement["id"]]["verified_actual_cost"] is None
                assert rows[measurement["id"]]["currency"] == "NGN"
                assert rows[measurement["id"]]["actual_cost"] == "12.345678"
                assert rows[revision["id"]]["actual_cost"] == "15.000001"
            else:
                rows = {row["id"]: row for row in csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))}
                assert_cost_attachment(json.loads(rows[measurement["id"]]["cost_attachments"])[0])
                assert json.loads(rows[revision["id"]]["cost_attachments"]) == []
                assert rows[measurement["id"]]["verified_actual_cost"] == ""
                assert rows[measurement["id"]]["currency"] == "NGN"
                assert rows[measurement["id"]]["actual_cost"] == "12.345678"
                assert rows[revision["id"]]["actual_cost"] == "15.000001"
            assert rows[measurement["id"]]["cost_evidence_status"] == "declared_unverified"
    _http_scenario(scenario)


def test_concurrent_revision_during_attachment_listing_does_not_report_old_check_as_current(monkeypatch, tmp_path):
    _configure(monkeypatch, tmp_path)
    async def scenario(env):
        study = await _study(env)
        measurement = await _add(env, study, actual_cost="12.345678", currency="NGN")
        attachment = await _upload(env, study, measurement)
        await _check(env, study, attachment)
        original_scalar = env.db.scalar
        operator_id = env.users["tech"].id
        injected = False
        revised_id = None

        async def interleaved_scalar(statement, *args, **kwargs):
            nonlocal injected, revised_id
            result = await original_scalar(statement, *args, **kwargs)
            sql = str(statement)
            if not injected and "effect_measurements.id" in sql and "logical_id" in sql:
                injected = True
                # Commit a real newer measurement in a separate request/session after
                # the list query has captured the old latest ID, before it returns it.
                async with env.factory() as writer:
                    operator = await writer.get(User, operator_id)
                    revision = await Measurements.revise_measurement(writer, operator, env.p, study["id"], measurement["id"],
                        {**_timed(study["version"], actual_cost="12.345678", currency="NGN"),
                         "expected_measurement_sha256": measurement["measurement_sha256"]})
                    revised_id = revision["id"]
            return result

        monkeypatch.setattr(env.db, "scalar", interleaved_scalar)
        try:
            listed = await Attachments.list_attachments(env.db, env.users["documenter"], env.p, study["id"], measurement["id"])
        except HTTPException as exc:
            assert exc.status_code == 409  # A version conflict is also an acceptable retry contract.
        else:
            assert listed[0]["current_revision"] is False, "A committed newer revision must invalidate current_revision"
            assert listed[0]["all_reviews"][0]["current_match"] is False, "Old cost checks must not remain current after an interleaved revision"
        assert injected and revised_id is not None
    _scenario(scenario)
