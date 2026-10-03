"""Optional, versioned finding evaluation over frozen JSON; no runtime or file access.

Labels are independently declared, never inferred from model prose. Citation
matching establishes traceability, not whether a pictured construction fact is true.
"""
from collections import Counter
from datetime import date, datetime
from typing import Literal

try:
    from .eval_protocol import canonical_sha256
except ImportError:  # Direct CLI imports from its own tools directory.
    from eval_protocol import canonical_sha256


OUTPUT_CONTRACT = "recognition_output_v2"
LABEL_PROTOCOL = "finding_labels_v1"
FindingCode = Literal["evidence_missing", "record_conflict", "history_conflict", "plan_conflict",
                      "image_conflict", "unit_conflict", "date_conflict", "duplicate_evidence"]
FINDING_CODES = frozenset(FindingCode.__args__)
REF_FIELDS = frozenset(("source_kind", "source_id", "source_version", "content_sha256", "field_path", "value"))


def image_sources(images):
    """Stable raw-input anchors. A byte hash is never an asserted image observation."""
    result = []
    for image in images:
        data = {"byte_sha256": image["sha256"]}
        result.append({"source_kind": "image_input", "source_id": image["image_id"],
            "source_version": image["sha256"], "content_sha256": canonical_sha256(data), "data": data})
    return result


def output_envelope(record):
    if any(key not in record for key in ("prediction", "field_citations", "findings")):
        raise ValueError("完整输出缺少prediction/field_citations/findings")
    if not isinstance(record["prediction"], dict) or not isinstance(record["field_citations"], dict) or not isinstance(record["findings"], list):
        raise ValueError("完整输出结构不正确")
    if len(record["findings"]) > 8 or any(not isinstance(row, dict) for row in record["findings"]):
        raise ValueError("完整输出findings须为最多8条对象")
    return {key: record[key] for key in ("prediction", "field_citations", "findings")}


def output_support(record):
    execution = record.get("execution")
    if execution is not None and not isinstance(execution, dict):
        raise ValueError("execution必须是对象或null")
    contract = (execution or {}).get("output_contract")
    if contract is None:
        return "legacy_reference"
    if contract != OUTPUT_CONTRACT:
        raise ValueError("未知执行输出口径")
    return OUTPUT_CONTRACT


def _field(data, path):
    if not isinstance(path, str) or not path:
        raise ValueError("引用路径缺失")
    value = data
    for key in path.split("."):
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdecimal() and int(key) < len(value):
            value = value[int(key)]
        else:
            raise ValueError("引用字段不存在")
    return value


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _date(value):
    if not isinstance(value, str):
        raise ValueError("scope_date_missing")
    return date.fromisoformat(value)


def _aware(value):
    if not isinstance(value, str):
        raise ValueError("scope_timestamp_missing")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp_timezone_missing")
    return parsed


def validate_method_visibility(context, images, method):
    """Shared production/label visibility rules, using only explicit JSON.

The production adapter first applies its stricter shape/size schema; labels
apply this without importing app, ORM, config, or opening input image files.
"""
    if not isinstance(context, dict) or any(not _text(context.get(key)) for key in ("project_id", "work_task_id")):
        raise ValueError("scope_missing")
    day, cutoff = _date(context.get("as_of")), _aware(context.get("fact_cutoff"))
    categories = {key: context.get(key, []) for key in ("current_evidence", "approved_history", "p6_reference")}
    if any(not isinstance(rows, list) for rows in categories.values()):
        raise ValueError("source_list_invalid")
    current, history, plans = (categories[key] for key in ("current_evidence", "approved_history", "p6_reference"))
    ids = context.get("image_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 16 or any(not _text(key) for key in ids) or len(set(ids)) != len(ids):
        raise ValueError("image_scope_invalid")
    if method not in ("single_image", "evidence_check", "cross_record"):
        raise ValueError("method_scope_invalid")
    if method == "single_image" and (len(ids) != 1 or current or history or plans):
        raise ValueError("baseline_context_leakage")
    if method == "evidence_check" and (history or plans):
        raise ValueError("same_day_context_leakage")
    if not isinstance(images, list) or any(not isinstance(image, dict) for image in images):
        raise ValueError("image_scope_invalid")
    image_ids = [image.get("image_id") for image in images]
    if any(not _text(key) for key in image_ids) or len(set(image_ids)) != len(image_ids) or set(image_ids) != set(ids):
        raise ValueError("image_scope_invalid")
    if any(not _text(image.get("sha256")) for image in images) or len({image["sha256"] for image in images}) != len(images):
        raise ValueError("duplicate_image_content")

    def scope(source):
        if any(source.get(key) != context[key] for key in ("project_id", "work_task_id")):
            raise ValueError("scope_mismatch")

    for image in images:
        scope(image)
        captured, recorded = _aware(image.get("capture_time")), _aware(image.get("recorded_at"))
        if captured.date() != day or captured > cutoff or recorded > cutoff:
            raise ValueError("image_time_out_of_scope")
    identities = set()
    for category, sources in (("current", current), ("history", history), ("plan", plans)):
        for source in sources:
            if not isinstance(source, dict) or not isinstance(source.get("data"), dict):
                raise ValueError("source_shape_invalid")
            scope(source)
            if any(key in source["data"] and source["data"][key] != context[key] for key in ("project_id", "work_task_id")):
                raise ValueError("scope_mismatch")
            identity = (source.get("source_kind"), source.get("source_id"))
            if not all(_text(value) for value in identity) or identity in identities:
                raise ValueError("duplicate_source_identity")
            identities.add(identity)
            version = source.get("source_version")
            if not (type(version) is int or _text(version)):
                raise ValueError("source_version_missing")
            if canonical_sha256(source["data"]) != source.get("content_sha256"):
                raise ValueError("source_content_changed")
            occurred, known = _date(source.get("event_date")), _aware(source.get("known_at"))
            if occurred > day or known > cutoff:
                raise ValueError("source_time_out_of_scope")
            kind, authority = source["source_kind"], source.get("authority")
            if category == "current":
                allowed = {"daily_log": "saved_claim", "work_task": "configured_target", "manual_measurement": "manual_measurement"}
                if kind not in allowed or allowed[kind] != authority or occurred != day:
                    raise ValueError("current_source_authority_invalid")
            elif category == "history":
                if kind not in ("daily_log", "actual_entry") or authority != "approved_actual" or (
                        kind == "daily_log" and source["data"].get("status") != "submitted"):
                    raise ValueError("history_not_approved")
            else:
                allowed = {"task_plan_mapping": "confirmed_mapping", "p6_task": "plan_reference", "p6_import": "plan_reference"}
                if kind not in allowed or allowed[kind] != authority:
                    raise ValueError("plan_authority_invalid")
    mappings = [source for source in plans if source["source_kind"] == "task_plan_mapping"]
    for plan in (source for source in plans if source["source_kind"] == "p6_task"):
        if not any(mapping["data"].get("p6_task_id") == plan["source_id"]
                   and mapping["data"].get("import_id") == plan["data"].get("import_id")
                   and mapping["data"].get("p6_task_id") and mapping["data"].get("import_id") for mapping in mappings):
            raise ValueError("plan_mapping_missing")
    if plans and not any(source["source_kind"] == "p6_task" for source in plans):
        raise ValueError("plan_task_missing")


def visible_sources(sample, method):
    if method not in ("single_image", "evidence_check", "cross_record"):
        raise ValueError("疑点扩展只支持明确三方法上下文")
    context = sample["contexts"][method]
    images = [row for row in sample["images"] if row["image_id"] in context["image_ids"]]
    validate_method_visibility(context, images, method)
    sources = []
    # A method cannot silently acquire another method's evidence privileges.
    permitted = () if method == "single_image" else (("current_evidence",) if method == "evidence_check"
                                                     else ("current_evidence", "approved_history", "p6_reference"))
    for category in permitted:
        rows = context.get(category, [])
        if not isinstance(rows, list):
            raise ValueError("方法来源必须为列表")
        sources.extend(rows)
    sources.extend(image_sources(images))
    catalogue = {}
    for source in sources:
        if not isinstance(source, dict) or not isinstance(source.get("data"), dict):
            raise ValueError("冻结来源结构无效")
        for key in ("project_id", "work_task_id"):
            if key in context and source.get(key, context[key]) != context[key]:
                raise ValueError("冻结来源范围不匹配")
        identity = (source.get("source_kind"), source.get("source_id"))
        if not all(isinstance(value, str) and value for value in identity) or identity in catalogue:
            raise ValueError("冻结来源身份缺失或重复")
        if canonical_sha256(source["data"]) != source.get("content_sha256"):
            raise ValueError("冻结来源摘要不一致")
        catalogue[identity] = source
    return catalogue


def citation_key(ref, catalogue):
    if not isinstance(ref, dict) or set(ref) != REF_FIELDS:
        raise ValueError("引用须含精确六字段")
    source = catalogue.get((ref["source_kind"], ref["source_id"]))
    if source is None or any(canonical_sha256(ref[key]) != canonical_sha256(source.get(key))
                            for key in ("source_version", "content_sha256")):
        raise ValueError("引用不属于本方法冻结上下文")
    if canonical_sha256(ref["value"]) != canonical_sha256(_field(source["data"], ref["field_path"])):
        raise ValueError("引用值不匹配")
    return canonical_sha256(ref)


def finding_key(finding, catalogue):
    if not isinstance(finding, dict) or finding.get("finding_code") not in FINDING_CODES:
        raise ValueError("疑点缺少受控finding_code")
    refs = finding.get("citations")
    if not isinstance(refs, list) or not 1 <= len(refs) <= 8:
        raise ValueError("疑点引用数量无效")
    keys = [citation_key(ref, catalogue) for ref in refs]
    if len(set(keys)) != len(keys):
        raise ValueError("疑点重复引用")
    return (finding["finding_code"], tuple(sorted(keys)))


def validate_labels(sample, context_hashes):
    if "finding_labels" not in sample:
        return
    extension = sample["finding_labels"]
    if not isinstance(extension, dict) or extension.get("protocol") != LABEL_PROTOCOL:
        raise ValueError("疑点标签扩展版本不明确")
    if extension.get("label_kind") not in ("independent_double_blind", "independent_adjudicated"):
        raise ValueError("疑点标签必须声明独立标注口径")
    if any(not isinstance(extension.get(key), str) or not extension[key].strip()
           for key in ("labeler_id", "reviewer_id", "evidence_ref")):
        raise ValueError("独立标签缺标注人/复核人/依据")
    if extension["labeler_id"].strip() == extension["reviewer_id"].strip():
        raise ValueError("疑点标签不可自审")
    methods = extension.get("methods")
    if not isinstance(methods, dict) or set(methods) - set(context_hashes):
        raise ValueError("疑点标签方法范围无效")
    catalogues = {method: visible_sources(sample, method) for method in context_hashes}
    for method, specification in methods.items():
        if not isinstance(specification, dict) or set(specification) != {"input_context_sha256", "findings"}:
            raise ValueError("每方法标签必须显式给出上下文摘要与findings列表")
        if specification["input_context_sha256"] != context_hashes[method]:
            raise ValueError("疑点标签上下文已变化")
        labels = specification["findings"]
        if not isinstance(labels, list) or len(labels) > 100:
            raise ValueError("标签缺失不能当作空负样本")
        catalogue = catalogues[method]
        keys = []
        for label in labels:
            if not isinstance(label, dict) or set(label) != {"finding_code", "citations"}:
                raise ValueError("疑点标签只接受受控代码和精确引用")
            keys.append(finding_key(label, catalogue))
        if len(set(keys)) != len(keys):
            raise ValueError("重复疑点标签")


def evaluate_record(sample, record):
    method = record["method_id"]
    labels = (sample.get("finding_labels") or {}).get("methods", {}).get(method)
    result = {"protocol": LABEL_PROTOCOL, "labelled": labels is not None, "status": "unknown",
              "output_support": output_support(record), "reason": None}
    if record["status"] != "completed":
        result["reason"] = record["status"]
    elif result["output_support"] == "legacy_reference":
        result["reason"] = "legacy_reference"
    elif labels is None:
        result["reason"] = "labels_missing"
    elif any(not isinstance(row, dict) or row.get("finding_code") is None for row in record["findings"]):
        result["reason"] = "legacy_findings_without_code"
    else:
        catalogue = visible_sources(sample, method)
        expected = Counter(finding_key(row, catalogue) for row in labels["findings"])
        tp = fp = invalid = matched_refs = predicted_refs = 0
        details = []
        for index, row in enumerate(record["findings"]):
            refs = row.get("citations", []) if isinstance(row, dict) else []
            predicted_refs += len(refs) if isinstance(refs, list) else 0
            try:
                key = finding_key(row, catalogue)
            except (ValueError, TypeError, KeyError):
                fp += 1; invalid += 1
                details.append({"index": index, "outcome": "invalid_citation_or_code"})
                continue
            if expected[key] > 0:
                tp += 1; expected[key] -= 1; matched_refs += len(key[1])
                details.append({"index": index, "outcome": "matched"})
            else:
                fp += 1
                details.append({"index": index, "outcome": "extra_or_duplicate"})
        result.update(status="evaluated", reason=None, true_positive=tp, false_positive=fp,
            false_negative=sum(expected.values()), expected=len(labels["findings"]), predicted=len(record["findings"]),
            invalid_citations=invalid, matched_citations=matched_refs, predicted_citations=predicted_refs,
            true_negative_samples=int(not labels["findings"] and not record["findings"]), details=details)
    return result


def summarize(cases):
    evaluated = [row for row in cases if row["status"] == "evaluated"]
    labelled = sum(row["labelled"] for row in cases)
    result = {"protocol": LABEL_PROTOCOL, "queue_total": len(cases), "labelled": labelled,
              "evaluated": len(evaluated), "unknown": len(cases) - len(evaluated),
              "coverage": len(evaluated) / labelled if labelled else None,
              "coverage_denominator": "labelled",
              "label_coverage": labelled / len(cases) if cases else None,
              "queue_evaluation_coverage": len(evaluated) / len(cases) if cases else None,
              "unknown_reasons": dict(Counter(row["reason"] for row in cases if row["status"] == "unknown"))}
    for key in ("true_positive", "false_positive", "false_negative", "true_negative_samples",
                "invalid_citations", "matched_citations", "predicted_citations", "expected", "predicted"):
        result[key] = sum(row[key] for row in evaluated) if evaluated else None
    tp, fp, fn = (result[key] or 0 for key in ("true_positive", "false_positive", "false_negative"))
    result["precision"] = tp / (tp + fp) if tp + fp else None
    result["recall"] = tp / (tp + fn) if tp + fn else None
    result["citation_match_rate"] = result["matched_citations"] / result["predicted_citations"] if result["predicted_citations"] else None
    return result
