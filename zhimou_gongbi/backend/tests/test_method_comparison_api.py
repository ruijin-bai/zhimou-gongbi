"""R09 memory-only HTTP and strict scoring; all identities/data are synthetic."""
import asyncio
import copy
import json
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException, Request
from sqlalchemy import event

from app.models.project import Project
from app.models.user import User, UserRole
from app.services import method_comparison_service as svc
from tests.test_c05_findings_evaluation import fixture_data, finding, record
from tests.test_measure_decisions import _run
from tests.test_measure_decisions_registered import _app
from tools import eval_compare, eval_protocol


PROJECT = str(uuid4())


def documents(project_id=PROJECT, labelled=True):
    samples, _, ref = fixture_data(labels=False)
    samples = json.loads(json.dumps(samples).replace("synthetic-project", str(project_id)))
    manifest = eval_protocol.freeze_formal(samples)
    if labelled:
        labels = fixture_data()[0][0]["finding_labels"]
        for method in eval_protocol.FORMAL_METHODS:
            labels["methods"][method]["input_context_sha256"] = manifest["samples"][0]["context_sha256"][method]
        samples[0]["finding_labels"] = labels
        manifest = eval_protocol.freeze_formal(samples)
    rows = [record(manifest, "cross_record", [finding(ref)])]
    payload = {"protocol": "formal_v2", "manifest_sha256": manifest["manifest_sha256"], "records": rows}
    return samples, manifest, payload


def parts(docs, jsonl=False):
    return {key: (("\n".join(json.dumps(row) for row in value) if key == "set" and jsonl else json.dumps(value)).encode(), key == "set" and jsonl)
            for key, value in zip(("set", "manifest", "results"), docs)}


def files(docs, jsonl=False):
    return [(key, (key + (".jsonl" if lines else ".json"), raw, "application/json")) for key, (raw, lines) in parts(docs, jsonl).items()]


def test_recomputes_exact_cli_scores_preserves_queue_and_source_dialog():
    docs = documents()
    expected = eval_compare.compare(*docs)
    out = svc.inspect_documents(parts(docs), PROJECT)
    assert out["read_only"] is True and out["persisted"] is False and out["can_claim_real_accuracy"] is False
    actual = copy.deepcopy(out["comparison"])
    for case in actual["cases"]:
        assert case.pop("context_source_validation") == "passed"
        sources = case.pop("context_sources")
        assert any(source["source_kind"] == "image_input" and source["data"] == {"byte_sha256": "a" * 64} for source in sources)
    assert actual == expected
    assert len(actual["queue"]) == 3 and [row["status"] for row in actual["queue"]].count("not_run") == 2
    assert actual["methods"][2]["findings"]["true_positive"] == 1
    assert out["declarations"] == {"source_and_label_evidence_verified": False, "external_execution_verified": False}


def test_jsonl_and_legacy_missing_labels_remain_unknown():
    docs = documents(labelled=False)
    docs[0][0]["contexts"]["single_image"].pop("fact_cutoff")
    docs = (docs[0], eval_protocol.freeze_formal(docs[0]), docs[2])
    docs[2].update(manifest_sha256=docs[1]["manifest_sha256"], records=[])
    out = svc.inspect_documents(parts(docs, jsonl=True), PROJECT)
    assert out["comparison"]["cases"][0]["context_source_validation"] == "legacy_unverified"
    assert all(row["findings"]["true_positive"] is None for row in out["comparison"]["methods"])
    assert all(row["findings"]["label_coverage"] == 0 for row in out["comparison"]["methods"])


@pytest.mark.parametrize("component", ["prediction", "field_citations", "findings"])
def test_complete_output_tamper_rejected(component):
    docs = documents()
    docs[2]["records"][0][component] = [] if component == "findings" else {"changed": "synthetic"}
    with pytest.raises(HTTPException) as error:
        svc.inspect_documents(parts(docs), PROJECT)
    assert error.value.status_code == 422


@pytest.mark.parametrize("raw", [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":Infinity}', b'{"x":1e999}', b'"\\ud800"', b'[' * 30 + b'0' + b']' * 30, b'[' * 2000 + b'0' + b']' * 2000, b'{"x":' + b'9' * 5000 + b'}'])
def test_json_rejects_duplicates_nonfinite_surrogate_and_depth(raw):
    value = parts(documents()); value["results"] = (raw, False)
    with pytest.raises(HTTPException) as error:
        svc.inspect_documents(value, PROJECT)
    assert error.value.status_code == 422
    assert error.value.headers["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("mutation", ["missing", "foreign", "nested", "empty", "train_foreign"])
def test_explicit_scope_is_required_and_all_splits_checked(mutation):
    docs = documents(labelled=False)
    sample = docs[0][0]
    if mutation == "missing": sample["contexts"]["single_image"].pop("project_id")
    elif mutation == "foreign": sample["contexts"]["single_image"]["project_id"] = str(uuid4())
    elif mutation == "nested": sample["contexts"]["cross_record"]["nested"] = {"project_id": str(uuid4())}
    elif mutation == "empty": sample["project_id"] = ""
    else:
        extra = copy.deepcopy(sample); extra.update(sample_id="synthetic-train", split="train", project_id=str(uuid4()))
        docs[0].append(extra)
    with pytest.raises(HTTPException) as error:
        svc.inspect_documents(parts(docs), PROJECT)
    assert error.value.status_code == 422


def test_bad_citation_is_scored_not_discarded_or_whole_request_failure():
    docs = documents()
    wrong = docs[2]["records"][0]["findings"][0]
    wrong["citations"][0]["value"] = 30
    row = docs[2]["records"][0]
    row["execution"]["output_sha256"] = eval_protocol.canonical_sha256({key: row[key] for key in ("prediction", "field_citations", "findings")})
    result = svc.inspect_documents(parts(docs), PROJECT)["comparison"]
    metrics = result["methods"][2]["findings"]
    assert (metrics["true_positive"], metrics["false_positive"], metrics["false_negative"]) == (0, 1, 1)
    assert result["queue"][2]["findings"][0]["citations"][0]["value"] == 30


@pytest.mark.parametrize("kind", ["samples", "records", "sources", "images", "string", "nodes"])
def test_public_limits_reject_without_truncating(kind):
    docs = documents(labelled=False)
    if kind == "samples": docs[0].extend(copy.deepcopy(docs[0][0]) for _ in range(200))
    elif kind == "records": docs[2]["records"] = [{}] * 601
    elif kind == "sources": docs[0][0]["contexts"]["cross_record"]["approved_history"] = [{}] * 201
    elif kind == "images": docs[0][0]["images"] *= 33
    elif kind == "string": docs[2]["extra"] = "x" * 16385
    else: docs[2]["extra"] = [None] * 60001
    with pytest.raises(HTTPException) as error:
        svc.inspect_documents(parts(docs), PROJECT)
    assert error.value.status_code == 422


@pytest.mark.parametrize("role", ["admin", "technician", "documenter", "project_manager"])
def test_registered_http_project_roles_read_only_and_no_store(role):
    async def case(db, ids):
        app, identity = _app(db, ids)
        user = await db.get(User, ids["tech"])
        user.role = UserRole(role)
        await db.commit()
        identity["id"] = ids["tech"]
        writes = []
        def trace(_connection, _cursor, statement, *_):
            if statement.lstrip().split()[0].upper() in {"INSERT", "UPDATE", "DELETE"}:
                writes.append(statement)
        event.listen(db.bind.sync_engine, "before_cursor_execute", trace)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
                response = await client.post("/api/v1/method-comparisons/inspect", params={"project_id": ids["project"]}, files=files(documents(ids["project"]), jsonl=True))
                assert response.status_code == 200, response.text
                assert response.headers["cache-control"] == "private, no-store"
                assert response.json()["data"]["comparison"]["methods"][2]["findings"]["true_positive"] == 1
                assert not writes
        finally:
            event.remove(db.bind.sync_engine, "before_cursor_execute", trace)
    _run(case)


def test_registered_http_denies_foreign_inactive_missing_project_and_anonymous():
    async def case(db, ids):
        app, identity = _app(db, ids)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            path = "/api/v1/method-comparisons/inspect"
            identity["id"] = ids["outsider"]
            response = await client.post(path, params={"project_id": ids["project"]}, files=files(documents(ids["project"])))
            assert response.status_code == 403
            identity["id"] = ids["admin"]
            for pid in (str(uuid4()), ids["project"]):
                if pid == ids["project"]:
                    project = await db.get(Project, pid); project.is_active = False; await db.commit()
                response = await client.post(path, params={"project_id": pid}, files=files(documents(pid)))
                assert response.status_code == 404
            assert (await client.post(path)).status_code == 422
            from app.dependencies import get_current_user
            app.dependency_overrides.pop(get_current_user)
            assert (await client.post(path, params={"project_id": ids["project"]})).status_code == 401
    _run(case)


def test_registered_http_multipart_limits_extensions_and_safe_error():
    async def case(db, ids):
        app, _ = _app(db, ids)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
            path = "/api/v1/method-comparisons/inspect?project_id=" + ids["project"]
            docs = documents(ids["project"])
            uploaded = files(docs)
            for bad in (uploaded[:2], uploaded + uploaded[:1], [("set", ("bad.exe", b"[]"))] + uploaded[1:]):
                response = await client.post(path, files=bad)
                assert response.status_code == 422
            response = await client.post(path, files=[("set", ("set.json", b"x" * (svc.LIMITS["file_bytes"] + 1)))] + uploaded[1:])
            assert response.status_code == 413 and response.headers["cache-control"] == "private, no-store"
            docs[2]["records"][0]["execution"]["input_context_sha256"] = "C:/private/synthetic-secret"
            response = await client.post(path, files=files(docs))
            assert response.status_code == 422 and "synthetic-secret" not in response.text
            assert "C:/private" not in response.text
    _run(case)


def test_total_body_limit_without_disk_or_content_length_trust():
    async def case():
        async def receive():
            return {"type": "http.request", "body": b"x" * (svc.LIMITS["total_body_bytes"] + 1), "more_body": False}
        request = Request({"type": "http", "headers": [(b"content-type", b"multipart/form-data; boundary=synthetic")]}, receive)
        with pytest.raises(HTTPException) as error:
            await svc.read_uploads(request)
        assert error.value.status_code == 413
        assert error.value.headers["Cache-Control"] == "private, no-store"
    asyncio.run(case())


def test_openapi_exposes_three_files_and_existing_permission():
    import inspect
    from app.api.method_comparisons import inspect_comparison
    from app.api.router import api_router
    from app.core.permission_codes import Permissions
    from fastapi import FastAPI
    app = FastAPI(); app.include_router(api_router, prefix="/api/v1")
    path = "/api/v1/method-comparisons/inspect"
    schema = app.openapi()["paths"][path]["post"]["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert set(schema["required"]) == {"set", "manifest", "results"}
    dependency = inspect.signature(inspect_comparison).parameters["user"].default.dependency
    assert dependency.permission_code == Permissions.RECOGNITION_VIEW
