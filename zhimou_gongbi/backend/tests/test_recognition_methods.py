"""Actual adapter calls with synthetic PNGs/providers; no DB/env/network."""
import asyncio
import copy
import hashlib
import json
import struct
import subprocess
import sys
import zlib
from argparse import Namespace
from pathlib import Path

import pytest

from app.ai.base_provider import RecognitionElements
from app.services.recognition_method_service import FIELD_KEYS, RecognitionMethodService
from tools import eval_compare, run_recognition_methods
from tools.eval_protocol import FORMAL_METHODS, FormalProtocolError, canonical_sha256, freeze_formal


def _png(colour):
    def chunk(name, content):
        return struct.pack(">I", len(content)) + name + content + struct.pack(">I", zlib.crc32(name + content))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\x00" + bytes(colour))) + chunk(b"IEND", b"")


def _source(kind, identity, authority, data, **extra):
    return {"source_kind": kind, "source_id": identity, "source_version": 1,
        "project_id": "synthetic-project", "work_task_id": "synthetic-task", "event_date": "2026-10-01",
        "known_at": "2026-10-01T11:00:00Z", "authority": authority, "data": data,
        "content_sha256": canonical_sha256(data), **extra}


def _inputs(tmp_path):
    paths, images = {}, []
    for index, colour in enumerate(((0, 0, 255), (0, 255, 0))):
        content = _png(colour)
        identity = "synthetic-image-" + str(index)
        target = tmp_path / (identity + ".png"); target.write_bytes(content)
        paths[identity] = target.name
        images.append({"image_id": identity, "sha256": hashlib.sha256(content).hexdigest(),
            "project_id": "synthetic-project", "work_task_id": "synthetic-task",
            "capture_time": "2026-10-01T10:00:00Z", "recorded_at": "2026-10-01T11:00:00Z",
            "metadata": {"workpoint_name": "Synthetic WP", "part_name": "Synthetic part"}})
    current = _source("daily_log", "synthetic-log", "saved_claim", {"personnel_count": None, "quantity_done": None, "status": "draft"})
    historical = _source("daily_log", "synthetic-history", "approved_actual", {"status": "submitted", "personnel_count": 999}, event_date="2026-09-30")
    mapping = _source("task_plan_mapping", "synthetic-mapping", "confirmed_mapping", {"p6_task_id": "synthetic-p6", "import_id": "synthetic-import"})
    p6 = _source("p6_task", "synthetic-p6", "plan_reference", {"import_id": "synthetic-import", "planned_end": "2026-10-30", "is_critical": True})
    contexts = {}
    for method in FORMAL_METHODS:
        contexts[method] = {"image_ids": [images[0]["image_id"]] if method == "single_image" else [row["image_id"] for row in images],
            "project_id": "synthetic-project", "work_task_id": "synthetic-task", "as_of": "2026-10-01", "fact_cutoff": "2026-10-01T12:00:00Z",
            "current_evidence": [] if method == "single_image" else [current],
            "approved_history": [historical] if method == "cross_record" else [],
            "p6_reference": [mapping, p6] if method == "cross_record" else []}
    samples = [{"sample_id": "synthetic-test", "split": "test", "images": images,
        "contexts": contexts, "labels": {key: "LABEL-SENTINEL-INDEPENDENT" for key in FIELD_KEYS},
        "provenance": {"source_kind": "synthetic_test", "label_kind": "synthetic_counterexample"}}]
    return samples, freeze_formal(samples), paths


class SyntheticProvider:
    model = "synthetic-provider-not-real-accuracy"
    def __init__(self, text_mutation=None, vision_mutation=None):
        self.vision, self.text = [], []
        self.text_mutation, self.vision_mutation = text_mutation, vision_mutation
    def get_provider_name(self): return "synthetic-test"
    def is_available(self): return True
    async def recognize(self, path, metadata):
        self.vision.append({"bytes": Path(path).read_bytes(), "metadata": copy.deepcopy(metadata), "path": path})
        result = RecognitionElements(**{key: "无法判断" for key in FIELD_KEYS}, rationale="Synthetic visible-only fixture")
        result.personnel = str(len(self.vision)) + "人"
        if self.vision_mutation: self.vision_mutation(result, path)
        return result
    async def complete_text(self, prompt, **kwargs):
        context = json.loads(prompt); self.text.append(copy.deepcopy(context))
        observation = next(row for row in context["sources"] if row["source_kind"] == "image_observation")
        response = {"fields": copy.deepcopy(observation["data"]["fields"]),
            "field_citations": {key: [RecognitionMethodService._observation_citation(observation, key)] for key in FIELD_KEYS}, "findings": []}
        if self.text_mutation:
            value = self.text_mutation(response, context)
            if isinstance(value, str): return value
        return json.dumps(response, ensure_ascii=False)


def _run(tmp_path, samples, manifest, paths, provider, **kwargs):
    # This suite preserves the explicitly selected per-image records variant.
    kwargs.setdefault("vision_mode", "per_image_records")
    return asyncio.run(RecognitionMethodService.execute(samples, manifest, image_paths=paths,
        image_root=tmp_path, provider_factory=lambda: provider, **kwargs))


def test_three_actual_independent_adapters_and_exact_receipts(tmp_path):
    samples, manifest, paths = _inputs(tmp_path); provider = SyntheticProvider()
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed"] * 3
    assert len(provider.vision) == 5 and len(provider.text) == 2
    assert [row["prediction"]["personnel"] for row in result["records"]] == ["1人", "2人", "4人"]
    assert len({row["execution"]["execution_id"] for row in result["records"]}) == 3
    assert len({call["call_id"] for row in result["records"] for call in row["execution"]["calls"]}) == 7
    assert [len(row["execution"]["calls"]) for row in result["records"]] == [1, 3, 3]
    assert all("LABEL-SENTINEL" not in json.dumps(row["metadata"]) for row in provider.vision)
    assert "LABEL-SENTINEL" not in json.dumps(provider.text)
    assert {row["source_id"] for row in provider.text[0]["sources"]} == {"synthetic-image-0", "synthetic-image-1", "synthetic-log"}
    assert {row["source_id"] for row in provider.text[1]["sources"]} >= {"synthetic-history", "synthetic-mapping", "synthetic-p6"}
    assert result["capabilities"]["joint_multimodal"] is False and result["can_claim_real_accuracy"] is False
    for row in result["records"]:
        receipt = row["execution"]
        assert receipt["cost_amount"] is None and receipt["currency"] is None and receipt["elapsed_ms"] >= 0
        assert all(call["status"] == "completed" and call["response_sha256"] and call["elapsed_ms"] >= 0 for call in receipt["calls"])
        assert receipt["output_contract"] == "recognition_output_v2"
        assert receipt["output_sha256"] == canonical_sha256({key: row[key] for key in ("prediction", "field_citations", "findings")})
        assert receipt["runtime_receipt_sha256"] == canonical_sha256({key: value for key, value in receipt.items() if key != "runtime_receipt_sha256"})
        assert all(not Path(call["path"]).exists() for call in provider.vision)
    report = eval_compare.compare(samples, manifest, result)
    assert [row["coverage"] for row in report["methods"]] == [1, 1, 1]
    assert report["can_claim_real_accuracy"] is False and all(row["costs"] is None for row in report["methods"])


def test_existing_factory_is_the_production_default_not_new_provider(tmp_path, monkeypatch):
    from app.ai.factory import AIServiceFactory
    samples, manifest, paths = _inputs(tmp_path); provider = SyntheticProvider(); calls = []
    def factory(): calls.append(True); return provider
    monkeypatch.setattr(AIServiceFactory, "get_active_provider", factory)
    result = asyncio.run(RecognitionMethodService.execute(samples, manifest, image_paths=paths, image_root=tmp_path,
        vision_mode="per_image_records"))
    assert len(calls) == 3 and all(row["status"] == "completed" for row in result["records"])


@pytest.mark.parametrize("mutation,error", [
    ("project", "scope_mismatch"), ("task", "scope_mismatch"), ("nested-task", "scope_mismatch"),
    ("history-draft", "history_not_approved"), ("future-history", "source_time_out_of_scope"),
    ("future-known", "source_time_out_of_scope"), ("p6-unmapped", "plan_mapping_missing"),
    ("p6-mapping-wrong-import", "plan_mapping_missing"), ("p6-authority", "plan_authority_invalid"),
    ("source-changed", "source_content_changed"), ("timezone-missing", "timestamp_timezone_missing"),
    ("label-in-context", "label_leakage"), ("duplicate-source", "duplicate_source_identity"),
])
def test_cross_record_rejects_scope_cutoff_authority_and_leaked_labels_before_model(tmp_path, mutation, error):
    samples, _, paths = _inputs(tmp_path); context = samples[0]["contexts"]["cross_record"]
    source = context["approved_history"][0]
    if mutation == "project": source["project_id"] = "other-project"
    elif mutation == "task": source["work_task_id"] = "other-task-same-wp"
    elif mutation == "nested-task": source["data"]["work_task_id"] = "other-task"; source["content_sha256"] = canonical_sha256(source["data"])
    elif mutation == "history-draft": source["data"]["status"] = "pending_review"; source["content_sha256"] = canonical_sha256(source["data"])
    elif mutation == "future-history": source["event_date"] = "2026-10-02"
    elif mutation == "future-known": source["known_at"] = "2026-10-01T12:00:01Z"
    elif mutation == "p6-unmapped": context["p6_reference"] = context["p6_reference"][1:]
    elif mutation == "p6-mapping-wrong-import": context["p6_reference"][0]["data"]["import_id"] = "other-import"; context["p6_reference"][0]["content_sha256"] = canonical_sha256(context["p6_reference"][0]["data"])
    elif mutation == "p6-authority": context["p6_reference"][1]["authority"] = "approved_actual"
    elif mutation == "source-changed": source["data"]["personnel_count"] = 1
    elif mutation == "timezone-missing": source["known_at"] = "2026-10-01T11:00:00"
    elif mutation == "label-in-context": source["data"]["nested"] = {"labels": {"personnel": "12人"}}; source["content_sha256"] = canonical_sha256(source["data"])
    elif mutation == "duplicate-source": context["approved_history"].append(copy.deepcopy(source))
    provider = SyntheticProvider(); result = _run(tmp_path, samples, freeze_formal(samples), paths, provider, methods=["cross_record"])
    assert [row["status"] for row in result["records"]] == ["not_run", "not_run", "failed"]
    assert result["records"][-1]["error_code"] == error and not provider.vision and not provider.text


@pytest.mark.parametrize("method,field,error", [("single_image", "current_evidence", "baseline_context_leakage"),
    ("single_image", "approved_history", "baseline_context_leakage"), ("evidence_check", "approved_history", "same_day_context_leakage")])
def test_method_window_does_not_silently_consume_larger_context(tmp_path, method, field, error):
    samples, _, paths = _inputs(tmp_path)
    samples[0]["contexts"][method][field] = samples[0]["contexts"]["cross_record"][field]
    provider = SyntheticProvider(); result = _run(tmp_path, samples, freeze_formal(samples), paths, provider, methods=[method])
    record = next(row for row in result["records"] if row["method_id"] == method)
    assert record["error_code"] == error and not provider.vision


@pytest.mark.parametrize("mutation,error", [("changed", "image_content_changed"), ("outside-root", "image_path_not_authorized"),
    ("date", "image_time_out_of_scope"), ("future-time", "image_time_out_of_scope"),
    ("task", "scope_mismatch"), ("missing", "image_input_missing"), ("duplicate", "duplicate_image_content")])
def test_images_are_hash_scope_and_path_bound_before_any_provider_call(tmp_path, mutation, error):
    samples, _, paths = _inputs(tmp_path)
    if mutation == "changed": (tmp_path / paths["synthetic-image-0"]).write_bytes(_png((255, 0, 0)))
    elif mutation == "outside-root": paths["synthetic-image-0"] = str(Path(__file__).resolve())
    elif mutation == "date": samples[0]["images"][0]["capture_time"] = "2026-09-30T10:00:00Z"
    elif mutation == "future-time": samples[0]["images"][0]["capture_time"] = "2026-10-01T23:00:00Z"
    elif mutation == "task": samples[0]["images"][0]["work_task_id"] = "other-task"
    elif mutation == "missing": paths.pop("synthetic-image-0")
    elif mutation == "duplicate": samples[0]["images"][1]["sha256"] = samples[0]["images"][0]["sha256"]
    provider = SyntheticProvider(); result = _run(tmp_path, samples, freeze_formal(samples), paths, provider, methods=["evidence_check"])
    assert result["records"][1]["error_code"] == error and not provider.vision


def test_verified_private_bytes_cannot_change_when_original_is_replaced(tmp_path):
    samples, manifest, paths = _inputs(tmp_path); original = tmp_path / paths["synthetic-image-0"]
    expected = original.read_bytes()
    def mutate(result, path):
        original.write_bytes(_png((255, 0, 0)))
        assert Path(path).read_bytes() == expected and Path(path) != original
    provider = SyntheticProvider(vision_mutation=mutate)
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed", "failed", "failed"]
    assert len(provider.vision) == 1


def test_all_selected_images_verified_before_any_upload(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    (tmp_path / paths["synthetic-image-1"]).write_bytes(_png((255, 0, 0)))
    provider = SyntheticProvider()
    result = _run(tmp_path, samples, manifest, paths, provider, methods=["evidence_check"])
    assert result["records"][1]["error_code"] == "image_content_changed" and not provider.vision


@pytest.mark.parametrize("mutation", ["unknown", "version", "hash", "field", "value", "no-current", "history-only", "invalid-json", "missing-field", "unexpected-field"])
def test_model_citations_format_and_current_authority_are_checked(tmp_path, mutation):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context):
        ref = response["field_citations"]["personnel"][0]
        if mutation == "unknown": ref["source_id"] = "other-task-photo"
        elif mutation == "version": ref["source_version"] = "old-attempt"
        elif mutation == "hash": ref["content_sha256"] = "a" * 64
        elif mutation == "field": ref["field_path"] = "fields.not_a_field"
        elif mutation == "value": ref["value"] = "300人"
        elif mutation == "no-current": response["field_citations"]["personnel"] = []
        elif mutation == "history-only":
            source = next(row for row in context["sources"] if row["source_id"] == "synthetic-history")
            response["field_citations"]["personnel"] = [{key: source[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")} | {"field_path": "personnel_count", "value": 999}]
        elif mutation == "invalid-json": return "not JSON SECRET-do-not-echo"
        elif mutation == "missing-field": response["fields"].pop("process")
        elif mutation == "unexpected-field": response["fields"]["quantity_done"] = "100m³"
    provider = SyntheticProvider(text_mutation=alter)
    result = _run(tmp_path, samples, manifest, paths, provider, methods=["cross_record"])
    record = result["records"][-1]
    assert record["status"] == "failed" and record["prediction"] is None
    assert "SECRET" not in json.dumps(result)
    report = eval_compare.compare(samples, manifest, result)
    assert report["methods"][-1]["failed"] == 1 and report["methods"][-1]["coverage"] == 0
    assert report["methods"][-1]["fields"] == {}


@pytest.mark.parametrize("field,value", [("personnel", "30人"), ("personnel", "2人次"),
    ("personnel", "2人，另有20人"), ("machinery", "3台班")])
def test_valid_id_citation_cannot_smuggle_unobserved_numbers_or_units(tmp_path, field, value):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context): response["fields"][field] = value
    provider = SyntheticProvider(text_mutation=alter)
    result = _run(tmp_path, samples, manifest, paths, provider, methods=["evidence_check"])
    assert result["records"][1]["status"] == "failed"
    assert result["records"][1]["error_code"] == ("current_field_value_unknown" if field == "machinery" else "current_numeric_value_or_unit_unsupported")


def test_valid_current_source_but_irrelevant_field_is_not_evidence(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context):
        response["fields"]["process"] = "浇筑混凝土"
        response["field_citations"]["process"] = copy.deepcopy(response["field_citations"]["personnel"])
    result = _run(tmp_path, samples, manifest, paths, SyntheticProvider(text_mutation=alter), methods=["cross_record"])
    assert result["records"][-1]["error_code"] == "current_field_citation_invalid"


@pytest.mark.parametrize("field,value", [("issues", "无问题"), ("completion_status", "全部完成"), ("process", "浇筑混凝土")])
def test_text_cannot_turn_unknown_current_reference_into_asserted_fact(tmp_path, field, value):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context): response["fields"][field] = value
    result = _run(tmp_path, samples, manifest, paths, SyntheticProvider(text_mutation=alter), methods=["evidence_check"])
    assert result["records"][1]["error_code"] == "current_field_value_unknown"


def test_text_cannot_reverse_known_current_issue_even_with_exact_source_quote(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    def vision(result, path): result.issues = "钢筋保护层不足"
    def text(response, context): response["fields"]["issues"] = "无问题"
    provider = SyntheticProvider(text_mutation=text, vision_mutation=vision)
    result = _run(tmp_path, samples, manifest, paths, provider, methods=["cross_record"])
    assert result["records"][-1]["error_code"] == "current_text_value_unsupported"


@pytest.mark.parametrize("field,before,after", [("completion_status", "未完成30m³", "已完成30m³"),
    ("issues", "发现3处裂缝", "未发现3处裂缝"), ("personnel", "未见12人", "12人"),
    ("machinery", "缺少3台", "3台")])
def test_equal_numbers_do_not_allow_reversing_current_text_state(tmp_path, field, before, after):
    samples, manifest, paths = _inputs(tmp_path)
    def vision(result, path): setattr(result, field, before)
    def text(response, context): response["fields"][field] = after
    result = _run(tmp_path, samples, manifest, paths, SyntheticProvider(text_mutation=text, vision_mutation=vision), methods=["cross_record"])
    assert result["records"][-1]["error_code"] == "current_text_value_unsupported"


@pytest.mark.parametrize("field,value", [("personnel", "12人次"), ("machinery", "3台班")])
def test_current_known_count_units_remain_distinct(tmp_path, field, value):
    samples, manifest, paths = _inputs(tmp_path)
    def vision(result, path): result.personnel = "12人"; result.machinery = "3台"
    def text(response, context): response["fields"][field] = value
    result = _run(tmp_path, samples, manifest, paths, SyntheticProvider(text_mutation=text, vision_mutation=vision), methods=["cross_record"])
    assert result["records"][-1]["error_code"] == "current_numeric_value_or_unit_unsupported"


@pytest.mark.parametrize("key,value", [("project_id", "other-project"), ("work_task_id", "other-task"),
    ("as_of", "2026-09-30"), ("fact_cutoff", "2026-10-01T11:00:00Z")])
def test_same_sample_cannot_compare_three_different_tasks_or_cutoffs(tmp_path, key, value):
    samples, _, paths = _inputs(tmp_path)
    samples[0]["contexts"]["single_image"][key] = value
    provider = SyntheticProvider()
    with pytest.raises(FormalProtocolError, match="同一样本三方法"):
        _run(tmp_path, samples, freeze_formal(samples), paths, provider)
    assert not provider.vision and not provider.text


@pytest.mark.parametrize("mutation", ["baseline-missing", "cross-image-different", "current-different"])
def test_same_day_window_remains_constant_between_evidence_and_cross_record(tmp_path, mutation):
    samples, _, paths = _inputs(tmp_path)
    if mutation == "baseline-missing":
        for method in ("evidence_check", "cross_record"):
            samples[0]["contexts"][method]["image_ids"] = ["synthetic-image-1"]
    elif mutation == "cross-image-different": samples[0]["contexts"]["cross_record"]["image_ids"] = ["synthetic-image-0"]
    else: samples[0]["contexts"]["cross_record"]["current_evidence"] = []
    provider = SyntheticProvider()
    with pytest.raises(FormalProtocolError, match="相同当日"):
        _run(tmp_path, samples, freeze_formal(samples), paths, provider)
    assert not provider.vision


def test_typed_current_personnel_count_can_be_cited_without_guessing_history(tmp_path):
    samples, _, paths = _inputs(tmp_path)
    for method in ("evidence_check", "cross_record"):
        source = samples[0]["contexts"][method]["current_evidence"][0]
        source["data"]["personnel_count"] = 12; source["content_sha256"] = canonical_sha256(source["data"])
    def alter(response, context):
        source = next(row for row in context["sources"] if row["source_id"] == "synthetic-log")
        response["fields"]["personnel"] = "12人"
        response["field_citations"]["personnel"] = [{key: source[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")} | {"field_path": "personnel_count", "value": 12}]
    result = _run(tmp_path, samples, freeze_formal(samples), paths, SyntheticProvider(text_mutation=alter))
    assert result["records"][1]["prediction"]["personnel"] == "12人"
    assert result["records"][-1]["prediction"]["personnel"] == "12人"
    assert result["records"][-1]["execution"]["fact_authority"] == "unconfirmed_model_candidate"


def test_current_null_remains_null_and_is_scored_as_miss(tmp_path):
    samples, _, paths = _inputs(tmp_path)
    samples[0]["labels"]["personnel"] = "12人"
    provider = SyntheticProvider(vision_mutation=lambda result, path: setattr(result, "personnel", None))
    manifest = freeze_formal(samples); result = _run(tmp_path, samples, manifest, paths, provider)
    assert all(row["status"] == "completed" and row["prediction"]["personnel"] is None for row in result["records"])
    report = eval_compare.compare(samples, manifest, result)
    assert all(row["fields"]["personnel"]["miss"] == 1 for row in report["methods"])


def test_one_failed_method_does_not_copy_baseline_or_abort_later_method(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context):
        if context["method_id"] == "evidence_check": return "broken JSON"
    provider = SyntheticProvider(text_mutation=alter)
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed", "failed", "completed"]
    assert result["records"][1]["prediction"] is None and result["records"][-1]["prediction"]["personnel"] == "4人"
    assert len(provider.vision) == 5 and len(provider.text) == 2


def test_caller_mutations_during_await_cannot_change_frozen_queue(tmp_path):
    samples, manifest, paths = _inputs(tmp_path); original = copy.deepcopy(manifest)
    def mutate(result, path):
        samples[0]["labels"]["personnel"] = "INJECTED-LABEL"
        manifest["queue"][-1]["input_context_sha256"] = "f" * 64
        manifest["samples"][0]["snapshot"]["contexts"]["cross_record"]["approved_history"] = []
    result = _run(tmp_path, samples, manifest, paths, SyntheticProvider(vision_mutation=mutate))
    assert all(row["status"] == "completed" for row in result["records"])
    assert result["records"][-1]["execution"]["input_context_sha256"] == original["queue"][-1]["input_context_sha256"]
    assert "INJECTED-LABEL" not in json.dumps(result)


@pytest.mark.parametrize("stage", ["vision", "text"])
@pytest.mark.parametrize("value", ["无法判断，暂记0m³", "无法判断，暂记零m³", "看不清，估计12人"])
def test_refusal_with_unfounded_numbers_never_becomes_completed(tmp_path, stage, value):
    samples, manifest, paths = _inputs(tmp_path)
    def text(response, context): response["fields"]["personnel"] = value
    def vision(result, path): result.personnel = value
    provider = SyntheticProvider(text_mutation=text if stage == "text" else None, vision_mutation=vision if stage == "vision" else None)
    result = _run(tmp_path, samples, manifest, paths, provider, methods=["evidence_check"])
    assert result["records"][1]["error_code"] == "refusal_contains_unfounded_numbers"


def test_provider_failure_not_available_and_non_ai_do_not_turn_into_fallback(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    class Failing(SyntheticProvider):
        async def recognize(self, *args): raise RuntimeError("SECRET-key-and-source-text")
    result = _run(tmp_path, samples, manifest, paths, Failing())
    assert all(row["status"] == "failed" and row["prediction"] is None and row["error_code"] == "provider_failed" for row in result["records"])
    assert "SECRET" not in json.dumps(result) and all(row["execution"]["calls"][0]["status"] == "failed" for row in result["records"])
    provider = SyntheticProvider(); provider.is_available = lambda: False
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert all(row["error_code"] == "provider_unavailable" for row in result["records"]) and not provider.vision
    provider = SyntheticProvider(vision_mutation=lambda value, path: setattr(value, "is_demo", True))
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert all(row["error_code"] == "non_ai_or_invalid_vision_result" for row in result["records"])


def test_frozen_context_drift_and_unknown_method_fail_before_calls(tmp_path):
    samples, manifest, paths = _inputs(tmp_path); provider = SyntheticProvider()
    samples[0]["contexts"]["cross_record"]["as_of"] = "2026-10-02"
    with pytest.raises(FormalProtocolError): _run(tmp_path, samples, manifest, paths, provider)
    assert not provider.vision
    with pytest.raises(FormalProtocolError): _run(tmp_path, samples, freeze_formal(samples), paths, provider, methods=["invented-method"])


def test_dry_run_keeps_queue_not_run_without_factory_or_file_reads(tmp_path):
    samples, manifest, _ = _inputs(tmp_path)
    def forbidden(): raise AssertionError("must not resolve provider")
    result = asyncio.run(RecognitionMethodService.execute(samples, manifest, image_paths={}, image_root="does-not-exist",
        provider_factory=forbidden, execute=False))
    assert len(result["records"]) == 3 and all(row["execution"] is None and row["prediction"] is None and row["status"] == "not_run" for row in result["records"])
    assert all(row["coverage"] == 0 for row in eval_compare.compare(samples, manifest, result)["methods"])


def test_cli_actual_invocation_no_overwrite_and_compare_compatibility(tmp_path, capsys):
    samples, manifest, paths = _inputs(tmp_path)
    for name, value in (("set.json", samples), ("manifest.json", manifest), ("images.json", paths)):
        (tmp_path / name).write_text(json.dumps(value), encoding="utf-8")
    args = Namespace(set=str(tmp_path / "set.json"), manifest=str(tmp_path / "manifest.json"), image_map=str(tmp_path / "images.json"),
        image_root=str(tmp_path), execute=True, methods=None, out_dir=str(tmp_path / "run"), vision_mode="per_image_records")
    provider = SyntheticProvider(); assert asyncio.run(run_recognition_methods.main_async(args, provider_factory=lambda: provider)) == 0
    result = json.loads((tmp_path / "run" / "results.json").read_text(encoding="utf-8"))
    assert len(eval_compare.compare(samples, manifest, result)["queue"]) == 3
    assert len(provider.vision) == 5 and '"completed": 3' in capsys.readouterr().out
    with pytest.raises(FileExistsError): asyncio.run(run_recognition_methods.main_async(args, provider_factory=lambda: provider))
    assert len(provider.vision) == 5


def test_cli_dry_run_in_fresh_process_does_not_import_ai_config_or_database(tmp_path):
    samples, manifest, _ = _inputs(tmp_path)
    for name, value in (("set.json", samples), ("manifest.json", manifest)):
        (tmp_path / name).write_text(json.dumps(value), encoding="utf-8")
    code = """import sys, importlib.abc
class Block(importlib.abc.MetaPathFinder):
 def find_spec(self, fullname, *args):
  if fullname == 'app.ai' or fullname == 'app.config' or fullname.startswith('app.database'):
   raise AssertionError('Forbidden runtime import: ' + fullname)
sys.meta_path.insert(0, Block())
from tools.run_recognition_methods import main
raise SystemExit(main(sys.argv[1:]))
"""
    command = [sys.executable, "-X", "utf8", "-c", code, "--strict", "--set", str(tmp_path / "set.json"),
        "--manifest", str(tmp_path / "manifest.json"), "--out-dir", str(tmp_path / "dry")]
    process = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=25)
    assert process.returncode == 0, process.stderr
    result = json.loads((tmp_path / "dry" / "results.json").read_text(encoding="utf-8"))
    assert all(row["status"] == "not_run" for row in result["records"])
