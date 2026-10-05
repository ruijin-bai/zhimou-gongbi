"""Read-only source inspection. Output remains local/ignored; no database is opened."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.value_workbook_parser import ValueWorkbookParser

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    parser.add_argument("--output", default="../../output/upgrade/history-preview.json")
    options = parser.parse_args()
    source = Path(options.source)
    before = source.read_bytes()
    preview = ValueWorkbookParser.preview(before, file_name=source.name)
    assert source.read_bytes() == before, "Source workbook must remain unchanged"
    output = Path(options.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {"source_sha256": preview["source_sha256"], "source_unchanged": True, "business_database_modified": False, "sheets": []}
    for sheet in preview["sheets"]:
        summary["sheets"].append({"sheet": sheet["sheet"], "items": len(sheet["items"]), "periods": len(sheet["periods"]),
            "granularities": sorted({p["granularity"] for p in sheet["periods"]}), "opening_cutoff": sheet["opening_preview"]["cutoff_date"],
            "opening_amount": sheet["opening_preview"]["amount"], "known_opening_quantity_items": sheet["opening_preview"]["known_quantity_items"],
            "currency": sheet["currency"], "gaps": len(sheet["gaps"]),
            "max_period_vs_cumulative_cent_delta": max((abs(float(p["cumulative_vs_period_cent_delta"])) for p in sheet["periods"] if p["cumulative_vs_period_cent_delta"] is not None), default=None),
            "max_summary_vs_detail_cent_delta": max((abs(float(p["summary_vs_detail_cent_delta"])) for p in sheet["periods"] if p["summary_vs_detail_cent_delta"] is not None), default=None)})
    output.with_name("history-preview-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=True))
