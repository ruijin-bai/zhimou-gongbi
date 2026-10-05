"""U08 real source/read-only file -> NEW dedicated PostgreSQL -> frozen reports.

Only the hard-pinned isolated container port 55439 is used. Import activation,
currency and source-cumulative preference are isolated test choices, not business
approval. No existing database is migrated, cleared, or replaced.
"""
import asyncio
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import upgrade_pg_opening as isolated
from alembic import command
from alembic.config import Config
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.core.time_utils import utcnow_naive
from app.models import DailyLog, ActualEntry
from app.models.report_source import ReportSource
from app.models.historical_value import HistoricalPeriodValue
from app.services.report_service import ReportService
from app.services.report_source_service import ReportSourceService
from app.services.export_service import ExportService


async def reports(project_id):
    assert isolated.NAME.startswith("upgrade_u05_opening_")
    assert isolated.DSN == "postgresql+asyncpg://postgres@127.0.0.1:55439/" + isolated.NAME
    engine = create_async_engine(isolated.DSN)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    result = {}
    async with factory() as db:
        for key, kind, period, as_of in (("june", "monthly", "2026-06", date(2026, 6, 30)),
                ("october", "monthly", "2026-10", date(2026, 10, 4)),
                ("week", "weekly", "2026-09-28", date(2026, 10, 4))):
            generate = ReportService.generate_weekly_report if kind == "weekly" else ReportService.generate_monthly_report
            submit = ReportService.submit_weekly_report if kind == "weekly" else ReportService.submit_monthly_report
            report = await generate(period, None, db, project_id=project_id, as_of=as_of, fact_cutoff=utcnow_naive())
            value = report["ledger_snapshot"]["value_report"]
            integrity = await ReportSourceService.verify_integrity(db, report_kind=kind, report_id=report["id"])
            assert integrity["verdict"] == "intact", integrity
            assert (await submit(report["id"], db))["status"] == "submitted"
            assert report["ledger_snapshot"]["physical_progress"]["value_report_blocked"] is False
            assert report["evidence"]["records_count"] == 0
            if key == "june":
                assert value["period"]["state"] == "known" and value["period"]["amounts"][0]["amount"] is not None
                assert len(value["period"]["historical"]["record_ids"]) == 2
            else:
                assert value["cumulative"]["amounts"][0]["amount"] == "16209604.44"
                assert value["annual"]["amounts"][0]["amount"] == "15882066.02"
                assert value["period"]["state"] == "partial" and value["period"]["amounts"][0]["amount"] is None
                assert value["period"]["historical"]["overlapping_periods"] or value["period"]["historical"]["source_conflicts"]
                assert len(value["overlap_entry_ids"]) == 1
            result[key] = {"report_id": report["id"], "status": "submitted", "value": value,
                "source_count": await db.scalar(select(func.count()).select_from(ReportSource).where(ReportSource.report_id == report["id"])),
                "integrity": integrity["verdict"], "no_photos_or_physical_weights_required": True}
            folder = Path("../../output/pdf/u08-value-source") / isolated.NAME
            folder.mkdir(parents=True, exist_ok=True)
            excel_export = ExportService.export_weekly_report_excel if kind == "weekly" else ExportService.export_monthly_report_excel
            pdf_export = ExportService.export_weekly_report_pdf if kind == "weekly" else ExportService.export_monthly_report_pdf
            for extension, payload in (("xlsx", await excel_export(report["id"], db)),
                    ("pdf", await pdf_export(report["id"], db)), ("zip", await ExportService.export_report_package(report["id"], kind, db))):
                (folder / f"{key}.{extension}").write_bytes(payload)
            import io
            from openpyxl import load_workbook
            primary = load_workbook(io.BytesIO(await excel_export(report["id"], db))).active
            if key != "june":
                assert primary["C8"].value == "未知"
                assert primary["C9"].value == "15,882,066.02" and primary["C10"].value == "16,209,604.44"
            result[key]["export_folder"] = str(folder.resolve())
        assert await db.scalar(select(func.count()).select_from(DailyLog)) == 1  # the pre-existing isolated draft only
        result["counts"] = {"daily_logs": 1, "historical_periods": await db.scalar(select(func.count()).select_from(HistoricalPeriodValue)),
            "actual_entries": await db.scalar(select(func.count()).select_from(ActualEntry))}
        await db.commit()
    await engine.dispose()
    return result


if __name__ == "__main__":
    source = Path(sys.argv[1])
    content = source.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    preview = isolated.ValueWorkbookParser.preview(content, file_name=source.name)
    asyncio.run(isolated.prepare())
    command.upgrade(Config("alembic.ini"), "head")
    fixture = asyncio.run(isolated.old_fixture())
    opening = asyncio.run(isolated.contracts(*fixture, preview))
    result = asyncio.run(reports(fixture[0]))
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    receipt = {"database": isolated.NAME, "port": 55439, "source_sha256": digest, "source_unchanged": True,
        "business_database_modified": False, "isolated_currency": opening["currency"],
        "isolated_source_conflict_resolution": opening["source_conflict_resolution"], "reports": result}
    output = Path("../../output/upgrade/u08-value-reports-pg.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"database": isolated.NAME, "source_unchanged": True, "business_database_modified": False,
        "reports": {key: {"status": item["status"], "integrity": item["integrity"], "source_count": item["source_count"]}
            for key, item in result.items() if key != "counts"}, "counts": result["counts"]}, ensure_ascii=True))
