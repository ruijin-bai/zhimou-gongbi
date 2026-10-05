"""056 preservation + confirmed Lekki opening; fresh isolated PG55439 only.

No real-project mapping is inferred. The source import has task_links=[]; test
increments use an explicitly isolated fixture task and are never business records.
"""
import asyncio
import hashlib
import io
import json
import os
from datetime import date
from decimal import Decimal
from pathlib import Path
os.environ['HISTORICAL_IMPORT_APPLY_ENABLED'] = 'true'
from upgrade_pg_capture import prepare, old_fixture, DSN, TEST_DB
from alembic import command
from alembic.config import Config
from sqlalchemy import text, select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from openpyxl import load_workbook
from app.models import Project, DailyLog, ActualEntry
from app.models.report import WeeklyReport
from app.models.historical_value import OpeningBalance, OpeningTaskQuantity, HistoricalPeriodValue
from app.schemas.project import ProjectUpdate
from app.schemas.historical_value import HistoryStageInput, HistoryActivateInput
from app.services.project_service import ProjectService
from app.services.historical_value_service import HistoricalValueService, opening_years
from app.services.historical_calendar_service import business_history_view
from app.services.value_workbook_parser import ValueWorkbookParser
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.fact_ledger_service import FactLedgerService
from app.services.report_service import ReportService, _weekly_to_dict
from app.services.export_service import ExportService
from app.services.workbench_service import WorkbenchService

ROOT=Path(__file__).resolve().parents[3]
SOURCE=Path('D:/桌面/CHEC/P00-莱基疏港路★/产值计算/产值计算表更正7.20/产值计算表7.22.xlsx')
OUT=ROOT/'output/upgrade'/('business-week-'+TEST_DB)


async def snapshot():
    engine=create_async_engine(DSN)
    async with engine.connect() as db:
        names=list((await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version' ORDER BY tablename"))).scalars())
        rows={}
        for name in names:
            records=[dict(row) for row in (await db.execute(text(f'SELECT * FROM "{name}"'))).mappings()]
            for row in records:
                if name=='projects': row.pop('weekly_report_end_weekday',None)
            rows[name]=sorted(json.dumps(row,sort_keys=True,default=str) for row in records)
    await engine.dispose();return rows


def cells(content):
    wb=load_workbook(io.BytesIO(content),data_only=True)
    return {name:list(wb[name].values) for name in wb.sheetnames}


async def verify(project_id,actor_id,task_id,preview):
    engine=create_async_engine(DSN); factory=async_sessionmaker(engine,expire_on_commit=False)
    mappings=[{'sheet':sheet['sheet'],'scope_key':sheet['sheet'],'currency':'USD','task_links':[],
        'mismatch_resolution':'use_source_cumulative','resolution_note':'用户确认：差异以原表开累为准，原周金额和原格保留。',
        'business_week_end_weekday':3,
        'business_calendar_note':'用户确认周四结算；原10月2日标签实际截至10月1日，下一周10月2至8日。周标签映射此前最近周四，月年不调整。',
        'confirmed_zero_production_years':[2025] if sheet['sheet']=='LOT2' else [],
        'zero_production_note':'用户确认：仅2025年LOT2没有生产；2026来源记录保留。' if sheet['sheet']=='LOT2' else None} for sheet in preview['sheets']]
    data=HistoryStageInput(request_id='business-week-'+TEST_DB,source_sha256=preview['source_sha256'],scopes=mappings)
    (OUT/'mapping.json').write_text(data.model_dump_json(indent=2),encoding='utf-8')
    async with factory() as db:
        old=list((await db.execute(select(WeeklyReport))).scalars());assert len(old)==1
        old_dict=_weekly_to_dict(old[0]);old_cells=cells(await ExportService.export_weekly_report_excel(str(old[0].id),db))
        await ProjectService.update_project(str(project_id),ProjectUpdate(weekly_report_end_weekday=3),db)
        initial_logs=await db.scalar(select(func.count()).select_from(DailyLog))
        initial_entries=await db.scalar(select(func.count()).select_from(ActualEntry))
        batch=await HistoricalValueService.stage(db,project_id=str(project_id),data=data,preview=preview,actor_id=str(actor_id))
        assert not batch['reconciliation']['activation_blockers'],batch['reconciliation']
        assert all(s['cutoff_date']=='2026-10-01' and s['original_cutoff_date']=='2026-10-02' for s in batch['reconciliation']['scopes'])
        assert (await HistoricalValueService.stage(db,project_id=str(project_id),data=data,preview=preview,actor_id=str(actor_id)))['id']==batch['id']
        await HistoricalValueService.activate(db,batch_id=batch['id'],data=HistoryActivateInput(),actor_id=str(actor_id))
        assert await db.scalar(select(func.count()).select_from(DailyLog))==initial_logs
        assert await db.scalar(select(func.count()).select_from(ActualEntry))==initial_entries
        assert await db.scalar(select(func.count()).select_from(OpeningTaskQuantity))==0
        openings=list((await db.execute(select(OpeningBalance))).scalars())
        assert len(openings)==2 and all(o.cutoff_date==date(2026,10,1) for o in openings)
        assert next(o for o in openings if o.scope_key=='LOT2').year_allocations['2025']=='0.00'
        amount=sum((o.amount for o in openings),Decimal(0))
        assert amount==sum((Decimal(s['opening_preview']['amount']) for s in preview['sheets']),Decimal(0))
        opening_stats=await OpeningStatisticsService.snapshot(db,project_id=str(project_id),as_of=date(2026,10,1))
        assert Decimal(opening_stats['cumulative']['amounts'][0]['amount'])==amount
        raw_periods=list((await db.execute(select(HistoricalPeriodValue).where(HistoricalPeriodValue.kind=='value_summary'))).scalars())
        for mapping in mappings:
            original=next(s for s in preview['sheets'] if s['sheet']==mapping['sheet'])
            effective=business_history_view(original,mapping)
            for source in original['periods']:
                row=next(r for r in raw_periods if r.scope_key==mapping['scope_key'] and r.source['original_period_end']==source['period_end'])
                assert row.source['original_period']==source
                assert row.amount==(Decimal(source['amount']) if source['amount'] is not None else None)
            latest=effective['periods'][-1]
            expected=latest.get('selected_report_amount',latest['amount'])
            full=await OpeningStatisticsService.history_period(db,openings=[o for o in openings if o.scope_key==mapping['scope_key']],start_date=date(2026,9,25),end_date=date(2026,10,1))
            assert full['amounts'][0]['amount']==expected
        overlap=await FactLedgerService.release_actual_entry(db,work_task_id=str(task_id),quantity=500,occurrence_date=date(2026,10,1),released_by=str(actor_id),unit_price=10,currency='USD',source_kind='real_capture')
        post=await FactLedgerService.release_actual_entry(db,work_task_id=str(task_id),quantity=10,occurrence_date=date(2026,10,2),released_by=str(actor_id),unit_price=10,currency='USD',source_kind='real_capture')
        stats=await OpeningStatisticsService.snapshot(db,project_id=str(project_id),as_of=date(2026,10,8))
        assert Decimal(stats['cumulative']['amounts'][0]['amount'])==amount+100
        assert [r['id'] for r in stats['overlap_entries']]==[str(overlap.id)]
        report=await ReportService.generate_weekly_report('2026-10-02',None,db,project_id=str(project_id))
        assert report['period_basis']=='business_week' and report['week_end']=='2026-10-08'
        assert report['value_report']['period']['amounts'][0]['amount']=='100.00'
        assert report['value_report']['previous_period']['amounts'][0]['amount'] is not None
        assert Decimal(report['value_report']['cumulative']['amounts'][0]['amount'])==amount+100
        assert report['physical_progress']['actual_percent'] is None
        report=await ReportService.submit_weekly_report(report['id'],db)
        assert report['status']=='submitted'
        excel=await ExportService.export_weekly_report_excel(report['id'],db)
        pdf=await ExportService.export_weekly_report_pdf(report['id'],db)
        (OUT/'week-20261002-08.xlsx').write_bytes(excel);(OUT/'week-20261002-08.pdf').write_bytes(pdf)
        await FactLedgerService.correct_actual_entry(db,entry_id=str(post.id),corrected_by=str(actor_id),reason='isolated test net correction 10 to8',new_quantity=8,propagate_reports=False)
        after=await OpeningStatisticsService.snapshot(db,project_id=str(project_id),as_of=date(2026,10,8))
        assert Decimal(after['cumulative']['amounts'][0]['amount'])==amount+80
        assert (await db.get(WeeklyReport,report['id'])).ledger_snapshot['value_report']['period']['amounts'][0]['amount']=='100.00'
        assert cells(await ExportService.export_weekly_report_excel(report['id'],db))==cells(excel)
        from app.models.user import User
        summary=await WorkbenchService.summary(db,await db.get(Project,str(project_id)),await db.get(User,str(actor_id)),date(2026,10,8),None)
        assert summary['week_start']=='2026-10-02' and summary['approved_week_increment'][0]['amount']=='80.00'
        month=await ReportService.generate_monthly_report('2026-10',None,db,project_id=str(project_id),as_of=date(2026,10,8))
        assert month['value_report']['period']['amounts'][0]['amount'] is None  # Oct01 belongs to a cross-month whole source week
        assert month['value_report']['period']['historical']['overlapping_periods']
        assert _weekly_to_dict(old[0])==old_dict
        assert cells(await ExportService.export_weekly_report_excel(str(old[0].id),db))==old_cells
        await db.commit()
        result = {'passed':True,'database':TEST_DB,'port':55439,'source_sha256':preview['source_sha256'],
            'reconciliation':batch['reconciliation'],'opening_total':str(amount),'annual_total':opening_stats['annual']['amounts'][0]['amount'],
            'opening_date':'2026-10-01','source_label_date':'2026-10-02','next_week':['2026-10-02','2026-10-08'],
            'historical_period_rows':await db.scalar(select(func.count()).select_from(HistoricalPeriodValue)),
            'value_only_task_links':0,'opening_quantity_rows':0,'diaries_or_approvals_created':False,
            'oct01_excluded':True,'oct02_increment':'100.00','corrected_increment':'80.00',
            'net_cumulative':after['cumulative']['amounts'][0]['amount'],'frozen_week_after_correction':'100.00',
            'cross_month_week_not_apportioned':True,'old_report_and_export_preserved':True,
            'physical_weights_or_photos_required':False,'business_database_modified':False,'test_increments':'isolated fixture only'}
    await engine.dispose()
    return result


if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=False)
    payload=SOURCE.read_bytes();source_hash=hashlib.sha256(payload).hexdigest()
    (OUT/'source-readonly-snapshot.xlsx').write_bytes(payload)
    preview=ValueWorkbookParser.preview(payload,file_name=SOURCE.name)
    assert preview['source_sha256']==source_hash
    (OUT/'preview.json').write_text(json.dumps(preview,ensure_ascii=False,indent=2),encoding='utf-8')
    asyncio.run(prepare());config=Config('alembic.ini');command.upgrade(config,'055_automatic_scans')
    fixture=asyncio.run(old_fixture());before=asyncio.run(snapshot())
    command.upgrade(config,'056_report_calendar');assert asyncio.run(snapshot())==before
    command.downgrade(config,'055_automatic_scans');assert asyncio.run(snapshot())==before
    command.upgrade(config,'056_report_calendar')
    result=asyncio.run(verify(*fixture,preview))
    try: command.downgrade(config,'055_automatic_scans')
    except RuntimeError as error: assert 'Configured report calendars' in str(error)
    else: raise AssertionError('Configured calendar must not be silently dropped')
    async def clear_calendar_for_rollback_guard():
        engine=create_async_engine(DSN)
        async with engine.begin() as db:
            await db.execute(text('UPDATE projects SET weekly_report_end_weekday=NULL'))
        await engine.dispose()
    asyncio.run(clear_calendar_for_rollback_guard())
    try: command.downgrade(config,'055_automatic_scans')
    except RuntimeError as error: assert 'Frozen business-week reports' in str(error)
    else: raise AssertionError('Configured calendar must not be silently dropped')
    result.update(all_old_columns_rows_preserved=True,empty_downgrade='passed',configured_downgrade='refused',
        frozen_report_after_calendar_reset_downgrade='refused',
        source_read_only=True,source_unchanged_during_trial=hashlib.sha256(SOURCE.read_bytes()).hexdigest()==source_hash)
    (OUT/'receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='reconciliation'},ensure_ascii=False))
