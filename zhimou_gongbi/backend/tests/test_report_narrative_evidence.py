"""C03 report grounding: synthetic, isolated SQLite, no lifespan/seed or real AI calls."""
import asyncio
import copy
import json
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.factory import AIServiceFactory, AIServiceUnavailable
from app.api import reports
from app.core.exceptions import AppException, ConflictException, ValidationException, app_exception_handler
from app.database import Base
from app.dependencies import get_current_user, get_db
from app.models import Project, User, UserRole, UserProjectLink, Workpoint
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind, WorkTask
from app.models.report import MonthlyReport, ReportStatus, WeeklyReport
from app.schemas.report import WeeklyReportUpdate
from app.services.ai_narrative_service import AINarrativeService
from app.services.fact_ledger_service import FactLedgerService
from app.services.report_ledger_service import ReportLedgerService, content_digest
from app.services.report_narrative_evidence_service import build_context, evaluate, grounding, mark_stale, validate_claims
from app.services.report_service import ReportService

START, END, CUTOFF = date(2026, 9, 21), date(2026, 9, 27), datetime(2026, 9, 28)
OLD = datetime(2026, 9, 1)


@asynccontextmanager
async def world(kind="weekly", *, reversal=False):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    @event.listens_for(engine.sync_engine, "connect")
    def fk(connection, _): connection.execute("PRAGMA foreign_keys=ON")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            project = Project(name="报告引用合成项目", code=uuid4().hex, timezone="Africa/Lagos")
            other = Project(name="其他合成项目", code=uuid4().hex)
            pm = User(username=uuid4().hex, password_hash="synthetic", full_name="合成经理", role=UserRole.project_manager)
            tech = User(username=uuid4().hex, password_hash="synthetic", full_name="合成编制人", role=UserRole.technician)
            db.add_all([project, other, pm, tech]); await db.flush()
            wp = Workpoint(project_id=project.id, name="合成填筑部位", code=uuid4().hex)
            db.add_all([wp, UserProjectLink(user_id=pm.id, project_id=project.id), UserProjectLink(user_id=tech.id, project_id=project.id)])
            await db.flush()
            task = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="SYN-FILL", process_name="合成填筑",
                unit="m3", target_quantity=100, source_kind=SourceKind.synthetic, created_at=OLD, updated_at=OLD)
            db.add(task); await db.flush()
            log = DailyLog(project_id=project.id, workpoint_id=wp.id, work_task_id=task.id, created_by=tech.id,
                date=date(2026, 9, 22), status=DailyLogStatus.submitted, version=1, completion="合成批准的现场文字",
                source_kind="synthetic", output_value_published_at=datetime(2026, 9, 23), created_at=OLD, updated_at=OLD)
            db.add(log); await db.flush()
            entry = ActualEntry(project_id=project.id, work_task_id=task.id, source_log_id=log.id, source_revision=1,
                quantity=Decimal(10), unit="m3", unit_price=Decimal("2.5"), currency="USD", source_kind=SourceKind.synthetic,
                kind=ActualEntryKind.original, occurrence_date=log.date, released_at=datetime(2026, 9, 23),
                released_by=pm.id, release_key=uuid4().hex)
            db.add(entry); await db.flush()
            if reversal:
                db.add(ActualEntry(project_id=project.id, work_task_id=task.id, source_log_id=log.id, source_revision=1,
                    quantity=Decimal(-10), unit="m3", unit_price=Decimal("2.5"), currency="USD", source_kind=SourceKind.synthetic,
                    kind=ActualEntryKind.reversal, corrects_entry_id=entry.id, occurrence_date=log.date,
                    released_at=datetime(2026, 9, 24), released_by=pm.id, release_key=uuid4().hex))
                await db.flush()
            snapshot = await ReportLedgerService.capture(db, project_id=str(project.id), workpoint_id=None,
                start_date=START, as_of=END, fact_cutoff=CUTOFF)
            model = WeeklyReport if kind == "weekly" else MonthlyReport
            period = {"week_start": START, "week_end": END} if kind == "weekly" else {"month": "2026-09"}
            report = model(project_id=project.id, **period, ledger_snapshot=snapshot,
                source_state="captured", as_of=END, fact_cutoff=CUTOFF,
                progress="人工进展原稿", **({"next_week_plan": "人工下周原稿"} if kind == "weekly" else {"next_month_plan": "人工下月原稿"}))
            db.add(report); await db.flush()
            await ReportLedgerService.freeze(db, kind, report, snapshot)
            await db.commit()
            yield SimpleNamespace(db=db, project=project, other=other, pm=pm, tech=tech, wp=wp, task=task,
                log=log, entry=entry, report=report, kind=kind, model=model)
    finally:
        await engine.dispose()


def context_for(w):
    return build_context(w.report, "2026-09-21 ~ 2026-09-27" if w.kind == "weekly" else "2026-09")


def valid(context, *, quantity="10", amount="25"):
    def ref(field): return next(f["fact_id"] for f in context["facts"] if f["field"] == field)
    def chosen(field, value):
        rows = [row for row in context["measurements"] if row["measurement_id"] == ref(field)]
        return [rows[0]["measurement_id"]] if rows and Decimal(rows[0]["value"]) == Decimal(value) else []
    quantities, amounts = chosen("period.actuals.0.net_quantity", quantity), chosen("period.amounts.0.amount", amount)
    return {"claims": [
        {"section": "summary", "kind": "fact", "text": "" if quantities else f"本期合成填筑净量{quantity}m³。", "measurement_ids": quantities, "fact_ids": [ref("period.actuals.0.net_quantity"), ref("period.actuals.0.unit"), ref("period.actuals.0.source_kind")]},
        {"section": "summary", "kind": "fact", "text": "" if amounts else f"本期合成记录金额{amount}USD。", "measurement_ids": amounts, "fact_ids": [ref("period.amounts.0.amount"), ref("period.amounts.0.currency"), ref("period.amounts.0.source_kind")]},
        {"section": "next_plan", "kind": "proposal", "text": "建议核对合成填筑的剩余工作与现场依据。", "fact_ids": [ref("process_name")]},
    ]}


class Provider:
    model = "synthetic-test-provider"
    def __init__(self, output=None, *, hook=None, error=None): self.output, self.hook, self.error, self.prompts = output, hook, error, []
    def is_available(self): return True
    def get_provider_name(self): return "synthetic-test-provider"
    async def complete_text(self, prompt, **kwargs):
        self.prompts.append(prompt)
        if self.hook: await self.hook()
        if self.error: raise self.error
        return json.dumps(self.output, ensure_ascii=False) if not isinstance(self.output, str) else self.output


def install(monkeypatch, provider):
    monkeypatch.setattr(AIServiceFactory, "create_provider", staticmethod(lambda: provider))


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_real_service_uses_only_frozen_records_and_returns_checked_claims(monkeypatch, kind):
    async def scenario():
        async with world(kind) as w:
            future = DailyLog(project_id=w.project.id, workpoint_id=w.wp.id, created_by=w.tech.id, date=date(2026, 9, 23),
                status=DailyLogStatus.submitted, completion="NOT_IN_FROZEN_CONTEXT", source_kind="synthetic",
                output_value_published_at=datetime(2026, 9, 30))
            w.db.add(future); await w.db.flush()
            context = context_for(w); provider = Provider(valid(context)); install(monkeypatch, provider)
            result = await ReportService.generate_ai_narrative(str(w.report.id), kind, w.db)
            assert result["grounding"]["can_apply"] and result["grounding"]["context_sha256"] == context["context_sha256"]
            assert result["daily_log_count"] == 1 and "NOT_IN_FROZEN_CONTEXT" not in provider.prompts[0]
            assert "¥" not in provider.prompts[0] and "25USD" in result["summary"]
            assert Decimal(result["claims"][1]["measurements"][0]["value"]) == Decimal("25")
            assert next(ref["value"] for ref in result["claims"][0]["references"] if ref["field"] == "period.actuals.0.net_quantity") == "10"
            assert w.report.progress == "人工进展原稿"
            getter = ReportService.get_weekly_report if kind == "weekly" else ReportService.get_monthly_report
            statements = []
            def capture(_connection, _cursor, statement, _params, _context, _many): statements.append(statement)
            event.listen(w.db.bind.sync_engine, "before_cursor_execute", capture)
            read = await getter(str(w.report.id), w.db)
            assert read["ai_narrative"]["grounding"]["status"] == "current"
            assert not [s for s in statements if s.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]
    asyncio.run(scenario())


@pytest.mark.parametrize("bad", ["missing", "foreign", "null", "number", "currency", "unit_pair", "currency_pair", "forecast", "legacy", "false_fact"])
def test_bad_claims_are_rejected_and_old_ai_manual_text_preserved(monkeypatch, bad):
    async def scenario():
        async with world() as w:
            context = context_for(w); output = valid(context)
            if bad == "missing":
                output["claims"][0]["fact_ids"] = []; output["claims"][0]["measurement_ids"] = []
            elif bad in ("foreign", "null"): output["claims"][0]["fact_ids"] = ["daily_log:other-project#completion" if bad == "foreign" else f"actual_entry:{w.entry.id}#unavailable"]
            elif bad == "number": output["claims"][0]["text"] = "本期净量999m³。"
            elif bad == "currency": output["claims"][1]["text"] = "本期金额¥25。"
            elif bad == "unit_pair": output["claims"][0]["unit"] = "m²"
            elif bad == "currency_pair": output["claims"][1]["currency"] = "CNY"
            elif bad == "forecast": output["claims"][0]["text"] = "计划完成率10%。"
            elif bad == "legacy": output = {"summary": "没有任何引用的旧格式"}
            elif bad == "false_fact": output["claims"][2]["kind"] = "fact"
            old = json.dumps({"summary": "保留的旧AI"}, ensure_ascii=False); w.report.ai_narrative = old; await w.db.flush()
            install(monkeypatch, Provider(output))
            with pytest.raises(AIServiceUnavailable): await ReportService.generate_ai_narrative(str(w.report.id), "weekly", w.db)
            assert w.report.ai_narrative == old and w.report.progress == "人工进展原稿" and w.report.next_week_plan == "人工下周原稿"
    asyncio.run(scenario())


def test_known_net_zero_not_original_quantity_after_reversal():
    async def scenario():
        async with world(reversal=True) as w:
            context = context_for(w)
            assert not [f for f in context["facts"] if f["source_kind"] == "actual_entry" and f["field"] == "quantity"]
            with pytest.raises(AIServiceUnavailable): validate_claims(valid(context), context)
            checked = validate_claims(valid(context, quantity="0", amount="0"), context)
            assert "净量0" in checked["summary"]
    asyncio.run(scenario())


@pytest.mark.parametrize("mutation", ["source", "version", "ledger", "submitted"])
def test_generation_rechecks_concurrent_change_before_writing(monkeypatch, mutation):
    async def scenario():
        async with world() as w:
            old = json.dumps({"summary": "原AI"}, ensure_ascii=False); w.report.ai_narrative = old; await w.db.flush()
            async def change():
                if mutation == "source": await w.db.execute(update(DailyLog).where(DailyLog.id == w.log.id).values(version=2))
                elif mutation == "version": await w.db.execute(update(WeeklyReport).where(WeeklyReport.id == w.report.id).values(version=9, progress="别人新稿"))
                elif mutation == "submitted": await w.db.execute(update(WeeklyReport).where(WeeklyReport.id == w.report.id).values(status=ReportStatus.submitted))
                else:
                    ledger = copy.deepcopy(w.report.ledger_snapshot); ledger.pop("content_sha256"); ledger["new_information"] = "synthetic"
                    ledger["content_sha256"] = content_digest(ledger)
                    await w.db.execute(update(WeeklyReport).where(WeeklyReport.id == w.report.id).values(ledger_snapshot=ledger))
            install(monkeypatch, Provider(valid(context_for(w)), hook=change))
            with pytest.raises(ConflictException): await ReportService.generate_ai_narrative(str(w.report.id), "weekly", w.db)
            assert w.report.ai_narrative == old
            if mutation == "version": assert w.report.progress == "别人新稿"
    asyncio.run(scenario())


def test_changed_sources_and_tampered_references_disable_apply_without_rewriting_history(monkeypatch):
    async def scenario():
        async with world() as w:
            context = context_for(w); install(monkeypatch, Provider(valid(context)))
            result = await ReportService.generate_ai_narrative(str(w.report.id), "weekly", w.db)
            raw = w.report.ai_narrative
            changed = copy.deepcopy(result); changed["claims"][0]["references"][0]["value"] = "999"
            assert evaluate(changed, context, source_verdict="intact")["grounding"]["reference_validation"] == "failed"
            w.log.version += 1; await w.db.flush()
            read = await ReportService.get_weekly_report(str(w.report.id), w.db)
            assert read["ai_narrative"]["grounding"]["status"] == "stale" and not read["ai_narrative"]["grounding"]["can_apply"]
            assert read["ai_narrative"]["grounding"]["source_verdict"] == "changed" and w.report.ai_narrative == raw
            with pytest.raises(ConflictException): await ReportService.generate_ai_narrative(str(w.report.id), "weekly", w.db)
            assert len(AIServiceFactory.create_provider().prompts) == 1
            await ReportService.update_weekly_report(str(w.report.id), WeeklyReportUpdate(progress="人工仍可编辑"), w.db)
            assert w.report.progress == "人工仍可编辑" and w.report.ai_narrative == raw
    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_revision_and_regeneration_keep_old_ai_but_stale(monkeypatch, kind):
    async def scenario():
        async with world(kind) as w:
            install(monkeypatch, Provider(valid(context_for(w))))
            await ReportService.generate_ai_narrative(str(w.report.id), kind, w.db)
            original = json.loads(w.report.ai_narrative); w.report.status = ReportStatus.submitted; await w.db.flush()
            revision = await (ReportService.create_weekly_revision(str(w.report.id), "合成修订检查", w.db) if kind == "weekly" else ReportService.create_monthly_revision(str(w.report.id), "合成修订检查", w.db))
            copied = revision["ai_narrative"]
            assert copied["summary"] == original["summary"] and not copied["grounding"]["can_apply"]
            assert copied["raw_model_output"] == original["raw_model_output"] and revision["progress"] == "人工进展原稿"
            regenerate = await (ReportService.generate_weekly_report(START.isoformat(), None, w.db, project_id=str(w.project.id), regenerate=True, fact_cutoff=CUTOFF)
                if kind == "weekly" else ReportService.generate_monthly_report("2026-09", None, w.db, project_id=str(w.project.id), regenerate=True, fact_cutoff=CUTOFF))
            assert regenerate["ai_narrative"]["summary"] == original["summary"]
            assert regenerate["ai_narrative"]["grounding"]["status"] == "stale" and not regenerate["ai_narrative"]["grounding"]["can_apply"]
    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["unconfigured", "exception", "malformed"])
def test_real_failure_is_sanitized_no_fallback_no_body_leak(monkeypatch, caplog, failure):
    async def scenario():
        async with world() as w:
            marker = "synthetic-secret-do-not-expose"
            if failure == "unconfigured":
                def unavailable(): raise AIServiceUnavailable(marker)
                monkeypatch.setattr(AIServiceFactory, "create_provider", staticmethod(unavailable))
            else: install(monkeypatch, Provider("not-json " + marker if failure == "malformed" else None, error=RuntimeError(marker) if failure == "exception" else None))
            with pytest.raises(AIServiceUnavailable) as exc: await ReportService.generate_ai_narrative(str(w.report.id), "weekly", w.db)
            assert marker not in str(exc.value) and marker not in caplog.text
            assert w.report.ai_narrative is None and w.report.progress == "人工进展原稿"
    asyncio.run(scenario())


def test_legacy_or_corrupt_snapshot_and_context_can_never_apply():
    async def scenario():
        async with world() as w:
            context = context_for(w); narrative = {**validate_claims(valid(context), context), "grounding": grounding(context)}
            assert not evaluate({"summary": "历史AI"}, context, source_verdict="intact")["grounding"]["can_apply"]
            assert not evaluate(narrative, context, source_verdict="intact", correction_affected=True)["grounding"]["can_apply"]
            assert mark_stale(json.dumps(narrative), "新修订") != json.dumps(narrative)
            w.report.ledger_snapshot = None
            with pytest.raises(ValidationException): context_for(w)
            w.report.ledger_snapshot = {"records": [], "content_sha256": "wrong"}
            with pytest.raises(ValidationException): context_for(w)
    asyncio.run(scenario())


def test_normal_correction_rebuilds_new_revision_preserving_old_ai_as_stale(monkeypatch):
    async def scenario():
        async with world() as w:
            for field, value in ReportLedgerService.metrics(w.report.ledger_snapshot).items():
                setattr(w.report, field, value)
            await w.db.flush()
            install(monkeypatch, Provider(valid(context_for(w))))
            await ReportService.generate_ai_narrative(str(w.report.id), "weekly", w.db)
            original_raw = w.report.ai_narrative
            await ReportService.submit_weekly_report(str(w.report.id), w.db)
            correction = await FactLedgerService.correct_actual_entry(w.db, entry_id=str(w.entry.id),
                reason="合成批准实绩更正为8", corrected_by=str(w.pm.id), new_quantity=8)
            created = correction["report_impact"]["created_revisions"]
            assert len(created) == 1
            revised = await ReportService.get_weekly_report(created[0]["new_revision_id"], w.db)
            assert revised["total_quantity"] == 8 and revised["total_output_value"] == 20
            assert revised["revision_number"] == 2 and revised["revision_of_id"] == str(w.report.id)
            assert revised["ai_narrative"]["summary"] == json.loads(original_raw)["summary"]
            assert revised["ai_narrative"]["raw_model_output"] == json.loads(original_raw)["raw_model_output"]
            assert revised["ai_narrative"]["grounding"]["status"] == "stale" and not revised["ai_narrative"]["grounding"]["can_apply"]
            assert revised["next_week_plan"] == "人工下周原稿"
            old = await ReportService.get_weekly_report(str(w.report.id), w.db)
            assert old["total_quantity"] == 10 and old["total_output_value"] == 25
            assert not old["ai_narrative"]["grounding"]["can_apply"] and w.report.ai_narrative == original_raw
    asyncio.run(scenario())


@pytest.mark.parametrize("case", ["missing_price", "mixed_currency"])
def test_partial_amount_or_multiple_currencies_are_never_one_formal_amount(case):
    async def scenario():
        async with world() as w:
            w.db.add(ActualEntry(project_id=w.project.id, work_task_id=w.task.id, source_log_id=w.log.id, source_revision=1,
                quantity=5, unit="m3", unit_price=None if case == "missing_price" else 1,
                currency=None if case == "missing_price" else "NGN", source_kind=SourceKind.synthetic,
                kind=ActualEntryKind.original, occurrence_date=w.log.date, released_at=datetime(2026, 9, 24),
                released_by=w.pm.id, release_key=uuid4().hex))
            await w.db.flush()
            w.report.ledger_snapshot = await ReportLedgerService.capture(w.db, project_id=str(w.project.id), workpoint_id=None,
                start_date=START, as_of=END, fact_cutoff=CUTOFF)
            context = context_for(w)
            if case == "missing_price":
                output = valid(context, quantity="15")
                # The server adds the complete paired scope; the model cannot
                # omit the missing-price caveat by omitting that reference.
                complete = validate_claims(output, context)
                assert "已计价部分" in complete["summary"] and "全范围有1条" in complete["summary"]
                missing = next(f["fact_id"] for f in context["facts"] if f["field"] == "period.entries_without_price")
                output["claims"][1]["fact_ids"].append(missing)
                output["claims"][1]["text"] = "本期合成记录已计价部分金额25USD。"
                with pytest.raises(AIServiceUnavailable): validate_claims(output, context)
            else:
                # Both grouped amounts are available, but cannot be silently combined in one claim.
                amounts = [f for f in context["facts"] if f["field"].startswith("period.amounts.")]
                combined = {"claims": [{"section": "summary", "kind": "fact", "text": "合成金额25USD与5NGN。", "fact_ids": [f["fact_id"] for f in amounts]}]}
                with pytest.raises(AIServiceUnavailable): validate_claims(combined, context)
    asyncio.run(scenario())


@pytest.mark.parametrize("binding", ["report_id", "fact_cutoff", "ledger_sha256"])
def test_grounding_identity_cannot_be_changed_while_reusing_a_good_context_hash(binding):
    async def scenario():
        async with world() as w:
            context = context_for(w); narrative = {**validate_claims(valid(context), context), "grounding": grounding(context)}
            narrative["grounding"][binding] = "not-the-frozen-context"
            assert not evaluate(narrative, context, source_verdict="intact")["grounding"]["can_apply"]
    asyncio.run(scenario())


def test_existing_http_permissions_and_submitted_freeze(monkeypatch):
    async def scenario():
        async with world() as w:
            app = FastAPI(); app.include_router(reports.router, prefix="/api/v1/reports")
            app.add_exception_handler(AppException, app_exception_handler)
            identity = {"user": w.tech}
            async def user(): return identity["user"]
            async def db(): yield w.db
            app.dependency_overrides[get_current_user] = user; app.dependency_overrides[get_db] = db
            install(monkeypatch, Provider(valid(context_for(w))))
            url = f"/api/v1/reports/weekly/{w.report.id}/ai-narrative"
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic") as client:
                assert (await client.post(url)).status_code == 403
                identity["user"] = w.pm
                foreign = WeeklyReport(project_id=w.other.id, week_start=START, week_end=END)
                w.db.add(foreign); await w.db.flush()
                assert (await client.post(f"/api/v1/reports/weekly/{foreign.id}/ai-narrative")).status_code == 403
                response = await client.post(url)
                assert response.status_code == 200 and response.json()["data"]["grounding"]["can_apply"]
                w.report.status = ReportStatus.submitted; await w.db.flush()
                assert (await client.post(url)).status_code == 409
                assert len(AIServiceFactory.create_provider().prompts) == 1
    asyncio.run(scenario())
