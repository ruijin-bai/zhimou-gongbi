"""U08 period/resource contracts; isolated database, no external provider."""
import asyncio
import io
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from app.core.exceptions import AppException, ValidationException, app_exception_handler
from app.models.report import WeeklyReport
from app.schemas.report import WeeklyReportGenerate
from app.services.report_service import ReportService, _weekly_to_dict
from app.services.export_service import ExportService
from app.utils.resource_observations import observe_resources, format_observations, material_kind
from tests.test_report_mainline_ledger import seeded, generate


def test_http_non_monday_has_machine_readable_iso_year_boundary():
    app = FastAPI()
    app.add_exception_handler(AppException, app_exception_handler)
    @app.post("/generate")
    def endpoint(data: WeeklyReportGenerate):
        from app.utils.date_utils import require_report_week_start
        # Resolve the default project's calendar at the service boundary, not in the schema.
        return {"week_start": require_report_week_start(data.week_start, None).isoformat()}
    with TestClient(app) as client:
        response = client.post("/generate", json={"week_start": "2027-01-01"})
        assert response.status_code == 422
        assert response.json()["data"] == {"canonical_week_start": "2026-12-28",
            "canonical_week_end": "2027-01-03", "iso_year": 2026, "iso_week": 53}
        assert client.post("/generate", json={"week_start": "2026-12-28"}).status_code == 200


def test_direct_service_rejects_non_monday_before_any_report_mutation(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, context):
            project_id = str(context['project'].id)
            before = list((await db.execute(select(WeeklyReport))).scalars())
            for call in (ReportService.generate_weekly_report("2027-01-01", None, db, project_id=project_id),
                         ReportService.generate_all_weekly("2027-01-01", project_id, db)):
                with pytest.raises(ValidationException) as error:
                    await call
                assert error.value.code == 422
                assert error.value.data["canonical_week_start"] == "2026-12-28"
            assert list((await db.execute(select(WeeklyReport))).scalars()) == before
    asyncio.run(run())


def test_observations_preserve_zero_unknown_mixed_and_same_day_overlap():
    def log(**values):
        return SimpleNamespace(id=values.pop("id"), date=date(2026, 10, 1), created_by="author", version=2,
            personnel_count=values.pop("personnel_count", None), personnel=None,
            machinery_count=values.pop("machinery_count", None), machinery=values.pop("machinery", None),
            materials=values.pop("materials", None))
    rows = [log(id="a", personnel_count=0, machinery="挖掘机", machinery_count=0, materials="5 m³"),
            log(id="b", personnel_count=4, machinery="挖掘机×2", machinery_count=3, materials="水泥2袋"),
            log(id="c", machinery_count=5)]
    result = observe_resources(rows)
    assert result["reported_dates"] == 1 and result["record_count"] == 3
    assert result["personnel"] == {"known_records": 2, "missing_records": 1, "reported_peak": 4}
    assert result["machinery"] == {"known_records": 3, "missing_records": 0, "reported_peak": 5}
    assert result["records"][0]["equipment_observations"][0]["count"] is None
    assert result["records"][1]["equipment_observations"][0]["count"] == 2
    assert result["records"][1]["machinery_count"] == 3  # conflicting observations stay separate
    assert result["person_days"] is None and result["machinery_shifts"] is None
    assert "0 人" in format_observations(result, "personnel")
    assert "5 台" in format_observations(result, "machinery")
    assert material_kind(result) == "mixed"
    assert "合计" not in (format_observations(result, "materials") or "")
    empty = observe_resources([])
    assert empty["personnel"]["reported_peak"] is None
    assert format_observations(empty, "machinery") is None


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
@pytest.mark.parametrize("layout", ["legacy", "value"])
def test_generation_freezes_observations_and_export_does_not_zero_fill(tmp_path, kind, layout):
    async def run():
        async with seeded(tmp_path) as (db, context):
            context["log"].personnel_count = 0
            context["log"].machinery_count = 0
            await db.flush()
            report = await generate(db, context, kind)
            observations = report["resource_observations"]
            row = next(row for row in observations["records"] if row["daily_log_id"] == str(context["log"].id))
            assert row["personnel_count"] == row["machinery_count"] == 0
            assert row["author_id"] == str(context["log"].created_by)
            assert report["total_person_days"] is None and report["total_machinery_days"] is None
            assert "0 人" in report["personnel_summary"] and "0 台" in report["machinery_summary"]
            export = ExportService.export_weekly_report_excel if kind == "weekly" else ExportService.export_monthly_report_excel
            if layout == "legacy":
                from app.models.report import MonthlyReport
                stored = await db.get(WeeklyReport if kind == "weekly" else MonthlyReport, report["id"])
                stored.ledger_snapshot = {k: v for k, v in stored.ledger_snapshot.items() if k != "value_report"}
            content = await export(report["id"], db)
            cells = [str(cell) for row in load_workbook(io.BytesIO(content)).active.values for cell in row if cell is not None]
            if layout == "legacy":
                resource_row = next(row for row in load_workbook(io.BytesIO(content)).active.values if row[0] == "人员投入合计")
                assert "未知" in resource_row[1] and "未知" in resource_row[3]
            else:
                rows = list(load_workbook(io.BytesIO(content))["可选资源观察"].values)
                resource_row = next(row for row in rows if row[1] == str(context["log"].id))
                assert resource_row[4] == resource_row[6] == 0
                assert any(row[4] == row[6] == "未提供" for row in rows)
                assert not any("人天" in text or "台班" in text for text in cells)
            assert "0 人天" not in cells and "0 个" not in cells
            pdf_export = ExportService.export_weekly_report_pdf if kind == "weekly" else ExportService.export_monthly_report_pdf
            assert (await pdf_export(report["id"], db)).startswith(b"%PDF")
    asyncio.run(run())


def test_invalid_regeneration_does_not_delete_existing_draft_and_legacy_read_keeps_dates(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db, context):
            report = await generate(db, context)
            with pytest.raises(ValidationException):
                await ReportService.generate_weekly_report("2026-09-21", None, db, project_id=str(context["project"].id),
                    regenerate=True, as_of=date(2026, 9, 20))
            stored = (await db.execute(select(WeeklyReport).where(WeeklyReport.id == report["id"]))).scalar_one()
            assert _weekly_to_dict(stored)["progress"] == report["progress"]
            stored.week_start = date(2026, 9, 24)
            legacy = _weekly_to_dict(stored)
            assert legacy["week_start"] == "2026-09-24" and legacy["period_basis"] == "legacy_period"
            assert legacy["canonical_week_start"] == "2026-09-21"
            assert stored.week_start == date(2026, 9, 24)
            stored.ledger_snapshot = None
            stored.total_person_days = 99
            stored.total_machinery_days = 77
            old = _weekly_to_dict(stored)
            assert old["resource_policy"] == "legacy_resource_counts"
            assert old["total_person_days"] == 99 and old["total_machinery_days"] == 77
    asyncio.run(run())
