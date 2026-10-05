"""Same frozen cents in primary Excel/PDF/ZIP; unknown and source grain retained."""
import asyncio
import hashlib
import io
import json
import zipfile
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from app.config import settings
from app.core.time_utils import utcnow_naive
from app.models.report import WeeklyReport, MonthlyReport
from app.models.fact_ledger import SourceKind
from app.schemas.historical_value import HistoryActivateInput
from app.services.historical_value_service import HistoricalValueService
from app.services.value_workbook_parser import ValueWorkbookParser
from app.services.fact_ledger_service import FactLedgerService
from app.services.report_service import ReportService
from app.services.export_service import ExportService
from app.services.report_value_export_service import decimal_text, frozen_context
from tests.test_capture_contract import scenario
from tests.test_historical_opening_contract import stage_input
from tests.test_value_workbook_parser import workbook


def test_export_decimal_precision_is_not_limited_by_float_and_unknown_is_not_zero():
    assert decimal_text("9007199254740993.01") == "9,007,199,254,740,993.01"
    assert decimal_text("0.00") == "0.00"
    assert decimal_text(None) == "未知"


def test_legacy_context_is_not_backfilled_and_new_unknown_name_is_not_taken_from_live_project():
    current={'project_name':'changed','project_code':'NEW','workpoint_name':'changed scope'}
    assert frozen_context({'value_report':{}},current) is current
    frozen={'value_report':{'report_context':{'project_name':None,'project_code':'OLD','workpoint_name':None}}}
    assert frozen_context(frozen,current)=={'project_name':'','project_code':'OLD','workpoint_name':''}
    assert current['project_name']=='changed'


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_frozen_value_exports_keep_year_opening_net_unknown_and_manual_text(monkeypatch, tmp_path, kind):
    monkeypatch.setattr(settings, "HISTORICAL_IMPORT_APPLY_ENABLED", True)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            preview = ValueWorkbookParser.preview(workbook(weekly_qty=0))
            batch = await HistoricalValueService.stage(db, project_id=str(project.id), data=stage_input(preview, task),
                preview=preview, actor_id=str(manager.id))
            await HistoricalValueService.activate(db, batch_id=batch["id"], data=HistoryActivateInput(), actor_id=str(manager.id))
            entry = await FactLedgerService.release_actual_entry(db, work_task_id=str(task.id), quantity=10,
                occurrence_date=date(2026, 7, 11), released_by=str(manager.id), unit_price=10, currency="USD", source_kind=SourceKind.real_capture)
            generate = ReportService.generate_weekly_report if kind == "weekly" else ReportService.generate_monthly_report
            data = await generate("2026-07-06" if kind == "weekly" else "2026-07", None, db,
                project_id=str(project.id), as_of=date(2026,7,12), fact_cutoff=utcnow_naive())
            report = await db.get(WeeklyReport if kind == "weekly" else MonthlyReport, data["id"])
            report.progress = '=HYPERLINK("https://invalid.test", "human exact")'
            report.personnel_summary = "optional human resources"
            setattr(report, "next_week_plan" if kind == "weekly" else "next_month_plan", "human next action")
            await db.flush()
            frozen = report.ledger_snapshot["value_report"]
            compiled_name=project.name
            metadata=frozen['report_context']
            assert metadata['template_version']=='internal-value-'+kind+'-v1'
            assert metadata['timezone']==project.timezone and metadata['source_mode']==project.data_environment
            assert metadata['metric_version']==report.metric_version
            # Real current records mutate after freeze; exports must retain this version's facts.
            task.unit_price = Decimal("999")
            project.name='CHANGED AFTER FREEZE';project.timezone='Asia/Shanghai';project.data_environment='production'
            await db.flush()
            export = ExportService.export_weekly_report_excel if kind == "weekly" else ExportService.export_monthly_report_excel
            payload = await export(str(report.id), db)
            wb = load_workbook(io.BytesIO(payload), data_only=False)
            primary = wb["产值主报"]
            assert primary['B2'].value==compiled_name
            assert any(metadata['template_version'] in str(cell.value) and metadata['timezone'] in str(cell.value) for row in primary for cell in row)
            assert frozen['report_context']==metadata and metadata['project_name']==compiled_name
            assert primary["C9"].value == "300.00" and primary["C10"].value == "1,100.00"
            assert primary["D8"].value == "100.00"
            assert primary["C8"].value == ("未知" if kind == "weekly" else "100.00")
            cell = next(cell for row in primary for cell in row if cell.value == report.progress)
            assert cell.data_type == "s"  # text stays literal, no spreadsheet formula execution
            assert "期间对账" in wb.sheetnames and "可选资源观察" in wb.sheetnames
            assert not any("人天" in str(c.value) for row in primary for c in row)
            pdf_export = ExportService.export_weekly_report_pdf if kind == "weekly" else ExportService.export_monthly_report_pdf
            pdf = await pdf_export(str(report.id), db)
            text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)
            assert "1,100.00" in text and "300.00" in text and "100.00" in text
            assert compiled_name in text and 'CHANGED AFTER FREEZE' not in text
            assert metadata['template_version'] in text and metadata['timezone'] in text
            if kind == "weekly": assert "未知" in text
            assert "human exact" in text and "human next action" in text
            assert "总人天" not in text and "批准" not in text  # no fake signature/extra report approval
            with zipfile.ZipFile(io.BytesIO(await ExportService.export_report_package(str(report.id), kind, db))) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                assert json.loads(archive.read("ledger.json"))["value_report"] == frozen
                assert "report.pdf" in archive.namelist()
                for row in manifest["file_mapping"]:
                    if row["packaged"]:
                        assert hashlib.sha256(archive.read(row["archive_path"])).hexdigest() == row["sha256"]
                assert manifest["facts_integrity"]["verdict"] == "changed"  # task changed; export not silently rewritten
    asyncio.run(run())
