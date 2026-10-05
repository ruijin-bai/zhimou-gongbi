"""Regeneration replaces automatic text while retaining saved human edits."""
from copy import deepcopy


def generated_text(snapshot, generated, previous=None):
    """Numeric tables are separate; unknown old text is conservatively preserved."""
    from app.services.report_ledger_service import content_digest
    result = dict(generated)
    preserved = []
    old_snapshot = getattr(previous, "ledger_snapshot", None) or {}
    correction = old_snapshot.get("correction")
    if not snapshot.get("correction") and isinstance(correction, dict):
        required = set(correction.get("correction_entry_ids") or [])
        included = {item.get("source_id") for item in snapshot.get("records", []) if item.get("source_kind") == "actual_entry"}
        if required and required.issubset(included):
            snapshot["correction"] = deepcopy(correction)
    baseline = old_snapshot.get("generated_text")
    if previous is not None:
        for key in generated:
            old_value = getattr(previous, key, None)
            if old_value is not None and (not isinstance(baseline, dict) or old_value != baseline.get(key)):
                result[key] = old_value
                preserved.append(key)
    snapshot["generated_text"] = deepcopy(generated)
    snapshot["preserved_manual_fields"] = preserved
    previous_value = old_snapshot.get("value_report")
    if previous_value:
        snapshot["value_changes"] = [{"metric": key, "previous": previous_value.get(key, {}).get("amounts", []),
            "current": snapshot.get("value_report", {}).get(key, {}).get("amounts", [])}
            for key in ("period", "annual", "cumulative")
            if previous_value.get(key, {}).get("amounts", []) != snapshot.get("value_report", {}).get(key, {}).get("amounts", [])]
    snapshot.pop("content_sha256", None)
    snapshot["content_sha256"] = content_digest(snapshot)
    return result
