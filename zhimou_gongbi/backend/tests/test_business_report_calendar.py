"""Thursday settlement, source labels and overlap prevention on isolated persisted facts."""
import asyncio
import io
import re
import zipfile
from copy import deepcopy
from datetime import date
from decimal import Decimal
import pytest
from sqlalchemy import select, func
from app.config import settings
from app.core.exceptions import ValidationException, ConflictException
from app.models import DailyLog, ActualEntry
from app.models.report import WeeklyReport
from app.models.historical_value import OpeningBalance, HistoricalPeriodValue, OpeningTaskQuantity
from app.schemas.project import ProjectCreate, ProjectUpdate
from app.schemas.historical_value import HistoryStageInput, HistoryActivateInput
from app.services.historical_calendar_service import business_history_view
from app.services.historical_value_service import HistoricalValueService, opening_years, canonical_hash
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.fact_ledger_service import FactLedgerService
from app.services.report_service import ReportService, _weekly_to_dict
from app.services.export_service import ExportService
from app.services.project_service import ProjectService
from app.utils.date_utils import get_report_week_range, get_week_range, require_report_week_start
from tests.test_capture_contract import scenario
from tests.test_report_mainline_ledger import seeded, generate


def xlsx_parts(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        parts={name:archive.read(name) for name in archive.namelist()}
    # XLSX export creation timestamps can differ. Every other XML/style/formula part must match.
    parts['docProps/core.xml']=re.sub(rb'(<dcterms:(?:created|modified)[^>]*>)[^<]+',rb'\1EXPORT-TIME',parts['docProps/core.xml'])
    return parts


@pytest.mark.parametrize('day,start,end', [('2026-10-01','2026-09-25','2026-10-01'),
    ('2026-10-02','2026-10-02','2026-10-08'),('2026-10-08','2026-10-02','2026-10-08'),
    ('2026-10-09','2026-10-09','2026-10-15'),('2027-01-01','2027-01-01','2027-01-07')])
def test_inclusive_thursday_week(day, start, end):
    assert tuple(d.isoformat() for d in get_report_week_range(date.fromisoformat(day), 3)) == (start, end)
    assert get_report_week_range(date.fromisoformat(day)) == get_week_range(date.fromisoformat(day))
    assert require_report_week_start(date.fromisoformat(start), 3).isoformat() == start


@pytest.mark.parametrize('weekday', [-1, 7, True, '3'])
def test_invalid_weekday_rejected(weekday):
    with pytest.raises(ValidationException): get_report_week_range(date(2026,10,2), weekday)
    with pytest.raises(ValueError): ProjectUpdate(weekly_report_end_weekday=weekday)


def source_fixture():
    return {'schema_version':'history-preview-v1','source_sha256':'a'*64,'file_name':'synthetic-calendar.xlsx',
        'parser_version':'test','sheets':[{'sheet':'LOT2','gaps':[], 'items':[], 'row_reconciliation_differences':[],
        'periods':[
            {'granularity':'month','period_start':'2026-08-01','period_end':'2026-08-31','amount':'100.00','raw_amount':'100', 'raw_cumulative_amount':None},
            {'granularity':'week','period_start':'2026-09-01','period_end':'2026-09-04','amount':'10.00','raw_amount':'10','raw_cumulative_amount':'110'},
            {'granularity':'week','period_start':'2026-09-05','period_end':'2026-09-11','amount':'10.00','raw_amount':'10','raw_cumulative_amount':'120'},
            {'granularity':'week','period_start':'2026-09-12','period_end':'2026-09-18','amount':'10.00','raw_amount':'10','raw_cumulative_amount':'125','cumulative_vs_period_cent_delta':'-5'},
            {'granularity':'week','period_start':'2026-09-19','period_end':'2026-09-25','amount':'10.00','raw_amount':'10','raw_cumulative_amount':'135','cumulative_vs_period_cent_delta':'-5'},
            {'granularity':'week','period_start':'2026-09-26','period_end':'2026-10-02','amount':'10.01','raw_amount':'10.005','raw_cumulative_amount':'145.005','cumulative_vs_period_cent_delta':'-5'}],
        'opening_preview':{'cutoff_date':'2026-10-02','amount':'145.01','raw_amount':'145.005','amount_source':{'cell':'CA1'},'quantity_items':[],'known_quantity_items':0}}]}


def mapped(preview):
    return HistoryStageInput(request_id='calendar-once',source_sha256=preview['source_sha256'],scopes=[{
        'sheet':'LOT2','scope_key':'LOT2','currency':'USD','mismatch_resolution':'use_source_cumulative',
        'resolution_note':'User confirmed source cumulative preference', 'business_week_end_weekday':3,
        'business_calendar_note':'Source Oct02 label covers ThuOct01; next week Oct02-08',
        'confirmed_zero_production_years':[2025],'zero_production_note':'User explicitly confirmed no production in 2025'}])


def test_source_business_dates_originals_precision_and_annual_zero():
    source = source_fixture()['sheets'][0]; before = deepcopy(source)
    mapping = mapped(source_fixture()).scopes[0].model_dump(mode='json')
    view = business_history_view(source,mapping)
    assert source == before
    assert view['opening_preview']['cutoff_date']=='2026-10-01'
    assert view['opening_preview']['original_cutoff_date']=='2026-10-02'
    assert view['periods'][0]['period_end']=='2026-08-31'
    assert [(p['period_start'],p['period_end']) for p in view['periods'][1:]] == [
        ('2026-09-01','2026-09-03'),('2026-09-04','2026-09-10'),('2026-09-11','2026-09-17'),
        ('2026-09-18','2026-09-24'),('2026-09-25','2026-10-01')]
    assert view['periods'][3]['amount']=='10.00' and view['periods'][3]['selected_report_amount']=='5.00'
    assert view['periods'][-1]['selected_report_amount']=='10.01'  # round raw difference once
    years,complete = opening_years(view,prefer_cumulative=True,confirmed_zero_years=[2025])
    assert complete and years=={'2025':'0.00','2026':'145.01'}
    mapping['confirmed_zero_production_years']=[2026]
    with pytest.raises(ValidationException): business_history_view(source,mapping)
    bad=deepcopy(source);bad['periods'][1]['period_end']='2026-09-01'
    with pytest.raises(ValidationException): business_history_view(bad,mapping)


def test_stage_activate_and_net_increment_boundary_with_value_only_history(monkeypatch):
    monkeypatch.setattr(settings,'HISTORICAL_IMPORT_APPLY_ENABLED',True)
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,wrong):
            project.weekly_report_end_weekday=3; await db.flush()
            preview=source_fixture(); data=mapped(preview)
            stage=await HistoricalValueService.stage(db,project_id=str(project.id),data=data,preview=preview,actor_id=str(manager.id))
            assert stage['reconciliation']['scopes'][0]['cutoff_date']=='2026-10-01'
            assert (await HistoricalValueService.stage(db,project_id=str(project.id),data=data,preview=preview,actor_id=str(manager.id)))['id']==stage['id']
            project.weekly_report_end_weekday=None;await db.flush()
            with pytest.raises(ConflictException):
                await HistoricalValueService.activate(db,batch_id=stage['id'],data=HistoryActivateInput(),actor_id=str(manager.id))
            project.weekly_report_end_weekday=3;await db.flush()
            await HistoricalValueService.activate(db,batch_id=stage['id'],data=HistoryActivateInput(),actor_id=str(manager.id))
            assert await db.scalar(select(func.count()).select_from(OpeningTaskQuantity))==0
            assert await db.scalar(select(func.count()).select_from(DailyLog))==0
            assert await db.scalar(select(func.count()).select_from(ActualEntry))==0
            old=await FactLedgerService.release_actual_entry(db,work_task_id=str(task.id),quantity=500,occurrence_date=date(2026,10,1),released_by=str(manager.id),unit_price=10,currency='USD',source_kind='real_capture')
            new=await FactLedgerService.release_actual_entry(db,work_task_id=str(task.id),quantity=10,occurrence_date=date(2026,10,2),released_by=str(manager.id),unit_price=10,currency='USD',source_kind='real_capture')
            stats=await OpeningStatisticsService.snapshot(db,project_id=str(project.id),as_of=date(2026,10,8))
            assert stats['cumulative']['amounts'][0]['amount']=='245.01'
            assert stats['annual']['amounts'][0]['amount']=='245.01'
            assert [r['id'] for r in stats['overlap_entries']]==[str(old.id)]
            openings=list((await db.execute(select(OpeningBalance))).scalars())
            historic=await OpeningStatisticsService.history_period(db,openings=openings,start_date=date(2026,9,11),end_date=date(2026,9,17))
            assert historic['amounts'][0]['amount']=='5.00'
            cross=await OpeningStatisticsService.history_period(db,openings=openings,start_date=date(2026,10,1),end_date=date(2026,10,1))
            assert cross['amounts'][0]['amount'] is None and cross['overlapping_periods']
            await FactLedgerService.correct_actual_entry(db,entry_id=str(new.id),corrected_by=str(manager.id),reason='isolated correction',new_quantity=8,propagate_reports=False)
            stats=await OpeningStatisticsService.snapshot(db,project_id=str(project.id),as_of=date(2026,10,8))
            assert stats['cumulative']['amounts'][0]['amount']=='225.01'
            annual=await OpeningStatisticsService.snapshot(db,project_id=str(project.id),as_of=date(2026,10,8),year=2025)
            assert annual['annual']['amounts'][0]['amount']=='0.00'
            openings[0].allocation_complete=False;await db.flush()
            confirmed=await OpeningStatisticsService.snapshot(db,project_id=str(project.id),as_of=date(2026,10,8),year=2025)
            unknown=await OpeningStatisticsService.snapshot(db,project_id=str(project.id),as_of=date(2026,10,8),year=2026)
            assert confirmed['annual']['amounts'][0]['amount']=='0.00'
            assert unknown['annual']['amounts'][0]['amount'] is None
            stored=list((await db.execute(select(HistoricalPeriodValue).order_by(HistoricalPeriodValue.period_end))).scalars())
            assert stored[-1].period_end==date(2026,10,1) and stored[-1].source['original_period']['period_end']=='2026-10-02'
            assert stored[-1].amount==Decimal('10.01')
    asyncio.run(run())


def test_old_mapping_canonical_hash_retry_and_unconfigured_calendar_rejected():
    async def run():
        async with scenario() as (db,project,author,manager,viewer,task,wrong):
            preview=source_fixture()
            old_mapping={'source_sha256':preview['source_sha256'],'scopes':[{'sheet':'LOT2','scope_key':'LOT2',
                'currency':'USD','task_links':[],'mismatch_resolution':'pending','resolution_note':None}]}
            data=HistoryStageInput(request_id='old-calendar-retry',**old_mapping)
            row=await HistoricalValueService.stage(db,project_id=str(project.id),data=data,preview=preview,actor_id=str(manager.id))
            assert row['mapping_sha256']==canonical_hash(old_mapping)
            assert (await HistoricalValueService.stage(db,project_id=str(project.id),data=data,preview=preview,actor_id=str(manager.id)))['id']==row['id']
            with pytest.raises(ValidationException,match='配置一致'):
                await HistoricalValueService.stage(db,project_id=str(project.id),data=mapped(preview),preview=preview,actor_id=str(manager.id))
            assert row['reconciliation']['scopes'][0]['business_periods'][-1]['report_amount'] is None
    asyncio.run(run())


@pytest.mark.parametrize('changes', [
    {'business_calendar_note':None}, {'zero_production_note':''}, {'confirmed_zero_production_years':[2025,2025]},
    {'business_week_end_weekday':7}, {'confirmed_zero_production_years':[True]},
])
def test_human_mapping_note_and_year_contract(changes):
    data=mapped(source_fixture()).model_dump(mode='json');data['scopes'][0].update(changes)
    with pytest.raises(ValueError): HistoryStageInput.model_validate(data)


def test_reporting_calendar_frozen_legacy_exports_and_project_update(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db,context):
            old=await generate(db,context)
            before=await ExportService.export_weekly_report_excel(old['id'],db)
            project=context['project']; project_id=str(project.id)
            from app.models.project import ProjectStatus
            project.status=ProjectStatus.active
            await ProjectService.update_project(project_id,ProjectUpdate(weekly_report_end_weekday=3),db)
            weekly=await ReportService.generate_weekly_report('2026-10-02',None,db,project_id=project_id)
            assert (weekly['week_start'],weekly['week_end'],weekly['period_basis'])==('2026-10-02','2026-10-08','business_week')
            assert weekly['reporting_calendar']['weekly_report_end_weekday']==3
            with pytest.raises(ValidationException) as error:
                await ReportService.generate_weekly_report('2026-10-01',None,db,project_id=project_id,regenerate=True)
            assert error.value.data['canonical_week_start']=='2026-09-25'
            assert await db.get(WeeklyReport,weekly['id']) is not None
            project.weekly_report_end_weekday=None;await db.flush()
            frozen=_weekly_to_dict(await db.get(WeeklyReport,weekly['id']))
            assert frozen['period_basis']=='business_week' and frozen['canonical_week_start']=='2026-10-02'
            assert _weekly_to_dict(await db.get(WeeklyReport,old['id']))['period_basis']=='iso_week'
            assert xlsx_parts(await ExportService.export_weekly_report_excel(old['id'],db))==xlsx_parts(before)
            assert (await ExportService.export_weekly_report_pdf(weekly['id'],db)).startswith(b'%PDF')
    asyncio.run(run())


def test_bulk_business_week_includes_both_overlapping_iso_plan_weeks_without_splitting(tmp_path):
    async def run():
        async with seeded(tmp_path) as (db,context):
            from app.models.workpoint import Workpoint
            from app.models.production_plan import WeeklyPlanTask
            project=context['project'];project.weekly_report_end_weekday=3
            points=[Workpoint(project_id=project.id,name='ISO planning '+str(i)) for i in range(3)]
            db.add_all(points);await db.flush()
            plans=[WeeklyPlanTask(project_id=project.id,workpoint_id=point.id,week_start=day,name='Preserved ISO plan',
                target_quantity=20,quantity_unit='m3',unit_price=7,target_output_value=140)
                for point,day in zip(points,[date(2026,9,28),date(2026,10,5),date(2026,10,12)])]
            db.add_all(plans);await db.flush()
            original=[(p.id,p.week_start,p.target_quantity,p.unit_price,p.target_output_value) for p in plans]
            reports=await ReportService.generate_all_weekly('2026-10-02',str(project.id),db)
            assert {r['workpoint_id'] for r in reports}=={str(p.id) for p in points[:2]}
            assert all(r['week_start']=='2026-10-02' and r['week_end']=='2026-10-08' for r in reports)
            assert [(p.id,p.week_start,p.target_quantity,p.unit_price,p.target_output_value) for p in plans]==original
            assert all(r['value_report']['period']['amounts']==[] for r in reports)  # planned140 is never actual value
    asyncio.run(run())
