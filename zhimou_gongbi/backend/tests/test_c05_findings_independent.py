"""Independent adverse JSON cases; no files, images, provider or business DB."""
import copy

import pytest

from tools import eval_compare, eval_protocol


sha = eval_protocol.canonical_sha256
METHODS = eval_protocol.FORMAL_METHODS


def context_digest(sample, method):
    context = sample["contexts"][method]
    return sha({"context": context, "images": sorted(
        [image for image in sample["images"] if image["image_id"] in context["image_ids"]],
        key=lambda image: image["image_id"])})


def sample_fixture(identity="independent-a", labelled=True):
    def source(kind, identity, authority, data, day="2026-10-01"):
        return {"source_kind": kind, "source_id": identity, "source_version": 1,
                "project_id": "own-project", "work_task_id": "own-task", "event_date": day,
                "known_at": "2026-10-01T11:00:00Z", "authority": authority,
                "data": data, "content_sha256": sha(data)}
    current = source("daily_log", "own-log", "saved_claim", {"personnel_count": 0, "status": "draft"})
    history = source("daily_log", "own-history", "approved_actual", {"status": "submitted"}, "2026-09-30")
    mapping = source("task_plan_mapping", "own-mapping", "confirmed_mapping", {"p6_task_id": "own-p6", "import_id": "own-import"})
    plan = source("p6_task", "own-p6", "plan_reference", {"import_id": "own-import"})
    image = {"image_id": "own-image", "sha256": "b" * 64, "project_id": "own-project",
             "work_task_id": "own-task", "capture_time": "2026-10-01T10:00:00Z", "recorded_at": "2026-10-01T11:00:00Z"}
    contexts = {method: {"image_ids": [image["image_id"]], "project_id": "own-project", "work_task_id": "own-task",
        "as_of": "2026-10-01", "fact_cutoff": "2026-10-01T12:00:00Z",
        "current_evidence": [] if method == "single_image" else [copy.deepcopy(current)],
        "approved_history": [copy.deepcopy(history)] if method == "cross_record" else [],
        "p6_reference": [copy.deepcopy(mapping), copy.deepcopy(plan)] if method == "cross_record" else []}
        for method in METHODS}
    sample = {"sample_id": identity, "split": "test", "images": [image], "contexts": contexts,
              "labels": {"personnel": "0人"}, "provenance": {"source_kind": "synthetic", "label_kind": "synthetic_counterexample"}}
    ref = {key: current[key] for key in ("source_kind", "source_id", "source_version", "content_sha256")}
    ref.update(field_path="personnel_count", value=0)
    if labelled:
        sample["finding_labels"] = {"protocol": "finding_labels_v1", "label_kind": "independent_adjudicated",
            "labeler_id": "synthetic-independent-labeler", "reviewer_id": "synthetic-independent-reviewer",
            "evidence_ref": "synthetic://independent-evidence", "methods": {"cross_record": {
                "input_context_sha256": context_digest(sample, "cross_record"),
                "findings": [{"finding_code": "record_conflict", "citations": [ref]}]}}}
    return sample, ref


def seal_labels(sample):
    for method, specification in sample.get("finding_labels", {}).get("methods", {}).items():
        specification["input_context_sha256"] = context_digest(sample, method)


def result_record(manifest, sample, refs):
    item = next(row for row in manifest["queue"] if row["sample_id"] == sample["sample_id"] and row["method_id"] == "cross_record")
    row = {"sample_id": sample["sample_id"], "method_id": "cross_record", "status": "completed",
           "prediction": {"personnel": "0人"}, "field_citations": {},
           "findings": [{"finding_code": "record_conflict", "citations": refs}]}
    row["execution"] = {"execution_id": "own-execution", "run_id": "own-run", "adapter": "synthetic-json",
        "method_id": "cross_record", "started_at": "2026-10-02T00:00:00Z", "output_contract": "recognition_output_v2",
        "input_context_sha256": item["input_context_sha256"],
        "output_sha256": sha({key: row[key] for key in ("prediction", "field_citations", "findings")})}
    return row


def compare(samples, manifest, records):
    return eval_compare.compare(samples, manifest, {"protocol": "formal_v2", "manifest_sha256": manifest["manifest_sha256"], "records": records})


@pytest.mark.parametrize("mutation", ["image_project", "image_task", "image_future_capture", "image_future_known",
    "image_missing_timezone", "source_future_known", "source_future_event", "source_wrong_project", "source_nested_task",
    "history_draft", "history_wrong_authority", "p6_wrong_import", "p6_wrong_authority", "context_missing_scope", "context_missing_timezone"])
def test_labels_cannot_legitimise_out_of_scope_or_unapproved_inputs(mutation):
    sample, _ = sample_fixture()
    context = sample["contexts"]["cross_record"]
    image, current = sample["images"][0], context["current_evidence"][0]
    history, plans = context["approved_history"][0], context["p6_reference"]
    if mutation == "image_project": image["project_id"] = "other-project"
    elif mutation == "image_task": image["work_task_id"] = "other-task"
    elif mutation == "image_future_capture": image["capture_time"] = "2026-10-02T10:00:00Z"
    elif mutation == "image_future_known": image["recorded_at"] = "2026-10-01T12:00:01Z"
    elif mutation == "image_missing_timezone": image["capture_time"] = "2026-10-01T10:00:00"
    elif mutation == "source_future_known": current["known_at"] = "2026-10-01T12:00:01Z"
    elif mutation == "source_future_event": current["event_date"] = "2026-10-02"
    elif mutation == "source_wrong_project": current["project_id"] = "other-project"
    elif mutation == "source_nested_task": current["data"]["work_task_id"] = "other-task"; current["content_sha256"] = sha(current["data"])
    elif mutation == "history_draft": history["data"]["status"] = "draft"; history["content_sha256"] = sha(history["data"])
    elif mutation == "history_wrong_authority": history["authority"] = "saved_claim"
    elif mutation == "p6_wrong_import": plans[1]["data"]["import_id"] = "other-import"; plans[1]["content_sha256"] = sha(plans[1]["data"])
    elif mutation == "p6_wrong_authority": plans[1]["authority"] = "approved_actual"
    elif mutation == "context_missing_scope": del context["work_task_id"]
    else: context["fact_cutoff"] = "2026-10-01T12:00:00"
    # Keep the gold citation current so a nested-task violation is rejected by
    # scope rules, rather than accidentally by an obsolete content hash.
    sample["finding_labels"]["methods"]["cross_record"]["findings"][0]["citations"][0]["content_sha256"] = current["content_sha256"]
    seal_labels(sample)
    with pytest.raises(eval_protocol.FormalProtocolError):
        eval_protocol.freeze_formal([sample])


def test_equivalent_aware_timestamps_and_exact_cutoff_remain_valid():
    sample, ref = sample_fixture()
    context = sample["contexts"]["cross_record"]
    context["fact_cutoff"] = "2026-10-01T13:00:00+01:00"
    sample["images"][0]["capture_time"] = "2026-10-01T11:00:00+01:00"
    context["current_evidence"][0]["known_at"] = "2026-10-01T12:00:00Z"
    seal_labels(sample)
    manifest = eval_protocol.freeze_formal([sample])
    report = compare([sample], manifest, [result_record(manifest, sample, [ref])])
    assert report["methods"][2]["findings"]["true_positive"] == 1


@pytest.mark.parametrize("execution", [[1], "invalid", True, 1])
def test_malformed_execution_is_a_protocol_error_not_an_attribute_crash(execution):
    sample, ref = sample_fixture()
    manifest = eval_protocol.freeze_formal([sample])
    row = result_record(manifest, sample, [ref]); row["execution"] = execution
    # Direct CLI imports use the module's own error class identity.
    with pytest.raises(eval_compare.FormalProtocolError):
        compare([sample], manifest, [row])


def test_boolean_zero_citation_is_not_an_exact_json_fact():
    sample, ref = sample_fixture(); manifest = eval_protocol.freeze_formal([sample])
    wrong = copy.deepcopy(ref); wrong["value"] = False
    report = compare([sample], manifest, [result_record(manifest, sample, [wrong])])
    metrics = report["methods"][2]["findings"]
    assert (metrics["true_positive"], metrics["false_positive"], metrics["false_negative"]) == (0, 1, 1)


def test_one_labelled_case_in_hundred_never_becomes_full_queue_coverage(tmp_path):
    samples = [sample_fixture("independent-" + str(index), labelled=index == 0)[0] for index in range(100)]
    manifest = eval_protocol.freeze_formal(samples)
    _, ref = sample_fixture()
    report = compare(samples, manifest, [result_record(manifest, samples[0], [ref])])
    metrics = report["methods"][2]["findings"]
    assert metrics["queue_total"] == 100 and metrics["labelled"] == metrics["evaluated"] == 1
    assert metrics["unknown"] == 99 and metrics["coverage"] == 1
    assert metrics["label_coverage"] == metrics["queue_evaluation_coverage"] == .01
    eval_compare.write_report(tmp_path / "owned-json-only", report)
    text = (tmp_path / "owned-json-only/comparison.md").read_text(encoding="utf-8")
    assert "100" in text and "99" in text and "0.01" in text
    assert report["can_claim_real_accuracy"] is False
