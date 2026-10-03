"""正常实绩更正/日报撤回自动传播，失败保持同事务原状态。"""
import asyncio
import hashlib
from datetime import timedelta
import pytest
from sqlalchemy import func, select

from tests.test_mainline_fact_pipeline import _run, _log, _approve, DAY
from app.config import settings
from app.models.daily_log import DailyLogStatus
from app.models.fact_ledger import ActualEntry
from app.models.report import WeeklyReport
from app.services.daily_log_service import DailyLogService
from app.services.fact_ledger_service import FactLedgerService
from app.services.report_service import ReportService
from app.services.report_source_service import ReportSourceService


async def formal(db, project, wp, task, creator, reviewer, tmp_path):
    log, image = await _log(db, project, wp, task, creator, 10)
    path = tmp_path / "synthetic-original.bin"
    path.write_bytes(b"synthetic-normal-report-source")
    image.file_path = str(path)
    image.content_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
    await db.flush()
    approved = await _approve(db, log, creator, reviewer)
    week_start = DAY - timedelta(days=DAY.weekday())
    report = await ReportService.generate_weekly_report(week_start.isoformat(), None, db,
        project_id=str(project.id), as_of=DAY)
    await ReportService.submit_weekly_report(report["id"], db)
    await db.commit()
    return log, approved["actual_entry_id"], report


@pytest.mark.parametrize("action,quantity", [("correct", 8), ("withdraw", 0)])
def test_normal_correction_creates_new_report_with_complete_final_sources(tmp_path, monkeypatch, action, quantity):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    async def scenario(db, project, wp, task, creator, reviewer):
        log, entry_id, report = await formal(db, project, wp, task, creator, reviewer, tmp_path)
        if action == "correct":
            result = await FactLedgerService.correct_actual_entry(db, entry_id=entry_id,
                reason="合成更正8", corrected_by=str(reviewer.id), new_quantity=8)
            impact = result["report_impact"]
        else:
            result = await DailyLogService.correct_approval(str(log.id), "合成撤回", str(reviewer.id), db)
            impact = result["correction"]["report_impacts"][0]
            await db.refresh(log)
            assert log.status == DailyLogStatus.returned and log.version == 2
        assert len(impact["created_revisions"]) == 1
        revision_id = impact["created_revisions"][0]["new_revision_id"]
        original = await db.get(WeeklyReport, report["id"])
        revision = await db.get(WeeklyReport, revision_id)
        assert original.total_quantity == 10 and original.total_output_value == 25
        assert revision.total_quantity == quantity and revision.total_output_value == quantity * 2.5
        assert revision.revision_of_id == original.id and revision.revision_number == 2
        verification = await ReportSourceService.verify_integrity(db, report_kind="weekly", report_id=revision_id)
        assert verification["verdict"] == "intact", verification
    asyncio.run(_run(scenario))


@pytest.mark.parametrize("action", ["correct", "withdraw"])
def test_report_propagation_failure_rolls_back_correction_and_daily_transition(tmp_path, monkeypatch, action):
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    async def scenario(db, project, wp, task, creator, reviewer):
        log, entry_id, _ = await formal(db, project, wp, task, creator, reviewer, tmp_path)
        async def fail(*args, **kwargs):
            raise RuntimeError("synthetic propagation fault")
        monkeypatch.setattr(ReportSourceService, "propagate_correction", staticmethod(fail))
        with pytest.raises(RuntimeError, match="synthetic propagation fault"):
            if action == "correct":
                await FactLedgerService.correct_actual_entry(db, entry_id=entry_id,
                    reason="合成更正故障", corrected_by=str(reviewer.id), new_quantity=8)
            else:
                await DailyLogService.correct_approval(str(log.id), "合成撤回故障", str(reviewer.id), db)
        await db.refresh(log)
        assert log.status == DailyLogStatus.submitted and log.version == 1
        assert log.output_value_published_at is not None
        assert await db.scalar(select(func.count()).select_from(ActualEntry)) == 1
        assert await db.scalar(select(func.count()).select_from(WeeklyReport)) == 1
    asyncio.run(_run(scenario))
