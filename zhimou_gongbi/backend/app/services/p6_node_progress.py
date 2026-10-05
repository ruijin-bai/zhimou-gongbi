"""Source event dates versus selected due dates; never a schedule forecast."""
from math import isfinite


def classify_milestone(task):
    row=(task.source_snapshot or {}).get('row') or {}
    if row.get('field_names',[]).count('task_type')>1: return None,None
    kind=(row.get('fields') or {}).get('task_type')
    if kind=='TT_Mile': return True,'start'
    if kind=='TT_FinMile': return True,'finish'
    return (False,None) if kind in {'TT_Task','TT_Rsrc','TT_LOE','TT_WBS'} else (None,None)


def node_progress(plan,task,*,as_of,fact_cutoff,actual_percent=None):
    milestone,kind=classify_milestone(task)
    event='start' if kind=='start' else 'finish'
    end='start' if event=='start' else 'end'
    dates=[(source,getattr(task,source+'_'+end,None)) for source in ['baseline','target','planned']]
    due_source,due=next(((source,day) for source,day in dates if day is not None),(None,None))
    actual=getattr(task,'actual_'+end,None)
    known_at=plan.imported_at or plan.created_at
    result={'version':'p6-node-progress-v1','is_milestone':milestone,'event':event,'state':'unknown',
            'due_source':due_source,'due_date':due.isoformat() if due else None,'actual_date':None,
            'calendar_day_difference':None,'elapsed_calendar_days':None,'completion_basis':None,'data_gaps':[]}
    def unknown(reason): result['data_gaps'].append(reason);return result
    if not known_at or (fact_cutoff and known_at>fact_cutoff): return unknown('plan_not_known_at_cutoff')
    if task.excluded: return unknown('task_excluded')
    if milestone is None: return unknown('source_task_type_unknown')
    source=task.source_snapshot or {}
    if not source.get('sha256') or source.get('sha256')!=plan.sha256: return unknown('source_row_not_verified')
    if actual is not None:
        if actual>as_of: return unknown('actual_event_after_occurrence_cutoff')
        if plan.data_date is not None and actual>plan.data_date: return unknown('actual_event_after_source_data_date')
        result.update(state='completed',actual_date=actual.isoformat(),completion_basis='p6_export_actual_event',
                      calendar_day_difference=(actual-due).days if due else None)
        if due is None: result['data_gaps'].append('selected_due_date_unknown')
        return result
    # Milestones require their sourced event; quantities never invent that date.
    if milestone: return unknown('milestone_actual_event_unknown')
    if not isinstance(actual_percent,(int,float)) or isinstance(actual_percent,bool) or not isfinite(actual_percent) or actual_percent<0:
        return unknown('approved_quantity_completion_unknown')
    result['completion_basis']='approved_quantity_at_cutoffs'
    if actual_percent>=100:
        result['state']='complete_date_unknown';result['data_gaps'].append('actual_event_date_unknown');return result
    if due is None: return unknown('selected_due_date_unknown')
    result['state']='overdue_incomplete' if as_of>due else 'not_due'
    if as_of>due: result['elapsed_calendar_days']=(as_of-due).days
    return result
