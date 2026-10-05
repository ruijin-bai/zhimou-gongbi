"""Collect provided paired role observations; never infer field timing from browser tests."""
import argparse
import json
from pathlib import Path
from statistics import median

FIELDS = ['participant_id','role','task_id','version','order','observer_id','instrument',
    'total_seconds','active_seconds','model_wait_seconds','network_wait_seconds',
    'manual_associations','boq_choices','repeated_quantity_inputs','priority_seconds',
    'evidence_seconds','navigations','correct_answers','total_answers']
TASKS = {'field':['known_quantity_no_photo','ambiguous_no_photo'],
    'manager':['progress_gap_and_price_gap','pending_independent_review']}

def template():
    return {'schema':'role-pair-v1','scope':'Exploratory provided observations; no field results collected',
        'protocol':'At least3 field and3 management participants; alternate old/new order; equal task packs; independent observer; no assistance during timing. Record actual times including0, leave unknown null.',
        'task_packs':TASKS,'record_fields':FIELDS,'records':[]}

def analyze(document):
    if document.get('schema') != 'role-pair-v1': raise ValueError('Unsupported observation schema')
    records = document.get('records',[])
    if not isinstance(records,list): raise ValueError('records must be a list')
    groups = {}; results = []
    for row in records:
        role = row.get('role'); version = row.get('version')
        if role not in TASKS or row.get('task_id') not in TASKS[role] or version not in ('old','new'):
            raise ValueError('Unknown role/task/version')
        if not all(isinstance(row.get(k),str) and row[k].strip() for k in ['participant_id','observer_id','instrument','order']):
            raise ValueError('Participant, independent observer, instrument and order required')
        if row['observer_id'] == row['participant_id']: raise ValueError('Observer must be independent')
        needed = ['total_seconds','active_seconds','model_wait_seconds','network_wait_seconds'] + (
            ['manual_associations','boq_choices','repeated_quantity_inputs'] if role == 'field' else
            ['priority_seconds','evidence_seconds','navigations','correct_answers','total_answers'])
        for key in needed:
            value = row.get(key)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not 0 <= value < float('inf'):
                raise ValueError(f'{key} must be an observed finite nonnegative number, unknown is not0')
        for key in ['manual_associations','boq_choices','repeated_quantity_inputs'] if role=='field' else ['navigations','correct_answers','total_answers']:
            if int(row[key]) != row[key]: raise ValueError('Observed action and answer counts must be integers')
        if row['order'] not in ('old_first','new_first'): raise ValueError('Record paired task order')
        if any(row[k] > row['total_seconds'] for k in ['active_seconds','model_wait_seconds','network_wait_seconds']):
            raise ValueError('Component duration exceeds total observation')
        key = (row['participant_id'],role,row['task_id'])
        pair = groups.setdefault(key,{})
        if version in pair: raise ValueError('Duplicate participant/task/version observation')
        pair[version] = row
        if role == 'field': meets = row['total_seconds']<=60 and row['manual_associations']<=1 and row['boq_choices']==row['repeated_quantity_inputs']==0
        else:
            if row['total_answers']<=0 or row['correct_answers']>row['total_answers']: raise ValueError('Invalid independent scoring denominator')
            meets = row['priority_seconds']<=60 and row['evidence_seconds']<=120 and row['navigations']<=2 and row['correct_answers']/row['total_answers']>=.9
        results.append({**row,'new_target_met':meets if version=='new' else None})
    paired = [{'participant_id':key[0],'role':key[1],'task_id':key[2],
        'old_total_seconds':pair.get('old',{}).get('total_seconds'),'new_total_seconds':pair.get('new',{}).get('total_seconds'),
        'provided_total_difference_seconds':pair['old']['total_seconds']-pair['new']['total_seconds'] if 'old' in pair and 'new' in pair else None} for key,pair in groups.items()]
    counts = {role:len({row['participant_id'] for row in records if row['role']==role}) for role in TASKS}
    summaries = {role:{'new_total_median_seconds':median([row['total_seconds'] for row in records if row['role']==role and row['version']=='new']) if any(row['role']==role and row['version']=='new' for row in records) else None,
        'participants':counts[role],'recommended_count_met':counts[role]>=3} for role in TASKS}
    return {'state':'provided_observations' if records else 'not_run','raw_observations':results,'pairs':paired,'summaries':summaries,
        'limits':'Operator-provided measurements only; no invented benefit/accuracy, no independent verification or population inference. Missing pairs produce no time difference.'}

if __name__ == '__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--init',action='store_true'); parser.add_argument('--input'); parser.add_argument('--output',required=True)
    args=parser.parse_args()
    result=template() if args.init else analyze(json.loads(Path(args.input).read_text(encoding='utf-8')))
    target=Path(args.output)
    if target.exists(): raise FileExistsError('Preserve previous observations: choose a new output path')
    target.parent.mkdir(parents=True,exist_ok=True); target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'output':str(target.resolve()),'state':result.get('state','empty task pack')},ensure_ascii=True))
