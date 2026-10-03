"""根独立选择的反例：实际日报completion字段及历史与当日的权威边界。"""
import pytest

from tests.test_recognition_joint_methods import JointProvider, _inputs, _run
from tools.eval_protocol import canonical_sha256, freeze_formal


@pytest.mark.parametrize("use_history", [False, True])
def test_actual_daily_log_completion_field_can_be_cited_only_from_current_claim(tmp_path, use_history):
    samples, _, paths = _inputs(tmp_path)
    text = "完成本段沟槽开挖，边坡仍需人工修整"
    for method in ("evidence_check", "cross_record"):
        source = samples[0]["contexts"][method]["current_evidence"][0]
        source["data"]["completion"] = text
        source["content_sha256"] = canonical_sha256(source["data"])
    history = samples[0]["contexts"]["cross_record"]["approved_history"][0]
    history["data"]["completion"] = text
    history["content_sha256"] = canonical_sha256(history["data"])
    def alter(response, _):
        response["fields"]["completion_status"] = text
        response["field_sources"]["completion_status"] = [{"source_kind": "daily_log",
            "source_id": "synthetic-history" if use_history else "synthetic-log", "field_path": "completion"}]
    result = _run(tmp_path, samples, freeze_formal(samples), paths, JointProvider(mutation=alter), methods=["cross_record"])
    row = result["records"][2]
    if use_history:
        assert row["status"] == "failed" and row["prediction"] is None
        assert row["error_code"] == "current_evidence_missing"
    else:
        assert row["status"] == "completed" and row["prediction"]["completion_status"] == text
        ref = row["field_citations"]["completion_status"][0]
        assert ref["source_id"] == "synthetic-log" and ref["field_path"] == "completion" and ref["value"] == text
        assert row["execution"]["fact_authority"] == "unconfirmed_model_candidate"
