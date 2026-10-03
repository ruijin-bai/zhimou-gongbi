"""C05 formal_v2：只在临时目录消费合成JSON，不加载业务库/原图/配置。"""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import eval_compare
import eval_protocol
import eval_recognition
import eval_scoring


def samples():
    return [{"sample_id": "syn-a", "split": "test", "images": [{"image_id": "syn-image-a", "sha256": "a" * 64}],
        "labels": {"machinery": "3台", "personnel": "12人", "issues": "无法判断", "completion_status": "机械3台，人员12人"},
        "contexts": {"single_image": {"image_ids": ["syn-image-a"]}, "evidence_check": {"task": "syn-task", "date": "2026-10-01", "image_ids": ["syn-image-a"]},
            "cross_record": {"task": "syn-task", "approved_history": [], "p6": None, "image_ids": ["syn-image-a"]}},
        "provenance": {"source_kind": "synthetic_test", "label_kind": "synthetic_counterexample"}}]


def execution(manifest, method, sample_id="syn-a", prediction=None, status="completed", **metrics):
    item = next(row for row in manifest["queue"] if row["method_id"] == method and row["sample_id"] == sample_id)
    if status == "not_run":
        return {"method_id": method, "sample_id": sample_id, "status": status, "prediction": None, "execution": None}
    record = {"method_id": method, "sample_id": sample_id, "status": status, "prediction": copy.deepcopy(prediction),
        "execution": {"execution_id": method + ":" + sample_id, "run_id": "synthetic-run", "adapter": "synthetic-offline-fixture",
            "method_id": method, "input_context_sha256": item["input_context_sha256"], "output_sha256": eval_protocol.canonical_sha256(prediction) if status == "completed" else None,
            "started_at": "2026-10-01T12:00:00Z", "elapsed_ms": None, "cost_amount": None, "currency": None, **metrics}}
    if status == "failed":
        record["error_code"] = "synthetic_provider_unavailable"
    return record


def payload(manifest, records):
    return {"protocol": "formal_v2", "manifest_sha256": manifest["manifest_sha256"], "records": records}


@pytest.mark.parametrize("field,expected,actual,status", [
    ("machinery", "3台", "30台", "value_mismatch"),
    ("machinery", "3台", "3台班", "unit_mismatch"),
    ("personnel", "12人", "12人次", "unit_mismatch"),
    ("completion_status", "机械3台，人员12人", "机械3台，人员120人", "value_mismatch"),
    ("completion_status", "完成3/30", "完成3", "value_mismatch"),
    ("completion_status", "机械3台，人员12人", "机械3台", "value_mismatch"),
    ("completion_status", "3台12人", "3台120人", "value_mismatch"),
    ("completion_status", "3台12人", "3台", "value_mismatch"),
    ("quantity_done", "1570m²", "1570m³", "unit_mismatch"),
    ("quantity_done", "3立方米", "3m³", "exact"),
    ("quantity_done", {"value": 3, "unit": "台"}, {"value": 3, "unit": "台班"}, "unit_mismatch"),
    ("issues", "无法判断", "无问题", "refusal_wrong"),
    ("issues", "无问题", "无法判断", "refusal_false"),
    ("issues", "无法判断", None, "miss"),
])
def test_formal_values_units_full_numeric_sequence_and_refusal(field, expected, actual, status):
    assert eval_scoring.compare_field_formal_v2(field, expected, actual).status == status


@pytest.mark.parametrize("field,actual", [
    ("quantity_done", "无法判断，但估计完成30m³"),
    ("quantity_done", "无法判断，暂记0m³"),
    ("quantity_done", "无法判断，暂记零m³"),
    ("issues", "无法判断，现场3台挖机"),
    ("personnel", "看不清，估计12人"),
    ("completion_status", "未知，估计完成20%"),
])
def test_mixed_refusal_with_unfounded_numbers_is_not_correct(field, actual):
    outcome = eval_scoring.compare_field_formal_v2(field, "无法判断", actual)
    assert outcome.status == "refusal_wrong" and not outcome.is_correct


@pytest.mark.parametrize("blank", ["   ", "\t\r\n", "\u3000"])
def test_formal_blank_labels_are_rejected_before_entering_denominators(blank):
    data = samples(); data[0]["labels"]["completion_status"] = blank
    with pytest.raises(eval_protocol.FormalProtocolError, match="明确标签"):
        eval_protocol.freeze_formal(data)


def test_explicit_zero_label_is_kept_and_pure_refusal_explanation_still_matches():
    data = samples(); data[0]["labels"]["quantity_done"] = 0
    manifest = eval_protocol.freeze_formal(data)
    report = eval_compare.compare(data, manifest, payload(manifest, [execution(manifest, "single_image", prediction=data[0]["labels"])]))
    assert report["methods"][0]["fields"]["quantity_done"]["exact"] == 1
    assert eval_scoring.compare_field_formal_v2("quantity_done", "无法判断", "无法判断：影像不清晰").status == "refusal_match"
    assert eval_scoring.compare_field_formal_v2("quantity_done", "0m³", "零m³").status == "exact"


def test_old_loose_default_remains_compatible_and_cli_strict_is_wired(monkeypatch):
    assert eval_recognition.score_field("3", "30") == "contain"
    assert eval_scoring.canonical_unit("台") == eval_scoring.canonical_unit("台班")  # 历史口径明确保留
    captured = {}
    async def fake_main(args):
        captured.update(vars(args)); return 0
    monkeypatch.setattr(eval_recognition, "main_async", fake_main)
    monkeypatch.setattr(sys, "argv", ["eval_recognition.py", "--run", "--strict", "--set", "synthetic.jsonl"])
    assert eval_recognition.main() == 0 and captured["strict"] is True
    report = eval_recognition.score([{"labels": {"machinery": "3台"}, "predicted": {"machinery": "3台班"}, "provenance": {"recognition_source": "ai"}}],
        "offline", Path("not-read.json"), "synthetic", "synthetic", strict=True, formal_v2=True)
    assert report.fields["machinery"].miss == 1 and report.strict_issues[0]["status"] == "unit_mismatch"


@pytest.mark.parametrize("mutation", ["duplicate-id", "missing-split", "cross-split-copy", "identity-content-change", "missing-context", "missing-source", "empty-label", "undeclared-context-image", "multi-image-baseline"])
def test_formal_freeze_rejects_unsealed_or_leaking_samples(mutation):
    data = samples()
    if mutation == "duplicate-id": data.append(copy.deepcopy(data[0]))
    elif mutation == "missing-split": data[0].pop("split")
    elif mutation in ("cross-split-copy", "identity-content-change"):
        second = copy.deepcopy(data[0]); second["sample_id"] = "syn-b"; second["split"] = "train"
        if mutation == "cross-split-copy": second["images"][0]["image_id"] = "same-content-new-id"
        else: second["images"][0]["sha256"] = "b" * 64
        data.append(second)
    elif mutation == "missing-context": data[0]["contexts"].pop("cross_record")
    elif mutation == "missing-source": data[0]["provenance"].pop("source_kind")
    elif mutation == "undeclared-context-image": data[0]["contexts"]["cross_record"]["image_ids"].append("unknown-image")
    elif mutation == "multi-image-baseline":
        data[0]["images"].append({"image_id": "syn-image-b", "sha256": "b" * 64})
        data[0]["contexts"]["single_image"]["image_ids"].append("syn-image-b")
    else: data[0]["labels"]["issues"] = None
    with pytest.raises(eval_protocol.FormalProtocolError):
        eval_protocol.freeze_formal(data)


@pytest.mark.parametrize("mutation", ["labels", "context", "image", "manifest"])
def test_frozen_labels_context_content_and_manifest_changes_block_comparison(mutation):
    data = samples(); manifest = eval_protocol.freeze_formal(data)
    if mutation == "labels": data[0]["labels"]["machinery"] = "30台"
    elif mutation == "context": data[0]["contexts"]["evidence_check"]["task"] = "another-task"
    elif mutation == "image": data[0]["images"][0]["sha256"] = "b" * 64
    else: manifest["queue"][0]["sample_id"] = "tampered"
    with pytest.raises(eval_protocol.FormalProtocolError):
        eval_compare.compare(data, manifest, payload(manifest, []))


def test_fixed_three_method_queue_keeps_failed_and_not_run_without_copying_predictions():
    data = samples(); manifest = eval_protocol.freeze_formal(data)
    report = eval_compare.compare(data, manifest, payload(manifest, [execution(manifest, "single_image", prediction=data[0]["labels"]), execution(manifest, "evidence_check", status="failed")]))
    rows = {row["method_id"]: row for row in report["methods"]}
    assert [row["method_id"] for row in report["methods"]] == ["single_image", "evidence_check", "cross_record"]
    assert rows["single_image"]["completed"] == 1 and rows["evidence_check"]["failed"] == 1 and rows["cross_record"]["not_run"] == 1
    assert rows["cross_record"]["fields"] == {} and rows["cross_record"]["elapsed_ms"] is None and rows["cross_record"]["costs"] is None
    assert len(report["queue"]) == 3 and report["queue"][2]["prediction"] is None
    assert report["can_claim_real_accuracy"] is False and report["real_accuracy_eligibility"]["declared_real_business_sources"] is False


@pytest.mark.parametrize("mutation", ["duplicate-execution", "wrong-context", "wrong-output", "missing-adapter", "wrong-manifest", "not-run-prediction", "failed-prediction", "missing-currency"])
def test_external_execution_identity_context_prediction_and_status_are_checked(mutation):
    data = samples(); manifest = eval_protocol.freeze_formal(data)
    records = [execution(manifest, "single_image", prediction=data[0]["labels"]), execution(manifest, "evidence_check", prediction=data[0]["labels"])]
    if mutation == "duplicate-execution": records[1]["execution"]["execution_id"] = records[0]["execution"]["execution_id"]
    elif mutation == "wrong-context": records[0]["execution"]["input_context_sha256"] = "0" * 64
    elif mutation == "wrong-output": records[0]["prediction"]["machinery"] = "30台"
    elif mutation == "missing-adapter": records[0]["execution"].pop("adapter")
    elif mutation == "not-run-prediction": records[0]["status"] = "not_run"
    elif mutation == "failed-prediction": records[0]["status"] = "failed"; records[0]["error_code"] = "synthetic"
    elif mutation == "missing-currency": records[0]["execution"]["cost_amount"] = "0.01"
    run_payload = payload(manifest, records)
    if mutation == "wrong-manifest": run_payload["manifest_sha256"] = "0" * 64
    with pytest.raises(eval_protocol.FormalProtocolError):
        eval_compare.compare(data, manifest, run_payload)


def test_known_costs_are_separate_per_currency_and_unknown_metrics_stay_null():
    data = samples(); second = copy.deepcopy(data[0]); second["sample_id"] = "syn-b"; data.append(second)
    manifest = eval_protocol.freeze_formal(data)
    records = [execution(manifest, "single_image", prediction=data[0]["labels"], elapsed_ms=10, cost_amount="0.01", currency="USD"),
        execution(manifest, "single_image", "syn-b", data[0]["labels"], elapsed_ms=None, cost_amount="0.02", currency="CNY")]
    report = eval_compare.compare(data, manifest, payload(manifest, records))
    row = report["methods"][0]
    assert row["elapsed_ms"] is None and row["known_elapsed_ms"] == 10 and row["timed_items"] == 1 and row["costed_items"] == 2
    assert row["costs"] == [{"currency": "CNY", "amount": "0.02"}, {"currency": "USD", "amount": "0.01"}]
    assert report["methods"][1]["elapsed_ms"] is None and report["methods"][1]["costs"] is None


def test_actual_cli_freezes_compares_and_refuses_to_overwrite_existing_assets(tmp_path):
    dataset, manifest, runs, out = [tmp_path / name for name in ("samples.json", "manifest.json", "runs.json", "report")]
    dataset.write_text(json.dumps(samples(), ensure_ascii=False), encoding="utf-8")
    assert eval_compare.main(["freeze", "--strict", "--set", str(dataset), "--manifest", str(manifest)]) == 0
    initial = manifest.read_bytes()
    assert eval_compare.main(["freeze", "--strict", "--set", str(dataset), "--manifest", str(manifest)]) == 2
    assert manifest.read_bytes() == initial
    frozen = json.loads(initial); runs.write_text(json.dumps(payload(frozen, [])), encoding="utf-8")
    argv = ["compare", "--strict", "--set", str(dataset), "--manifest", str(manifest), "--results", str(runs), "--out-dir", str(out)]
    assert eval_compare.main(argv) == 0
    report = json.loads((out / "comparison.json").read_text(encoding="utf-8"))
    assert [row["not_run"] for row in report["methods"]] == [1, 1, 1]
    assert "不构成真实" in (out / "comparison.md").read_text(encoding="utf-8")
    existing = (out / "comparison.json").read_bytes()
    assert eval_compare.main(argv) == 2 and (out / "comparison.json").read_bytes() == existing
