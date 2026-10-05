"""Optional resource observations, without inferring worker-days or equipment shifts.

Multiple records may describe the same crew or machine on the same date. Keep
each observation and its source; counts are neither unique assets nor duration.
The legacy aggregator remains available only for compatibility with old callers.
"""
from app.utils.resource_aggregate import _split_chunks, _COUNT_RE, _TAI_RE, _QTY_RE

POLICY_VERSION = "resource-observations-v1"


def observe_resources(logs):
    rows = []
    for log in logs:
        machinery = getattr(log, "machinery", None)
        equipment = []
        for chunk in _split_chunks(machinery or ""):
            if chunk == "无":
                continue
            match = _COUNT_RE.search(chunk) or _TAI_RE.search(chunk)
            equipment.append({"text": chunk,
                "name": chunk[:match.start()].strip() if match else chunk,
                "count": int(match.group(1)) if match else None})
        materials = getattr(log, "materials", None)
        rows.append({"daily_log_id": str(log.id) if getattr(log, "id", None) else None,
            "date": log.date.isoformat(), "author_id": str(log.created_by) if getattr(log, "created_by", None) else None,
            "version": getattr(log, "version", None),
            "personnel_count": getattr(log, "personnel_count", None),
            "personnel_text": getattr(log, "personnel", None),
            "machinery_count": getattr(log, "machinery_count", None),
            "machinery_text": machinery, "equipment_observations": equipment,
            "materials_text": materials,
            "material_items": [{"text": chunk, "kind": "quantity_text" if _QTY_RE.match(chunk) else "material_text"}
                for chunk in _split_chunks(materials or "") if chunk != "无"]})
    def coverage(field):
        values = [row[field] for row in rows if row[field] is not None]
        return {"known_records": len(values), "missing_records": len(rows) - len(values),
            "reported_peak": max(values) if values else None}
    return {"policy_version": POLICY_VERSION, "records": rows,
        "record_count": len(rows), "reported_dates": len({row["date"] for row in rows}),
        "personnel": coverage("personnel_count"), "machinery": coverage("machinery_count"),
        "person_days": None, "machinery_shifts": None,
        "basis": "逐条已批准日报观察；同日人员/设备可能重叠，无身份、工时或班次依据，不合计人天/台班。"}


def format_observations(observations, kind):
    lines = []
    for row in observations["records"]:
        if kind == "materials":
            text = row["materials_text"]
        else:
            count = row[f"{kind}_count"]
            unit = "人" if kind == "personnel" else "台（填报观察数）"
            parts = ([f"{count} {unit}"] if count is not None else [])
            if row[f"{kind}_text"]:
                parts.append(row[f"{kind}_text"])
            text = "；".join(parts)
        if text:
            lines.append(f"{row['date']}：{text}")
    return "\n".join(lines) if lines else None


def material_kind(observations):
    kinds = {item["kind"] for row in observations["records"] for item in row["material_items"]}
    return "mixed" if len(kinds) > 1 else ("quantity" if "quantity_text" in kinds else "material" if kinds else None)
