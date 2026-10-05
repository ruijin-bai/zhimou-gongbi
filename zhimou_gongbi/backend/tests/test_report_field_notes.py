"""Accepted text and selected image observations are frozen, never released quantities."""
import asyncio
import copy
from datetime import date, datetime, timedelta
from uuid import uuid4
from types import SimpleNamespace

import pytest
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.time_utils import utcnow_naive
from app.ai.factory import AIServiceUnavailable
from app.models import DailyLog, ActualEntry
from app.models.issue import Issue
from app.models.capture_record import CaptureRevision
from app.schemas.image_clue import ImageClueDecisionRequest
from app.services.capture_service import CaptureService
from app.services.capture_clue_service import CaptureClueService
from app.services.report_field_notes_service import capture_field_notes
from app.services.report_service import ReportService
from app.services.report_source_service import ReportSourceService
from app.services.report_narrative_evidence_service import build_context, validate_claims
from app.services.report_ledger_service import content_digest
from app.api.reports import _readonly_report_payload
from tests.test_capture_contract import scenario, input_for, action


def test_unlinked_accepted_notes_and_clues_freeze_without_diary_amount_or_extra_review():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            source = await CaptureService.create(db, input_for(project, [
                {'kind': 'activity_note', 'description': '人员原文：雨后清理，未统计量'},
                {'kind': 'safety_clue', 'description': '坡面线状痕迹，需岗位核对'},
                {'kind': 'quantity_report', 'description': '未关联填筑80方', 'quantity': '80', 'unit': 'm3'}]), author)
            accepted = await CaptureService.act(db, source['id'], action(source), author)
            draft = await CaptureService.create(db, input_for(project, [{'kind': 'activity_note', 'description': '未提交草稿不能进入报告'}]), author)
            report = await ReportService.generate_weekly_report('2026-09-28', None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            notes = report['ledger_snapshot']['field_notes']
            assert len(notes['activity_notes']) == len(notes['pending_text_clues']) == 1
            assert notes['activity_notes'][0]['record_id'] == source['id']
            assert notes['activity_notes'][0]['capture_version'] == accepted['version']
            assert draft['id'] not in str(notes) and '未关联填筑80方' not in str(notes)
            assert report['value_report']['period']['state'] == 'no_records'
            for model in (DailyLog, ActualEntry, Issue):
                assert await db.scalar(select(func.count()).select_from(model)) == 0
            assert (await ReportService.submit_weekly_report(report['id'], db))['status'] == 'submitted'
            assert (await ReportSourceService.verify_integrity(db, report_kind='weekly', report_id=report['id']))['verdict'] == 'intact'
            redacted = _readonly_report_payload(copy.deepcopy(report), viewer)
            assert '人员原文' not in str(redacted) and '坡面线状痕迹' not in str(redacted)
            assert redacted['ledger_snapshot']['field_notes']['counts']['pending_text_clues'] == 1
            assert notes['activity_notes'][0]['text'].startswith('人员原文')  # no mutation of manager payload
    asyncio.run(run())


def test_cutoff_uses_previous_accepted_revision_not_current_human_disposition():
    from app.schemas.capture_record import CaptureClueReject
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            source = await CaptureService.create(db, input_for(project, [{'kind': 'quality_clue', 'description': '接缝痕迹待核'}]), author)
            accepted = await CaptureService.act(db, source['id'], action(source), author)
            cutoff = utcnow_naive()
            old = await ReportService.generate_weekly_report('2026-09-28', None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=cutoff)
            frozen = copy.deepcopy(old['ledger_snapshot'])
            await ReportService.submit_weekly_report(old['id'], db)
            await CaptureClueService.reject(db, accepted['items'][0]['id'],
                CaptureClueReject(expected_record_version=accepted['version'], request_id=uuid4().hex, reason='核对为接缝'), manager)
            earlier, _ = await capture_field_notes(db, project_id=str(project.id), start_date=date(2026, 9, 28),
                as_of=date(2026, 10, 4), fact_cutoff=cutoff)
            assert len(earlier['pending_text_clues']) == 1 and earlier['not_registered_text_clues'] == []
            later, _ = await capture_field_notes(db, project_id=str(project.id), start_date=date(2026, 9, 28),
                as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            assert later['pending_text_clues'] == [] and later['not_registered_text_clues'][0]['disposition']['reason'] == '核对为接缝'
            assert (await ReportService.get_weekly_report(old['id'], db))['ledger_snapshot'] == frozen
            assert (await ReportSourceService.verify_integrity(db, report_kind='weekly', report_id=old['id']))['verdict'] == 'intact'
    asyncio.run(run())


def test_period_workpoint_and_production_synthetic_exclusion():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            source = await CaptureService.create(db, input_for(project, [{'kind': 'activity_note', 'description': '任务部位文字', 'work_task_id': task.id}]), author)
            await CaptureService.act(db, source['id'], action(source), author)
            args = dict(project_id=str(project.id), as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            selected, _ = await capture_field_notes(db, **args, start_date=date(2026, 10, 1), workpoint_id=str(task.workpoint_id))
            assert len(selected['activity_notes']) == 1
            wrong, _ = await capture_field_notes(db, **args, start_date=date(2026, 10, 1), workpoint_id=str(uuid4()))
            assert wrong['activity_notes'] == []
            outside, _ = await capture_field_notes(db, **args, start_date=date(2026, 10, 2))
            assert outside['activity_notes'] == []
            # Explicit test source classification in an isolated fixture, not source fabrication.
            revision = (await db.execute(select(CaptureRevision).where(CaptureRevision.record_id == source['id']).order_by(CaptureRevision.version.desc()))).scalars().first()
            revision.snapshot = {**revision.snapshot, 'source_kind': 'synthetic'}; await db.flush()
            excluded, records = await capture_field_notes(db, **args, start_date=date(2026, 10, 1))
            assert records == [] and excluded['excluded_test_sources']['text_records'] == 1
    asyncio.run(run())


@pytest.mark.parametrize('decision', ['reject', 'confirm'])
def test_image_receipt_day_unknown_capture_time_and_separate_human_decision(monkeypatch, tmp_path, decision):
    from tests.test_image_clue_service import setup, image_for, request
    from app.services.image_clue_service import ImageClueService
    from app.services.ai_run_scheduler import execute
    setup(monkeypatch, tmp_path)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            project.data_environment = 'synthetic'
            image = await image_for(db, project, author, tmp_path)
            original = await ImageClueService.create(db, request(project, image), author)
            await db.commit()
            await execute(original.id, async_sessionmaker(db.bind, expire_on_commit=False))
            await db.refresh(original)
            # Synthetic test clock across UTC/local midnight; photo time remains unknown.
            original.created_at = datetime(2026, 9, 30, 23, 30)
            await db.flush()
            cutoff = utcnow_naive()
            args = dict(project_id=str(project.id), start_date=date(2026, 10, 1), as_of=date(2026, 10, 4))
            notes, records = await capture_field_notes(db, **args, fact_cutoff=cutoff)
            clue = notes['pending_image_clues'][0]
            assert clue['received_date'] == '2026-10-01' and clue['time_verified'] is clue['location_verified'] is False
            assert clue['source_kind'] == 'synthetic' and len(records) == 1
            output = copy.deepcopy(original.output)
            report = await ReportService.generate_weekly_report('2026-09-28', None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=cutoff)
            await ReportService.submit_weekly_report(report['id'], db)
            decision_input = {'reason': '仅为测试线条'} if decision == 'reject' else {'title': '隔离待办观察', 'risk_level': 'low'}
            await ImageClueService.decide(db, str(original.id), 0, ImageClueDecisionRequest(request_id=uuid4().hex,
                decision=decision, **decision_input), manager)
            before, _ = await capture_field_notes(db, **args, fact_cutoff=cutoff)
            after, sources = await capture_field_notes(db, **args, fact_cutoff=utcnow_naive())
            assert len(before['pending_image_clues']) == 1 and after['pending_image_clues'] == []
            if decision == 'reject': assert after['not_registered_image_clues'][0]['reason'] == '仅为测试线条'
            else: assert after['registered_image_clues'][0]['issue_id']
            assert {row.__tablename__ for row in sources} == {'ai_runs', 'image_clue_decisions'}
            assert original.output == output
            assert (await ReportSourceService.verify_integrity(db, report_kind='weekly', report_id=report['id']))['verdict'] == 'intact'
            await ReportService.create_weekly_revision(report['id'], '隔离测试办理后新修订', db)
            revised = await ReportService.generate_weekly_report('2026-09-28', None, db, project_id=str(project.id),
                as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive(), regenerate=True)
            assert revised['id'] != report['id']
            assert any(row['source_kind'] == 'image_clue_decision' for row in revised['ledger_snapshot']['records'])
            assert (await ReportSourceService.verify_integrity(db, report_kind='weekly', report_id=revised['id']))['verdict'] == 'intact'
            assert (await ReportService.submit_weekly_report(revised['id'], db))['status'] == 'submitted'
            project.data_environment = 'production'; await db.flush()
            excluded, sources = await capture_field_notes(db, **args, fact_cutoff=utcnow_naive())
            assert sources == [] and excluded['excluded_test_sources']['image_runs'] == 1
    asyncio.run(run())


@pytest.mark.parametrize('kind', ['weekly', 'monthly'])
def test_notes_export_literal_text_separate_sheet_and_unknown_timezone_does_not_gate(kind):
    import io
    from openpyxl import load_workbook
    from app.services.export_service import ExportService
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, other):
            note = '=HYPERLINK("https://invalid.test", "literal note")'
            capture = await CaptureService.create(db, input_for(project, [{'kind': 'activity_note', 'description': note}]), author)
            await CaptureService.act(db, capture['id'], action(capture), author)
            project.timezone = 'Invalid/Unknown'; await db.flush()
            generate = ReportService.generate_weekly_report if kind == 'weekly' else ReportService.generate_monthly_report
            report = await generate('2026-09-28' if kind == 'weekly' else '2026-10', None, db,
                project_id=str(project.id), as_of=date(2026, 10, 4), fact_cutoff=utcnow_naive())
            assert report['ledger_snapshot']['field_notes']['data_gaps'] == ['image_clue_period_timezone_unknown']
            export = ExportService.export_weekly_report_excel if kind == 'weekly' else ExportService.export_monthly_report_excel
            wb = load_workbook(io.BytesIO(await export(report['id'], db)))
            assert wb['现场文字与线索']['C3'].value == note and wb['现场文字与线索']['C3'].data_type == 's'
            assert 'literal note' not in str(list(wb['产值主报'].values))
            submit = ReportService.submit_weekly_report if kind == 'weekly' else ReportService.submit_monthly_report
            assert (await submit(report['id'], db))['status'] == 'submitted'
    asyncio.run(run())


def test_report_ai_renders_qualification_from_server_not_model_numbers():
    from tests.test_report_upgrade_narrative_facts import report_fixture, resign
    report = report_fixture(physical=False)
    report.ledger_snapshot['field_notes'] = {'version': 'report-field-notes-v1',
        'activity_notes': [{'text': '现场自述80方，尚未审批'}],
        'pending_image_clues': [{'text': '线状痕迹待核', 'source_kind': 'synthetic'}]}
    resign(report)
    context = build_context(report, '2026-W40')
    selected = [row['fact_id'] for row in context['facts'] if 'qualified_text' in row['fact_id']]
    assert len(selected) == 2
    result = validate_claims({'claims': [{'section': 'summary', 'kind': 'fact', 'text': '', 'fact_ids': selected,
        'measurement_ids': []}]}, context)
    assert '已受理人员文字（不是批准工程量）' in result['summary']
    assert '【仿真来源】待核图像观察（未人工确认，不代表安全结论）' in result['summary']
    with pytest.raises(AIServiceUnavailable):
        validate_claims({'claims': [{'section': 'summary', 'kind': 'fact', 'text': '批准完成80方', 'fact_ids': selected,
            'measurement_ids': []}]}, context)
