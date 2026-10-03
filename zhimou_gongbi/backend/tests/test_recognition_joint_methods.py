"""Frozen joint-method counterexamples over real synthetic PNG bytes; no network."""
import asyncio
import copy
import hashlib
import json
from argparse import Namespace
from pathlib import Path

import pytest

from app.ai.base_provider import prepare_multimodal_images
from app.services.recognition_method_service import FIELD_KEYS, RecognitionMethodService
from tests.test_recognition_methods import SyntheticProvider, _inputs, _png, _source
from tools import eval_compare, run_recognition_methods
from tools.eval_protocol import FormalProtocolError, canonical_sha256, freeze_formal


class JointProvider(SyntheticProvider):
    supports_joint_images = True

    def __init__(self, mutation=None, file_mutation=None):
        super().__init__()
        self.joint = []
        self.mutation, self.file_mutation = mutation, file_mutation

    async def complete_multimodal(self, images, prompt, **kwargs):
        # Decode the actual files through the real image-input boundary, rather
        # than accepting an ID-only stand-in for a multimodal invocation.
        prepared = prepare_multimodal_images(images)
        context = json.loads(prompt)
        call = {"images": copy.deepcopy(images), "context": copy.deepcopy(context),
                "sha256": [hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest() for row in images],
                "prepared": prepared, "kwargs": kwargs}
        self.joint.append(call)
        observations = []
        for index, item in enumerate(images):
            fields = {key: "无法判断" for key in FIELD_KEYS}
            fields["personnel"] = str(len(self.joint) * 3 + index + 1) + "人"
            observations.append({"image_id": item["source_image_id"], "fields": fields,
                                 "rationale": "Synthetic image candidate, not a verified fact"})
        first = observations[0]
        response = {"observations": observations, "fields": copy.deepcopy(first["fields"]),
                    "field_sources": {key: [{"source_kind": "image_observation", "source_id": first["image_id"],
                        "field_path": "fields." + key}] for key in FIELD_KEYS}, "findings": []}
        if self.file_mutation:
            self.file_mutation(images, context)
            call["sha256_after_await"] = [hashlib.sha256(Path(row["path"]).read_bytes()).hexdigest() for row in images]
        if self.mutation:
            replacement = self.mutation(response, context)
            if replacement is not None:
                return replacement
        return json.dumps(response, ensure_ascii=False, allow_nan=False)


def _run(tmp_path, samples, manifest, paths, provider, **kwargs):
    return asyncio.run(RecognitionMethodService.execute(samples, manifest, image_paths=paths,
        image_root=tmp_path, provider_factory=lambda: provider, **kwargs))


def _sealed(row):
    receipt = row["execution"]
    assert receipt["runtime_receipt_sha256"] == canonical_sha256({
        key: value for key, value in receipt.items() if key != "runtime_receipt_sha256"})
    assert receipt["elapsed_ms"] >= 0
    assert receipt["cost_amount"] is None and receipt["currency"] is None
    for call in receipt["calls"]:
        assert call["elapsed_ms"] >= 0 and call["request_sha256"]


def test_default_runs_three_independent_calls_with_current_images_in_each_joint_request(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    provider = JointProvider()
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert result["vision_mode"] == "joint_images"
    assert [row["status"] for row in result["records"]] == ["completed"] * 3
    assert len(provider.vision) == 1 and len(provider.joint) == 2 and not provider.text
    assert [row["prediction"]["personnel"] for row in result["records"]] == ["1人", "4人", "7人"]
    assert [len(row["execution"]["calls"]) for row in result["records"]] == [1, 1, 1]
    assert len({row["execution"]["execution_id"] for row in result["records"]}) == 3
    assert len({row["execution"]["calls"][0]["call_id"] for row in result["records"]}) == 3
    expected_ids = [row["image_id"] for row in samples[0]["images"]]
    expected_hashes = [row["sha256"] for row in samples[0]["images"]]
    for call in provider.joint:
        assert [row["source_image_id"] for row in call["images"]] == expected_ids
        assert [row[0] for row in call["prepared"]] == expected_ids
        assert all(row[1].startswith("data:image/png;base64,") for row in call["prepared"])
        assert call["sha256"] == expected_hashes
        assert all(not Path(row["path"]).is_relative_to(tmp_path) and not Path(row["path"]).exists() for row in call["images"])
        assert [row["image_id"] for row in call["context"]["images"]] == expected_ids
        assert [row["sha256"] for row in call["context"]["images"]] == expected_hashes
        assert "LABEL-SENTINEL" not in json.dumps(call["context"])
    assert {row["source_id"] for row in provider.joint[0]["context"]["sources"]} == {"synthetic-log", *expected_ids}
    assert {row["source_id"] for row in provider.joint[1]["context"]["sources"]} == {
        "synthetic-log", "synthetic-history", "synthetic-mapping", "synthetic-p6", *expected_ids}
    for row in result["records"]:
        _sealed(row)
        assert row["execution"]["output_contract"] == "recognition_output_v2"
        assert row["execution"]["output_sha256"] == canonical_sha256({key: row[key] for key in ("prediction", "field_citations", "findings")})
    assert result["capabilities"]["joint_multimodal"] is True
    assert result["capabilities"]["writes_business_facts"] is False
    assert result["can_claim_real_accuracy"] is False
    assert str(tmp_path) not in json.dumps(result)
    report = eval_compare.compare(samples, manifest, result)
    assert [row["coverage"] for row in report["methods"]] == [1, 1, 1]
    assert report["can_claim_real_accuracy"] is False and all(row["costs"] is None for row in report["methods"])


def test_joint_selectors_are_bound_to_actual_call_versions_and_frozen_hashes(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    def finding(response, context):
        response["observations"].reverse()  # IDs, rather than response order, own the observations.
        response["findings"] = [{"title": "Historical contrast", "detail": "Compare only; do not adopt as current actual",
            "severity": "info", "citations": [{"source_kind": "daily_log", "source_id": "synthetic-history", "field_path": "personnel_count"}]}]
    result = _run(tmp_path, samples, manifest, paths, JointProvider(mutation=finding), methods=["cross_record"])
    row = result["records"][2]
    assert row["status"] == "completed"
    receipt = row["execution"]
    sources = receipt["observation_sources"]
    refs = row["field_citations"]["personnel"]
    source = next(item for item in sources if item["source_id"] == refs[0]["source_id"])
    assert refs[0]["source_version"] == receipt["calls"][0]["call_id"] == source["source_version"]
    assert refs[0]["content_sha256"] == source["content_sha256"] == canonical_sha256(source["data"])
    assert refs[0]["value"] == source["data"]["fields"]["personnel"]
    assert source["data"]["image_sha256"] == samples[0]["images"][0]["sha256"]
    historical = samples[0]["contexts"]["cross_record"]["approved_history"][0]
    assert row["findings"][0]["citations"][0] == {key: historical[key] for key in (
        "source_kind", "source_id", "source_version", "content_sha256")} | {"field_path": "personnel_count", "value": 999}
    assert row["findings"][0]["suggestion"] is None
    _sealed(row)


@pytest.mark.parametrize("mutation,error", [
    ("sum-views", "current_numeric_value_or_unit_unsupported"),
    ("missing-current-ref", "current_evidence_missing"),
    ("history", "current_evidence_missing"), ("p6", "current_evidence_missing"),
    ("work-target", "current_evidence_missing"),
    ("unrelated-field", "current_field_citation_invalid"),
    ("reversed-text", "current_text_value_unsupported"),
    ("unknown-now-number", "current_field_value_unknown"),
    ("changed-unit", "current_numeric_value_or_unit_unsupported"),
    ("foreign-source", "citation_source_invalid"), ("invalid-path", "citation_field_invalid"),
    ("mixed-refusal", "refusal_contains_unfounded_numbers"),
])
def test_joint_candidates_cannot_sum_views_or_borrow_history_plan_target_or_wrong_fields(tmp_path, mutation, error):
    samples, _, paths = _inputs(tmp_path)
    # Current task configuration is a target, never evidence of actual personnel.
    target = _source("work_task", "synthetic-target", "configured_target", {"personnel_count": 20})
    for method in ("evidence_check", "cross_record"):
        samples[0]["contexts"][method]["current_evidence"].append(target)
    def alter(response, context):
        refs = response["field_sources"]["personnel"]
        if mutation == "sum-views":
            response["fields"]["personnel"] = "9人"
            refs.append({"source_kind": "image_observation", "source_id": "synthetic-image-1", "field_path": "fields.personnel"})
        elif mutation == "missing-current-ref": response["field_sources"].pop("personnel")
        elif mutation == "history":
            response["fields"]["personnel"] = "999人"
            refs[0] = {"source_kind": "daily_log", "source_id": "synthetic-history", "field_path": "personnel_count"}
        elif mutation == "p6":
            response["fields"]["personnel"] = "20人"
            refs[0] = {"source_kind": "p6_task", "source_id": "synthetic-p6", "field_path": "is_critical"}
        elif mutation == "work-target":
            response["fields"]["personnel"] = "20人"
            refs[0] = {"source_kind": "work_task", "source_id": "synthetic-target", "field_path": "personnel_count"}
        elif mutation == "unrelated-field": refs[0]["field_path"] = "fields.machinery"
        elif mutation == "reversed-text":
            response["observations"][0]["fields"]["personnel"] = "人员正在搬运材料"
            response["fields"]["personnel"] = "人员正在操作机械"
        elif mutation == "unknown-now-number": response["observations"][0]["fields"]["personnel"] = "无法判断"
        elif mutation == "changed-unit": response["fields"]["personnel"] = "4台"
        elif mutation == "foreign-source": refs[0]["source_id"] = "other-project-image"
        elif mutation == "invalid-path": refs[0]["field_path"] = "fields.invented"
        elif mutation == "mixed-refusal": response["fields"]["personnel"] = "无法判断，暂记0人"
    provider = JointProvider(mutation=alter)
    result = _run(tmp_path, samples, freeze_formal(samples), paths, provider, methods=["cross_record"])
    assert [row["status"] for row in result["records"]] == ["not_run", "not_run", "failed"]
    row = result["records"][2]
    assert row["error_code"] == error and row["prediction"] is None
    assert len(provider.joint) == 1 and not provider.vision and not provider.text
    _sealed(row)


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "foreign", "extra"])
def test_joint_observations_cover_exact_sent_images(tmp_path, mutation):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context):
        if mutation == "missing": response["observations"].pop()
        elif mutation == "duplicate": response["observations"][1]["image_id"] = response["observations"][0]["image_id"]
        elif mutation == "foreign": response["observations"][1]["image_id"] = "historical-or-other-project-image"
        else: response["observations"].append(copy.deepcopy(response["observations"][0]))
    result = _run(tmp_path, samples, manifest, paths, JointProvider(mutation=alter), methods=["evidence_check"])
    assert result["records"][1]["error_code"] == "joint_observation_scope_invalid"
    assert result["records"][1]["prediction"] is None


@pytest.mark.parametrize("raw", ["", "{", "{}", "[]", "null", "```json\n{}\n```", 42, None])
def test_invalid_or_truncated_joint_output_preserves_failed_queue_without_baseline_copy(tmp_path, raw):
    samples, manifest, paths = _inputs(tmp_path)
    class Broken(JointProvider):
        async def complete_multimodal(self, images, prompt, **kwargs):
            await super().complete_multimodal(images, prompt, **kwargs)
            return raw
    provider = Broken()
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed", "failed", "failed"]
    assert all(row["prediction"] is None and row["error_code"] == "invalid_output_or_input" for row in result["records"][1:])
    assert len(provider.vision) == 1 and len(provider.joint) == 2 and not provider.text
    assert result["capabilities"]["joint_multimodal"] is False
    report = eval_compare.compare(samples, manifest, result)
    assert [row["coverage"] for row in report["methods"]] == [1, 0, 0]
    assert len(report["queue"]) == 3
    for row in result["records"]: _sealed(row)


def test_unsupported_provider_does_not_silently_fall_back_to_sequential_records(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    provider = SyntheticProvider()
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed", "failed", "failed"]
    assert all(row["error_code"] == "joint_images_unsupported" and not row["execution"]["calls"] for row in result["records"][1:])
    assert len(provider.vision) == 1 and not provider.text
    assert result["capabilities"]["joint_multimodal"] is False


def test_one_joint_failure_is_not_copied_and_later_joint_method_still_executes(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context):
        if context["method_id"] == "evidence_check": return "{truncated"
    provider = JointProvider(mutation=alter)
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed", "failed", "completed"]
    assert result["records"][1]["prediction"] is None
    assert result["records"][2]["prediction"]["personnel"] == "7人"
    assert len(provider.joint) == 2


def test_joint_input_private_bytes_survive_original_change_but_next_method_rejects_drift(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    def mutate(images, context):
        (tmp_path / paths["synthetic-image-1"]).write_bytes(_png((255, 0, 0)))
    provider = JointProvider(file_mutation=mutate)
    result = _run(tmp_path, samples, manifest, paths, provider)
    assert [row["status"] for row in result["records"]] == ["completed", "completed", "failed"]
    assert result["records"][2]["error_code"] == "image_content_changed"
    assert len(provider.joint) == 1
    assert provider.joint[0]["sha256_after_await"] == provider.joint[0]["sha256"]
    assert result["records"][2]["execution"]["calls"] == []


@pytest.mark.parametrize("mutation,error", [
    ("image-project", "scope_mismatch"), ("image-task", "scope_mismatch"),
    ("image-future", "image_time_out_of_scope"), ("image-day", "image_time_out_of_scope"),
    ("history-draft", "history_not_approved"), ("history-future", "source_time_out_of_scope"),
    ("history-label", "label_leakage"), ("p6-unmapped", "plan_mapping_missing"),
])
def test_invalid_joint_scope_cutoff_history_or_plan_fails_before_any_upload(tmp_path, mutation, error):
    samples, _, paths = _inputs(tmp_path)
    context = samples[0]["contexts"]["cross_record"]
    if mutation == "image-project": samples[0]["images"][1]["project_id"] = "other-project"
    elif mutation == "image-task": samples[0]["images"][1]["work_task_id"] = "other-task"
    elif mutation == "image-future": samples[0]["images"][1]["recorded_at"] = "2026-10-01T12:00:01Z"
    elif mutation == "image-day": samples[0]["images"][1]["capture_time"] = "2026-09-30T10:00:00Z"
    elif mutation == "history-draft":
        source = context["approved_history"][0]; source["data"]["status"] = "draft"
        source["content_sha256"] = canonical_sha256(source["data"])
    elif mutation == "history-future": context["approved_history"][0]["known_at"] = "2026-10-01T12:00:01Z"
    elif mutation == "history-label":
        source = context["approved_history"][0]; source["data"]["labels"] = {"personnel": "999人"}
        source["content_sha256"] = canonical_sha256(source["data"])
    elif mutation == "p6-unmapped": context["p6_reference"].pop(0)
    provider = JointProvider()
    result = _run(tmp_path, samples, freeze_formal(samples), paths, provider, methods=["cross_record"])
    assert result["records"][2]["error_code"] == error
    assert not provider.joint and not provider.vision and not provider.text


def test_dry_joint_request_records_not_run_without_image_or_provider_access(tmp_path):
    samples, manifest, _ = _inputs(tmp_path)
    def forbidden(): raise AssertionError("dry run must not construct a provider")
    result = asyncio.run(RecognitionMethodService.execute(samples, manifest, image_paths={}, image_root="missing",
        execute=False, provider_factory=forbidden))
    assert result["vision_mode"] == "joint_images"
    assert result["capabilities"]["joint_multimodal_requested"] is True
    assert result["capabilities"]["joint_multimodal"] is False
    assert all(row["status"] == "not_run" and row["execution"] is None and row["prediction"] is None for row in result["records"])


def test_unknown_vision_mode_is_rejected_before_model_calls(tmp_path):
    samples, manifest, paths = _inputs(tmp_path); provider = JointProvider()
    with pytest.raises(FormalProtocolError):
        _run(tmp_path, samples, manifest, paths, provider, vision_mode="silent-fallback")
    assert not provider.joint and not provider.vision


@pytest.mark.parametrize("mutation", ["missing-field", "numeric-field", "nan-field", "fabricated-version", "fabricated-hash", "suggestion", "foreign-finding"])
def test_joint_schema_and_findings_do_not_accept_missing_fields_or_model_supplied_authority(tmp_path, mutation):
    samples, manifest, paths = _inputs(tmp_path)
    def alter(response, context):
        if mutation == "missing-field": response["fields"].pop("issues")
        elif mutation == "numeric-field": response["fields"]["personnel"] = 4
        elif mutation == "nan-field":
            return json.dumps(response).replace('"personnel": "4\\u4eba"', '"personnel": NaN')
        elif mutation == "fabricated-version": response["field_sources"]["personnel"][0]["source_version"] = "trusted-approved"
        elif mutation == "fabricated-hash": response["field_sources"]["personnel"][0]["content_sha256"] = "a" * 64
        else:
            response["findings"] = [{"title": "Test", "detail": "Candidate only", "severity": "info", "citations": [
                {"source_kind": "image_observation", "source_id": "synthetic-image-0", "field_path": "fields.personnel"}]}]
            if mutation == "suggestion": response["findings"][0]["suggestion"] = {"quantity_done": 100}
            else: response["findings"][0]["citations"][0]["source_id"] = "other-project-image"
    result = _run(tmp_path, samples, manifest, paths, JointProvider(mutation=alter), methods=["evidence_check"])
    row = result["records"][1]
    assert row["status"] == "failed" and row["prediction"] is None
    assert row["error_code"] == ("citation_source_invalid" if mutation == "foreign-finding" else "invalid_output_or_input")
    _sealed(row)


def test_joint_current_typed_measurement_has_fixed_unit_and_unconfirmed_authority(tmp_path):
    samples, _, paths = _inputs(tmp_path)
    for method in ("evidence_check", "cross_record"):
        source = samples[0]["contexts"][method]["current_evidence"][0]
        source["data"]["personnel_count"] = 12
        source["source_version"] = "frozen-revision-2"
        source["content_sha256"] = canonical_sha256(source["data"])
    def alter(response, context):
        response["fields"]["personnel"] = "12人"
        response["field_sources"]["personnel"] = [{"source_kind": "daily_log", "source_id": "synthetic-log", "field_path": "personnel_count"}]
    result = _run(tmp_path, samples, freeze_formal(samples), paths, JointProvider(mutation=alter))
    assert all(row["status"] == "completed" for row in result["records"])
    for row in result["records"][1:]:
        assert row["prediction"]["personnel"] == "12人"
        ref = row["field_citations"]["personnel"][0]
        assert ref["source_version"] == "frozen-revision-2" and ref["value"] == 12
        assert row["execution"]["fact_authority"] == "unconfirmed_model_candidate"


def test_joint_provider_exception_preserves_failed_calls_and_hides_credentials(tmp_path):
    samples, manifest, paths = _inputs(tmp_path)
    class Failing(JointProvider):
        async def complete_multimodal(self, *args, **kwargs):
            raise RuntimeError("PRIVATE-TOKEN-path-and-source-content")
    result = _run(tmp_path, samples, manifest, paths, Failing())
    assert [row["status"] for row in result["records"]] == ["completed", "failed", "failed"]
    assert all(row["error_code"] == "provider_failed" and row["execution"]["calls"][0]["status"] == "failed" for row in result["records"][1:])
    assert "PRIVATE-TOKEN" not in json.dumps(result)
    for row in result["records"]: _sealed(row)


def test_cli_joint_mode_reports_actual_receipt_and_keeps_strict_comparison(tmp_path, capsys):
    samples, manifest, paths = _inputs(tmp_path)
    for name, value in (("set.json", samples), ("manifest.json", manifest), ("images.json", paths)):
        (tmp_path / name).write_text(json.dumps(value), encoding="utf-8")
    args = Namespace(set=str(tmp_path / "set.json"), manifest=str(tmp_path / "manifest.json"), image_map=str(tmp_path / "images.json"),
        image_root=str(tmp_path), execute=True, methods=None, out_dir=str(tmp_path / "joint-run"), vision_mode="joint_images")
    provider = JointProvider()
    assert asyncio.run(run_recognition_methods.main_async(args, provider_factory=lambda: provider)) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["joint_multimodal"] is True and output["vision_mode"] == "joint_images"
    result = json.loads((tmp_path / "joint-run" / "results.json").read_text(encoding="utf-8"))
    assert len(eval_compare.compare(samples, manifest, result)["queue"]) == 3
    assert len(provider.vision) == 1 and len(provider.joint) == 2


@pytest.mark.parametrize("option,mode", [(None, "joint_images"), ("joint_images", "joint_images"), ("per_image_records", "per_image_records")])
def test_cli_parser_defaults_joint_but_accepts_explicit_records(tmp_path, monkeypatch, option, mode):
    called = []
    async def capture(args): called.append(args); return 0
    monkeypatch.setattr(run_recognition_methods, "main_async", capture)
    argv = ["--strict", "--set", "unused.json", "--manifest", "unused.json", "--out-dir", "unused"]
    if option: argv += ["--vision-mode", option]
    assert run_recognition_methods.main(argv) == 0
    assert called[0].vision_mode == mode
