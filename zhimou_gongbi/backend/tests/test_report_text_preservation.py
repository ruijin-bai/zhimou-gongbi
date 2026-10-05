import asyncio
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from app.models.report import WeeklyReport, MonthlyReport
from app.services.report_service import ReportService
from app.services.report_ledger_service import content_digest
from app.services.report_text_service import generated_text
from tests.test_report_mainline_ledger import seeded, generate


def test_regeneration_retains_correction_identity_only_when_new_snapshot_covers_actual_entries():
    marker = {'original_entry_id':'original','correction_entry_ids':['reversal','replacement'],'reason':'human correction'}
    old = SimpleNamespace(progress='human text',ledger_snapshot={'correction':marker})
    snapshot = {'records':[{'source_kind':'actual_entry','source_id':item} for item in ['original','reversal','replacement']]}
    generated_text(snapshot, {'progress':'automatic'}, old)
    assert snapshot['correction'] == marker and snapshot['correction'] is not marker
    assert content_digest({k:v for k,v in snapshot.items() if k != 'content_sha256'}) == snapshot['content_sha256']
    for records in ([], [{'source_kind':'actual_entry','source_id':'reversal'}], [{'source_kind':'image','source_id':'replacement'},{'source_kind':'actual_entry','source_id':'reversal'}]):
        incomplete = {'records':records}
        generated_text(incomplete, {'progress':'automatic'}, old)
        assert 'correction' not in incomplete


def test_unknown_old_text_and_manual_clear_are_preserved_without_overwriting_auto_fields():
    snapshot = {"value_report": {"period": {"amounts": [{"currency": "USD", "amount": "20.00"}]}}}
    old = SimpleNamespace(progress="", personnel_summary="old auto", ledger_snapshot={
        "generated_text": {"progress": "old auto", "personnel_summary": "old auto"},
        "value_report": {"period": {"amounts": [{"currency": "USD", "amount": "10.00"}]}}})
    result = generated_text(snapshot, {"progress": "new auto", "personnel_summary": "new resources"}, old)
    assert result == {"progress": "", "personnel_summary": "new resources"}
    assert snapshot["preserved_manual_fields"] == ["progress"]
    assert snapshot["value_changes"][0]["metric"] == "period"
    digest = snapshot.pop("content_sha256")
    assert content_digest(snapshot) == digest
    assert generated_text({}, {"progress": "new"}, SimpleNamespace(progress="old unknown", ledger_snapshot=None))["progress"] == "old unknown"


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_regeneration_preserves_saved_human_paragraphs_and_refreshes_auto_resources(tmp_path, kind):
    async def run():
        async with seeded(tmp_path) as (db, c):
            first = await generate(db, c, kind)
            model = WeeklyReport if kind == "weekly" else MonthlyReport
            report = await db.get(model, first["id"])
            report.progress = "human explanation retained"
            report.materials_summary = ""  # deliberate human clear
            setattr(report, "next_week_plan" if kind == "weekly" else "next_month_plan", "human next action")
            c["log"].personnel_count = 7
            c["actual"].amount_snapshot = Decimal("45.00")
            await db.flush()
            updated = await generate(db, c, kind, regenerate=True)
            assert updated["progress"] == "human explanation retained"
            assert updated["materials_summary"] == ""
            assert updated["next_week_plan" if kind == "weekly" else "next_month_plan"] == "human next action"
            assert "7 人" in updated["personnel_summary"]
            assert updated["total_output_value"] == (45 if kind == "weekly" else 65)
            assert "progress" in updated["ledger_snapshot"]["preserved_manual_fields"]
            assert updated["ledger_snapshot"]["generated_text"]["progress"] != updated["progress"]
            snapshot = dict(updated["ledger_snapshot"]); digest = snapshot.pop("content_sha256")
            assert content_digest(snapshot) == digest
    asyncio.run(run())
