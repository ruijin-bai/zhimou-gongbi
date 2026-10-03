"""提交周/月报拒绝来源变化、不可判定及未纳入的更正，原稿不丢失。"""
import asyncio
import pytest
from sqlalchemy import delete

from tests.test_report_mainline_ledger import seeded, generate
from app.core.exceptions import ConflictException, ValidationException
from app.models.report import WeeklyReport, MonthlyReport, ReportStatus
from app.models.report_source import ReportSource
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind
from app.services.report_service import ReportService
from app.services.report_source_service import ReportSourceService


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
@pytest.mark.parametrize("fault", ["none", "changed", "missing_hash", "unincorporated_correction"])
def test_submission_checks_frozen_sources_and_unincorporated_correction(tmp_path, monkeypatch, kind, fault):
    from app.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    async def run():
        async with seeded(tmp_path) as (db, c):
            result = await generate(db, c, kind)
            model = WeeklyReport if kind == "weekly" else MonthlyReport
            report = await db.get(model, result["id"])
            submit = ReportService.submit_weekly_report if kind == "weekly" else ReportService.submit_monthly_report
            if fault == "changed":
                c["image_file"].write_bytes(b"synthetic-changed-original")
            elif fault == "missing_hash":
                await db.execute(delete(ReportSource).where(ReportSource.report_id == report.id))
            elif fault == "unincorporated_correction":
                # Append-only reversal leaves the frozen original record intact.
                db.add(ActualEntry(project_id=c["project"].id, work_task_id=c["task"].id,
                    quantity=-10, unit="m3", occurrence_date=c["actual"].occurrence_date,
                    kind=ActualEntryKind.reversal, source_kind=SourceKind.synthetic,
                    corrects_entry_id=c["actual"].id, correction_reason="合成未纳入更正",
                    released_by=c["admin"].id, release_key="submit-guard-" + kind))
                await db.flush()
                integrity = await ReportSourceService.verify_integrity(db, report_kind=kind, report_id=result["id"])
                assert integrity["verdict"] == "intact", integrity
            if fault == "none":
                assert (await submit(result["id"], db))["status"] == "submitted"
            else:
                expected = ValidationException if fault == "missing_hash" else ConflictException
                with pytest.raises(expected):
                    await submit(result["id"], db)
                await db.refresh(report)
                assert report.status == ReportStatus.draft
                assert report.ledger_snapshot == result["ledger_snapshot"]
    asyncio.run(run())
