import asyncio
from datetime import date
import json
import uuid
import pytest
from tests.test_capture_contract import scenario, input_for, action
from app.api.workbench import workbench
from app.core.exceptions import ForbiddenException
from app.models import DailyLog, WeeklyReport
from app.models.issue import Issue, IssueStatus
from app.models.user import UserRole
from app.models.report import ReportStatus
from app.services.capture_service import CaptureService
from app.services.daily_log_service import DailyLogService
from app.services.workbench_service import WorkbenchService
from app.api.reports import list_weekly_reports, get_weekly_report, list_report_sources, check_report_integrity, get_report_correction_impact
from app.services.task_pricing_service import TaskPricingService
from tests.test_task_pricing_contract import price_input


def test_role_scoping_pending_mapping_acceptance_and_optional_photo_no_alert():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            record = await CaptureService.create(db, input_for(project, [{'kind': 'quantity_report', 'description': 'PRIVATE field source', 'quantity': '80', 'unit': 'm3'}]), author)
            accepted = await CaptureService.act(db, record['id'], action(record), author)
            assert accepted['items'][0]['state'] == 'pending_mapping'
            own = await workbench(project.id, date(2026, 10, 4), None, None, db, author)
            assert all(m['state'] == 'ready' for m in own.data['modules'].values())
            assert own.data['modules']['todos']['data']['items'][0]['next_action'] == '后台待关联，现场可继续上报'
            leader = await workbench(project.id, date(2026, 10, 4), None, None, db, viewer)
            assert all(m['state'] == 'ready' for m in leader.data['modules'].values())
            assert 'PRIVATE' not in json.dumps(leader.data, default=str) and leader.data['modules']['todos']['data']['read_only']
            assert not leader.data['modules']['configuration']['data']['available']
            assert leader.data['modules']['summary']['data']['cumulative_value'] == []
            queue = await workbench(project.id, date(2026, 10, 4), None, 'association', db, manager)
            assert queue.data['modules']['association']['data']['items'][0]['description'] == 'PRIVATE field source'
            assert queue.data['modules']['association']['data']['items'][0]['author_id'] == str(author.id)
            with pytest.raises(ForbiddenException):
                await workbench(project.id, date(2026, 10, 4), None, 'association', db, viewer)
            with pytest.raises(ForbiddenException):
                await workbench(wrong.project_id, date(2026, 10, 4), None, None, db, author)
            assert '补图' not in json.dumps(own.data, ensure_ascii=False, default=str)
    asyncio.run(run())


def test_published_internal_value_and_reports_readonly_no_cost_or_payment(monkeypatch):
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            record = await CaptureService.create(db, input_for(project, [{'kind': 'quantity_report', 'description': 'Fill', 'quantity': '80', 'unit': 'm3', 'work_task_id': task.id}]), author)
            accepted = await CaptureService.act(db, record['id'], action(record), author)
            await DailyLogService.approve_daily_log(accepted['items'][0]['daily_log_id'], str(manager.id), db)
            report = WeeklyReport(project_id=project.id, week_start=date(2026, 9, 28), week_end=date(2026, 10, 4), status=ReportStatus.submitted, revision_number=1)
            draft = WeeklyReport(project_id=project.id, week_start=date(2026, 10, 5), week_end=date(2026, 10, 11), status=ReportStatus.draft, revision_number=1)
            db.add_all([report, draft]); await db.flush()
            result = await workbench(project.id, date(2026, 10, 4), None, None, db, viewer)
            assert all(m['state'] == 'ready' for m in result.data['modules'].values())
            value = result.data['modules']['summary']['data']
            assert value['cumulative_value'] == [{'currency': 'USD', 'amount': '800.00', 'known_subtotal': '800.00', 'missing_amount_records': 0}]
            assert value['approved_week_increment'][0]['amount'] == '800.00' and value['value_basis'] == 'approved_internal_value'
            assert 'cost' not in value and 'payment' not in value and value['physical_progress_blocks_value'] is False
            items = result.data['modules']['reports']['data']['items']
            assert len(items) == 1 and items[0]['id'] == str(report.id) and not result.data['modules']['reports']['data']['can_generate']
            listed = await list_weekly_reports(project.id, None, db, viewer)
            assert [r['id'] for r in listed.data] == [str(report.id)]
            assert (await get_weekly_report(str(report.id), db, viewer)).data['id'] == str(report.id)
            for reader in (get_weekly_report,):
                with pytest.raises(ForbiddenException):
                    await reader(str(draft.id), db, viewer)
            for reader in (list_report_sources, check_report_integrity, get_report_correction_impact):
                with pytest.raises(ForbiddenException):
                    await reader('weekly', str(draft.id), db, viewer)
    asyncio.run(run())


def test_module_failure_is_not_zero_and_independent_retry_works(monkeypatch):
    async def fail(*args):
        raise RuntimeError('isolated module outage')
    original = WorkbenchService.progress
    monkeypatch.setattr(WorkbenchService, 'progress', fail)
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            result = await workbench(project.id, date(2026, 10, 4), None, None, db, viewer)
            assert result.data['modules']['progress']['state'] == 'failed' and result.data['modules']['progress']['data'] is None
            assert all(v['state'] == 'ready' for k, v in result.data['modules'].items() if k != 'progress')
            monkeypatch.setattr(WorkbenchService, 'progress', original)
            retried = await workbench(project.id, date(2026, 10, 4), None, 'progress', db, viewer)
            assert set(retried.data['modules']) == {'progress'} and retried.data['modules']['progress']['state'] == 'ready'
    asyncio.run(run())


def test_live_risk_order_and_technician_sees_own_work_only():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            rows = [Issue(project_id=project.id, title='Critical', risk_level='critical', created_by=manager.id, status=IssueStatus.open),
                    Issue(project_id=project.id, title='Own overdue', risk_level='medium', deadline=date(2026, 10, 1), created_by=author.id, owner_id=author.id),
                    Issue(project_id=wrong.project_id, title='FOREIGN issue', created_by=manager.id)]
            db.add_all(rows); await db.flush()
            own = await WorkbenchService.attention(db, project, author, date(2026, 10, 4), None)
            assert len(own['items']) == 1 and own['items'][0]['title'] == 'Own overdue'
            leader = await WorkbenchService.attention(db, project, viewer, date(2026, 10, 4), None)
            assert leader['items'][0]['title'] == 'Critical' and leader['items'][0]['next_action'] == '查看办理记录'
            assert 'FOREIGN' not in json.dumps(leader, default=str)
    asyncio.run(run())


def test_configuration_uses_confirmed_price_and_unknown_targets_do_not_block_value():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            manager.role = UserRole.manager
            task.unit_price = None; task.currency = None; task.target_quantity = None
            await db.flush()
            result = await WorkbenchService.configuration(db, project, manager, date(2026, 10, 4), None)
            assert result['active_task_count'] == 1 and result['gap_task_count'] == 1
            assert any('价格' in gap for gap in result['items'][0]['gaps'])
            await TaskPricingService.create_version(db, task.id, price_input(), str(manager.id))
            current = await WorkbenchService.configuration(db, project, manager, date(2026, 10, 4), None)
            assert not any('价格' in gap or '量价' in gap for gap in current['items'][0]['gaps'])
            assert any('目标量' in gap and '仍可' in gap for gap in current['items'][0]['gaps'])
            assert 'focus_task_id=' in current['items'][0]['href']
            outside = await WorkbenchService.configuration(db, project, manager, date(2026, 12, 4), None)
            assert any('未覆盖发生日期' in gap for gap in outside['items'][0]['gaps'])
    asyncio.run(run())
