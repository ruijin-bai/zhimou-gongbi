"""Sourced milestone events, exact calendar days, and absent-event counterexamples."""
import asyncio
from datetime import date,datetime
from types import SimpleNamespace
import pytest
from app.services.p6_node_progress import node_progress
from app.services.p6_ledger_service import compute
from tests.test_p6_risk_explanations import risk_world

AS_OF=date(2026,10,4);CUTOFF=datetime(2026,10,5)


def world(kind='TT_FinMile',actual=date(2026,10,4)):
    plan=SimpleNamespace(imported_at=datetime(2026,10,4),created_at=datetime(2026,10,4),sha256='a'*64,data_date=AS_OF)
    task=SimpleNamespace(source_snapshot={'sha256':'a'*64,'row':{'field_names':['task_type'],'fields':{'task_type':kind}}},
        baseline_end=date(2026,10,2),target_end=date(2026,10,3),planned_end=date(2026,10,5),actual_end=actual,
        baseline_start=date(2026,10,2),target_start=None,planned_start=None,actual_start=actual,excluded=False)
    return plan,task


@pytest.mark.parametrize('kind,event',[('TT_FinMile','finish'),('TT_Mile','start'),('TT_Task','finish')])
@pytest.mark.parametrize('actual,days',[(date(2026,10,1),-1),(date(2026,10,2),0),(date(2026,10,4),2)])
def test_actual_source_event_calendar_difference_is_signed_exact_and_not_prediction(kind,event,actual,days):
    plan,task=world(kind,actual)
    result=node_progress(plan,task,as_of=AS_OF,fact_cutoff=CUTOFF)
    assert result['state']=='completed' and result['event']==event
    assert result['due_source']=='baseline' and result['due_date']=='2026-10-02'
    assert result['actual_date']==actual.isoformat() and result['calendar_day_difference']==days
    assert result['elapsed_calendar_days'] is None and result['completion_basis']=='p6_export_actual_event'
    assert not any(key in result for key in ['forecast_finish','impact_days','working_days','quantity'])


@pytest.mark.parametrize('percent',[None,0,80,100,120])
def test_milestone_never_invents_completion_or_date_from_quantity(percent):
    plan,task=world(actual=None)
    result=node_progress(plan,task,as_of=AS_OF,fact_cutoff=CUTOFF,actual_percent=percent)
    assert result['state']=='unknown' and result['actual_date'] is None
    assert result['calendar_day_difference'] is None and result['elapsed_calendar_days'] is None
    assert 'milestone_actual_event_unknown' in result['data_gaps']


@pytest.mark.parametrize('percent,state,elapsed',[(None,'unknown',None),(True,'unknown',None),(-1,'unknown',None),
    (float('nan'),'unknown',None),(0,'overdue_incomplete',2),(80,'overdue_incomplete',2),(100,'complete_date_unknown',None)])
def test_quantity_complete_date_unknown_and_elapsed_overdue_are_separate(percent,state,elapsed):
    plan,task=world('TT_Task',None)
    result=node_progress(plan,task,as_of=AS_OF,fact_cutoff=CUTOFF,actual_percent=percent)
    assert result['state']==state and result['elapsed_calendar_days']==elapsed
    assert result['actual_date'] is None and result['calendar_day_difference'] is None


@pytest.mark.parametrize('change,reason',[
    ('late_plan','plan_not_known_at_cutoff'),('future_event','actual_event_after_occurrence_cutoff'),
    ('event_after_source','actual_event_after_source_data_date'),('wrong_sha','source_row_not_verified'),
    ('unknown_type','source_task_type_unknown'),('duplicate_type','source_task_type_unknown'),('excluded','task_excluded')])
def test_source_or_cutoff_gap_never_becomes_zero_days_or_completed(change,reason):
    plan,task=world()
    if change=='late_plan': plan.imported_at=datetime(2026,10,6)
    if change=='future_event': task.actual_end=date(2026,10,6)
    if change=='event_after_source': plan.data_date=date(2026,10,3)
    if change=='wrong_sha': task.source_snapshot['sha256']='b'*64
    if change=='unknown_type': task.source_snapshot['row']['fields']['task_type']='UNKNOWN'
    if change=='duplicate_type': task.source_snapshot['row']['field_names']*=2
    if change=='excluded': task.excluded=True
    result=node_progress(plan,task,as_of=AS_OF,fact_cutoff=CUTOFF,actual_percent=100)
    assert result['state']=='unknown' and result['calendar_day_difference'] is None and result['actual_date'] is None
    assert reason in result['data_gaps']


def test_missing_due_does_not_discard_real_event_or_invent_zero_difference():
    plan,task=world();task.baseline_end=task.target_end=task.planned_end=None
    result=node_progress(plan,task,as_of=AS_OF,fact_cutoff=CUTOFF)
    assert result['state']=='completed' and result['actual_date']=='2026-10-04'
    assert result['due_date'] is None and result['calendar_day_difference'] is None


def test_actual_event_at_dual_cutoffs_same_in_ledger_and_risk_and_reads_do_not_write():
    async def scenario(w):
        w['b'].baseline_end=date(2026,10,2);w['b'].actual_end=AS_OF;w['plan'].data_date=AS_OF
        w['plan'].imported_at=datetime(2026,10,4,18)
        await w['db'].commit();w['statements'].clear()
        out=await w['read'](p6_task_id=w['b'].id,as_of=AS_OF,fact_cutoff=CUTOFF)
        variance=await compute(w['db'],w['project'].id,import_id=w['plan'].id,as_of=AS_OF,fact_cutoff=CUTOFF,cutoff_mode='strict')
        row=next(item for item in variance['items'] if item['p6_task_id']==str(w['b'].id))
        assert out.node_progress.calendar_day_difference==2 and row['node_progress']['calendar_day_difference']==2
        assert out.actual.net_quantity is None and out.authority.forecast_finish is None and out.authority.impact_days is None
        assert row['actual_quantity'] is None and row['forecast_finish'] is None and row['schedule_gap_days'] is None
        earlier=await w['read'](p6_task_id=w['b'].id,as_of=AS_OF,fact_cutoff=datetime(2026,10,4,17))
        assert earlier.node_progress.state=='unknown' and earlier.node_progress.actual_date is None
        assert not any(sql.lstrip().upper().startswith(('INSERT','UPDATE','DELETE')) for sql in w['statements'])
        assert not w['entries']
    asyncio.run(risk_world(scenario,calendar=False))
