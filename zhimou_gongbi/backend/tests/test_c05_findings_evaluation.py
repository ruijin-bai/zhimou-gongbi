"""Synthetic JSON only: sealed findings, scoped independent labels and honest denominators."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools import eval_compare, eval_protocol


METHODS = eval_protocol.FORMAL_METHODS
sha = eval_protocol.canonical_sha256


def fixture_data(labels=True):
    source = {"source_kind": "daily_log", "source_id": "synthetic-log", "source_version": 1,
              "data": {"personnel_count": 3}, "project_id": "synthetic-project", "work_task_id": "synthetic-task",
              "event_date": "2026-10-01", "known_at": "2026-10-01T11:00:00Z", "authority": "saved_claim"}
    source["content_sha256"] = sha(source["data"])
    ref = {key: source[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")}
    ref.update(field_path="personnel_count", value=3)
    sample = {"sample_id": "synthetic-a", "split": "test", "images": [{"image_id": "synthetic-image", "sha256": "a" * 64,
              "project_id": "synthetic-project", "work_task_id": "synthetic-task",
              "capture_time": "2026-10-01T10:00:00Z", "recorded_at": "2026-10-01T11:00:00Z"}],
              "labels": {"personnel": "3人"}, "provenance": {"source_kind": "synthetic", "label_kind": "synthetic_counterexample"},
              "contexts": {method: {"image_ids": ["synthetic-image"], "project_id": "synthetic-project",
                  "work_task_id": "synthetic-task", "as_of": "2026-10-01", "fact_cutoff": "2026-10-01T12:00:00Z",
                  "current_evidence": [] if method == "single_image" else [source]}
                           for method in METHODS}}
    samples = [sample]
    initial = eval_protocol.freeze_formal(samples)
    if labels:
        sample["finding_labels"] = {"protocol": "finding_labels_v1", "label_kind": "independent_adjudicated",
            "labeler_id": "synthetic-labeler", "reviewer_id": "synthetic-reviewer", "evidence_ref": "synthetic://labels-v1",
            "methods": {method: {"input_context_sha256": initial["samples"][0]["context_sha256"][method],
                "findings": [] if method == "single_image" else [{"finding_code": "record_conflict", "citations": [ref]}]}
                for method in METHODS}}
    manifest = eval_protocol.freeze_formal(samples)
    return samples, manifest, ref


def record(manifest, method, findings, *, legacy=False, status="completed"):
    item = next(row for row in manifest["queue"] if row["method_id"] == method)
    row = {"method_id": method, "sample_id": "synthetic-a", "status": status,
           "prediction": {"personnel": "3人"} if status == "completed" else None,
           "field_citations": {}, "findings": copy.deepcopy(findings), "execution": None}
    if status == "not_run":
        return row
    output = {key: row[key] for key in ("prediction", "field_citations", "findings")}
    row["execution"] = {"execution_id": method + "-execution", "run_id": "synthetic-run", "adapter": "synthetic-json",
        "method_id": method, "input_context_sha256": item["input_context_sha256"], "started_at": "2026-10-02T00:00:00Z",
        "output_sha256": sha(row["prediction"] if legacy else output) if status == "completed" else None}
    if not legacy:
        row["execution"]["output_contract"] = "recognition_output_v2"
    if status == "failed":
        row["error_code"] = "synthetic-failure"
    return row


def compare(samples, manifest, rows):
    return eval_compare.compare(samples, manifest, {"protocol": "formal_v2", "manifest_sha256": manifest["manifest_sha256"], "records": rows})


def finding(ref, code="record_conflict"):
    return {"finding_code": code, "title": "Synthetic finding", "detail": "Synthetic only", "severity": "warning",
            "citations": [copy.deepcopy(ref)], "suggestion": None}


def test_new_full_output_is_accepted_and_exact_finding_evaluated():
    samples, manifest, ref = fixture_data()
    report = compare(samples, manifest, [record(manifest, "cross_record", [finding(ref)])])
    metrics = report["methods"][2]["findings"]
    assert (metrics["true_positive"], metrics["false_positive"], metrics["false_negative"]) == (1, 0, 0)
    assert metrics["precision"] == metrics["recall"] == 1
    assert report["can_claim_real_accuracy"] is False


def test_legacy_and_absent_labels_never_become_zero_or_perfect_findings():
    samples, manifest, ref = fixture_data()
    report = compare(samples, manifest, [record(manifest, "cross_record", [finding(ref)], legacy=True)])
    metrics = report["methods"][2]["findings"]
    assert metrics["evaluated"] == 0 and metrics["true_positive"] is None and metrics["recall"] is None
    assert report["cases"][2]["findings"]["reason"] == "legacy_reference"


@pytest.mark.parametrize("component", ["prediction", "field_citations", "findings"])
def test_every_output_component_is_sealed(component):
    samples, manifest, ref = fixture_data()
    row = record(manifest, "cross_record", [finding(ref)])
    if component == "prediction": row[component]["personnel"] = "30人"
    elif component == "field_citations": row[component]["personnel"] = [ref]
    else: row[component] = []
    with pytest.raises(ValueError):
        compare(samples, manifest, [row])


def test_duplicate_prediction_is_one_match_and_one_false_positive():
    samples, manifest, ref = fixture_data()
    metrics = compare(samples, manifest, [record(manifest, "cross_record", [finding(ref), finding(ref)])])["methods"][2]["findings"]
    assert (metrics["true_positive"], metrics["false_positive"], metrics["false_negative"]) == (1, 1, 0)
    assert metrics["precision"] == 0.5


@pytest.mark.parametrize("field,value", [("source_kind", "p6_task"), ("source_id", "foreign"), ("source_version", "1"),
    ("content_sha256", "f" * 64), ("field_path", "machinery_count"), ("value", 30)])
def test_wrong_citation_is_false_positive_and_does_not_hide_missed_expected_finding(field, value):
    samples, manifest, ref = fixture_data()
    bad = finding(ref); bad["citations"][0][field] = value
    metrics = compare(samples, manifest, [record(manifest, "cross_record", [bad])])["methods"][2]["findings"]
    assert (metrics["true_positive"], metrics["false_positive"], metrics["false_negative"]) == (0, 1, 1)
    assert metrics["invalid_citations"] == 1


@pytest.mark.parametrize("mutation", ["out_of_scope", "stale_context", "same_reviewer", "duplicate_label", "unknown_code"])
def test_label_extension_must_be_independent_scoped_and_unambiguous(mutation):
    samples, _, ref = fixture_data()
    labels = samples[0]["finding_labels"]
    if mutation == "out_of_scope": labels["methods"]["single_image"]["findings"] = [{"finding_code": "record_conflict", "citations": [ref]}]
    elif mutation == "stale_context": labels["methods"]["cross_record"]["input_context_sha256"] = "f" * 64
    elif mutation == "same_reviewer": labels["reviewer_id"] = labels["labeler_id"]
    elif mutation == "duplicate_label": labels["methods"]["cross_record"]["findings"] *= 2
    else: labels["methods"]["cross_record"]["findings"][0]["finding_code"] = "invented"
    with pytest.raises(ValueError):
        eval_protocol.freeze_formal(samples)


def test_explicit_empty_label_is_negative_but_missing_method_is_unknown():
    samples, _, _ = fixture_data()
    del samples[0]["finding_labels"]["methods"]["evidence_check"]
    manifest = eval_protocol.freeze_formal(samples)
    report = compare(samples, manifest, [record(manifest, method, []) for method in METHODS])
    assert report["methods"][0]["findings"]["true_negative_samples"] == 1
    assert report["methods"][1]["findings"]["true_positive"] is None
    assert report["methods"][2]["findings"]["false_negative"] == 1


def test_failed_and_not_run_preserve_labelled_denominator_without_fake_misses():
    samples, manifest, _ = fixture_data()
    report = compare(samples, manifest, [record(manifest, "cross_record", [], status="failed")])
    assert [m["queue_total"] for m in report["methods"]] == [1, 1, 1]
    metrics = report["methods"][2]["findings"]
    assert metrics["labelled"] == 1 and metrics["evaluated"] == 0 and metrics["coverage"] == 0
    assert metrics["false_negative"] is None


def test_unknown_title_never_matches_and_unlabelled_stays_unknown():
    samples, manifest, ref = fixture_data()
    bad = finding(ref, "evidence_missing")
    metrics = compare(samples, manifest, [record(manifest, "cross_record", [bad])])["methods"][2]["findings"]
    assert (metrics["true_positive"], metrics["false_positive"], metrics["false_negative"]) == (0, 1, 1)
    samples, manifest, ref = fixture_data(labels=False)
    metrics = compare(samples, manifest, [record(manifest, "cross_record", [finding(ref)])])["methods"][2]["findings"]
    assert metrics["true_positive"] is None and metrics["labelled"] == 0


@pytest.mark.parametrize("component", ["prediction", "field_citations", "findings"])
def test_declared_complete_output_cannot_drop_any_component(component):
    samples, manifest, ref = fixture_data()
    row = record(manifest, "cross_record", [finding(ref)])
    del row[component]
    with pytest.raises(ValueError):
        compare(samples, manifest, [row])


def test_legacy_findings_without_code_are_unknown_and_not_inferred_from_title():
    samples, manifest, ref = fixture_data()
    old = finding(ref)
    del old["finding_code"]
    report = compare(samples, manifest, [record(manifest, "cross_record", [old])])
    assert report["cases"][2]["findings"]["reason"] == "legacy_findings_without_code"
    assert report["methods"][2]["findings"]["true_positive"] is None


def test_image_labels_anchor_bytes_and_cannot_invent_visible_image_facts():
    from tools.eval_findings import image_sources
    samples, _, _ = fixture_data()
    source = image_sources(samples[0]["images"])[0]
    ref = {key: source[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")}
    ref.update(field_path="byte_sha256", value="a" * 64)
    labels = samples[0]["finding_labels"]["methods"]["single_image"]["findings"]
    labels.append({"finding_code": "evidence_missing", "citations": [ref]})
    manifest = eval_protocol.freeze_formal(samples)
    result = compare(samples, manifest, [record(manifest, "single_image", [finding(ref, "evidence_missing")])])
    assert result["methods"][0]["findings"]["true_positive"] == 1
    ref.update(field_path="personnel_count", value=3)
    with pytest.raises(ValueError):
        eval_protocol.freeze_formal(samples)


def test_labels_are_frozen_and_missing_version_is_not_silently_accepted():
    samples, manifest, _ = fixture_data()
    changed = copy.deepcopy(samples)
    changed[0]["finding_labels"]["methods"]["cross_record"]["findings"] = []
    with pytest.raises(ValueError):
        compare(changed, manifest, [])
    del samples[0]["finding_labels"]["protocol"]
    with pytest.raises(ValueError):
        eval_protocol.freeze_formal(samples)


def test_report_writes_finding_scope_and_unknowns_without_rewriting_legacy_manifest(tmp_path):
    samples, manifest, ref = fixture_data(labels=False)
    frozen_before = json.dumps(manifest, ensure_ascii=False, sort_keys=True)
    report = compare(samples, manifest, [record(manifest, "cross_record", [finding(ref)], legacy=True)])
    target = tmp_path / "synthetic-report"
    eval_compare.write_report(target, report)
    written = json.loads((target / "comparison.json").read_text(encoding="utf-8"))
    assert written["methods"][2]["findings"]["true_positive"] is None
    text = (target / "comparison.md").read_text(encoding="utf-8")
    assert "finding_labels_v1" in text and "legacy_reference" in text
    assert json.dumps(manifest, ensure_ascii=False, sort_keys=True) == frozen_before


def test_actual_joint_executor_to_finding_comparison_keeps_labels_out_of_model(tmp_path):
    import asyncio
    from app.services.recognition_method_service import RecognitionMethodService
    from tests.test_recognition_methods import _inputs
    from tests.test_recognition_joint_methods import JointProvider
    from tools.eval_findings import image_sources
    samples, original, paths = _inputs(tmp_path)
    image = image_sources(samples[0]["images"])[0]
    ref = {key: image[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")}
    ref.update(field_path="byte_sha256", value=image["data"]["byte_sha256"])
    samples[0]["finding_labels"] = {"protocol": "finding_labels_v1", "label_kind": "independent_adjudicated",
        "labeler_id": "LABEL-ONLY-SENTINEL", "reviewer_id": "SYNTHETIC-INDEPENDENT-REVIEWER",
        "evidence_ref": "synthetic://independent-labels", "methods": {method: {
            "input_context_sha256": original["samples"][0]["context_sha256"][method],
            "findings": [] if method == "single_image" else [{"finding_code": "image_conflict", "citations": [ref]}]}
            for method in METHODS}}
    manifest = eval_protocol.freeze_formal(samples)

    def model_output(response, context):
        response["findings"] = [{"finding_code": "image_conflict", "title": "Synthetic visual concern",
            "detail": "Synthetic test, not a real image claim", "severity": "info", "citations": [
                {"source_kind": "image_input", "source_id": image["source_id"], "field_path": "byte_sha256"}]}]

    provider = JointProvider(mutation=model_output)
    output = asyncio.run(RecognitionMethodService.execute(samples, manifest, image_paths=paths,
        image_root=tmp_path, provider_factory=lambda: provider))
    assert all(row["status"] == "completed" for row in output["records"])
    assert all("finding_labels" not in json.dumps(call["context"]) and "LABEL-ONLY-SENTINEL" not in json.dumps(call)
               for call in provider.joint)
    report = eval_compare.compare(samples, manifest, output)
    assert report["methods"][0]["findings"]["true_negative_samples"] == 1
    assert [m["findings"]["true_positive"] for m in report["methods"][1:]] == [1, 1]
    tampered = copy.deepcopy(output)
    tampered["records"][1]["findings"][0]["detail"] = "Altered without sealing"
    with pytest.raises(ValueError):
        eval_compare.compare(samples, manifest, tampered)


def test_real_cli_runs_from_unrelated_working_directory_with_only_owned_json(tmp_path):
    samples, manifest, ref = fixture_data()
    paths = {name: tmp_path / (name + ".json") for name in ("samples", "manifest", "runs")}
    paths["samples"].write_text(json.dumps(samples), encoding="utf-8")
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    paths["runs"].write_text(json.dumps({"protocol": "formal_v2", "manifest_sha256": manifest["manifest_sha256"],
        "records": [record(manifest, "cross_record", [finding(ref)])]}), encoding="utf-8")
    script = Path(eval_compare.__file__).resolve()
    result = subprocess.run([sys.executable, "-X", "utf8", str(script), "compare", "--strict",
        "--set", str(paths["samples"]), "--manifest", str(paths["manifest"]), "--results", str(paths["runs"]),
        "--out-dir", str(tmp_path / "cli-report")], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / "cli-report" / "comparison.json").read_text(encoding="utf-8"))
    assert report["methods"][2]["findings"]["true_positive"] == 1


def test_legacy_formal_manifest_is_byte_equivalent_to_fixed_predecessor():
    # Read only the tracked predecessor of this exact file; run pure JSON code,
    # not an app import or historical configuration. This guards the promised
    # absence of new fields/hashes in manifests without the opt-in extension.
    backend = Path(__file__).resolve().parents[1]
    # The clean collaboration repository intentionally has no old Git history.
    # Preserve exactly the same predecessor as a checksum-locked pure-code fixture.
    import hashlib
    old_bytes = (backend / "tests" / "fixtures" / "eval_protocol_34a191d.py").read_bytes()
    assert hashlib.sha256(old_bytes).hexdigest() == "c976f89a910f6510937e8be7985f9fdc190b67be2e3759ec5a34feda1f4566ba"
    old_source = old_bytes.decode("utf-8")
    import types
    module = types.ModuleType("synthetic_previous_eval_protocol")
    sys.modules[module.__name__] = module
    try:
        exec(compile(old_source, "<tracked-pure-json-protocol>", "exec"), module.__dict__)
        samples, manifest, _ = fixture_data(labels=False)
        assert json.dumps(module.freeze_formal(samples), ensure_ascii=False, indent=2) == json.dumps(manifest, ensure_ascii=False, indent=2)
    finally:
        sys.modules.pop(module.__name__, None)


def _refresh_label_contexts(samples):
    extension = samples[0].pop("finding_labels")
    bare = eval_protocol.freeze_formal(samples)
    samples[0]["finding_labels"] = extension
    for method, spec in extension["methods"].items():
        spec["input_context_sha256"] = bare["samples"][0]["context_sha256"][method]


@pytest.mark.parametrize("target,field,value", [
    ("context", "project_id", None), ("context", "work_task_id", None), ("context", "as_of", None),
    ("context", "fact_cutoff", "2026-10-01T12:00:00"),
    ("image", "project_id", "other"), ("image", "work_task_id", None),
    ("image", "capture_time", "2026-09-30T10:00:00Z"), ("image", "recorded_at", "2026-10-01T13:00:00Z"),
    ("image", "capture_time", "2026-10-01T10:00:00"),
    ("source", "project_id", None), ("source", "work_task_id", "other"),
    ("source", "event_date", "2026-09-30"), ("source", "event_date", "2026-10-02"),
    ("source", "known_at", "2026-10-01T13:00:00Z"), ("source", "known_at", "2026-10-01T11:00:00"),
    ("source", "authority", "approved_actual"),
])
def test_extension_rejects_scope_time_or_authority_even_when_context_hash_is_resealed(target, field, value):
    samples, _, _ = fixture_data()
    obj = (samples[0]["contexts"]["cross_record"] if target == "context" else samples[0]["images"][0]
           if target == "image" else samples[0]["contexts"]["cross_record"]["current_evidence"][0])
    if value is None:
        del obj[field]
    else:
        obj[field] = value
    _refresh_label_contexts(samples)
    with pytest.raises(ValueError):
        eval_protocol.freeze_formal(samples)


@pytest.mark.parametrize("execution", [[1], "not-a-receipt", 1])
def test_malformed_execution_is_protocol_error_not_attribute_error(execution):
    samples, manifest, ref = fixture_data()
    row = record(manifest, "cross_record", [finding(ref)])
    row["execution"] = execution
    with pytest.raises(ValueError):
        compare(samples, manifest, [row])


def test_sparse_labelling_keeps_all_three_coverage_denominators_visible(tmp_path):
    from tools.eval_findings import summarize
    judged = {"status": "evaluated", "labelled": True, "true_positive": 1, "false_positive": 0,
        "false_negative": 0, "true_negative_samples": 0, "invalid_citations": 0, "matched_citations": 1,
        "predicted_citations": 1, "expected": 1, "predicted": 1}
    metrics = summarize([judged] + [{"status": "unknown", "labelled": False, "reason": "labels_missing"}] * 99)
    assert metrics["coverage"] == 1
    assert metrics["coverage_denominator"] == "labelled"
    assert metrics["label_coverage"] == metrics["queue_evaluation_coverage"] == 0.01
    samples, manifest, ref = fixture_data()
    report = compare(samples, manifest, [record(manifest, "cross_record", [finding(ref)])])
    eval_compare.write_report(tmp_path / "denominators", report)
    markdown = (tmp_path / "denominators" / "comparison.md").read_text(encoding="utf-8")
    assert "labelled / queue_total" in markdown
    assert "evaluated / labelled" in markdown
    assert "evaluated / queue_total" in markdown
