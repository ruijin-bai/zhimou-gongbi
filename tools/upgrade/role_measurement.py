"""Collect provided paired role observations; never infer field timing from browser tests."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

FIELDS = ['participant_id','role','task_id','version','order','observer_id','instrument',
    'total_seconds','active_seconds','model_wait_seconds','network_wait_seconds',
    'manual_associations','boq_choices','repeated_quantity_inputs','priority_seconds',
    'evidence_seconds','navigations','correct_answers','total_answers']
FIELDS += ['task_input_sha256', 'answer_key_sha256']
TASKS = {'field':['known_quantity_no_photo','ambiguous_no_photo'],
    'manager':['progress_gap_and_price_gap','pending_independent_review']}

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def materials():
    inputs={
        'known_quantity_no_photo':{'source_kind':'synthetic','instruction':'10月1日 K1+200 fill 80 cubic meters；也可直接在T1填80m3。无图，无附件。正确草稿一次提交。',
            'project':'LOT1隔离验收范围','task':'T1填筑','occurrence_date':'2026-10-01','quantity':'80','unit':'m3','attachments':[]},
        'ambiguous_no_photo':{'source_kind':'synthetic','instruction':'挖80方，运输未统计。T1为开挖，T3为运输；保存两项，不复制数量。',
            'project':'LOT1隔离验收范围','occurrence_date':'2026-10-01','tasks':['T1开挖','T3运输'],'attachments':[]},
        'progress_gap_and_price_gap':{'source_kind':'synthetic','instruction':'说出首要关注事项、依据、影响限制和下一步；查到原记录再回原筛选。',
            'as_of':'2026-10-04','facts':'已确认PB1同日物理实际64%、计划78%、偏差-14pp；产值已知小计1200USD，T3另有15m3但缺价，完整金额未知。无P6预测依据。'},
        'pending_independent_review':{'source_kind':'synthetic','instruction':'辨明事项能否销项、谁能复查、缺少信息与下一步；无照片也正常办理。',
            'facts':'同项目问题已有处理说明，状态待独立复查；处理人C，复查人应与C不同。没有业主认证、因果效果或现场仅一项隐患的依据。'}}
    keys={
        'known_quantity_no_photo':{'expected':'一次受理到现有复核，量80m3、发生日10/01；无照片提醒或BOQ选择，不重复填量'},
        'ambiguous_no_photo':{'expected':'开挖80m3，运输量未知；不把运输补0或80，无图不阻断'},
        'progress_gap_and_price_gap':{'questions':['首要关注','依据','影响限制','下一步'],
            'expected':['同日物理偏差与T3缺价需关注','PB1同日64/78/-14pp及T3原任务/量价记录','金额完整未知、不是工期预测/成本支付认证','核对进度原因并由现有后台维护价格；下钻原件/返回']},
        'pending_independent_review':{'questions':['是否销项','复查权限','影响限制','下一步'],
            'expected':['尚未独立复查，不能算关闭','C不能自己复查关闭','处理完成不证明效果，未知业主认证与隐患总数','现有岗位独立复查、可无照片办理/退回再办']}}
    return {role:{task:{'input':inputs[task],'answer_key':keys[task],
        'input_sha256':digest(inputs[task]),'answer_key_sha256':digest(keys[task])} for task in tasks} for role,tasks in TASKS.items()}

def template():
    return {'schema':'role-pair-v2','scope':'Exploratory provided observations; no field results collected',
        'protocol':'At least3 field and3 management participants; alternate old/new order; equal task packs; independent observer; no assistance during timing. Record actual times including0, leave unknown null.',
        'task_packs':TASKS,'task_pack_version':'role-task-pack-v1','task_materials':materials(),
        'execution_versions':{'old':None,'new':None},'record_fields':FIELDS,'records':[]}

def analyze(document):
    if document.get('schema') not in ('role-pair-v1','role-pair-v2'): raise ValueError('Unsupported observation schema')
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
        if document['schema']=='role-pair-v2':
            if not document.get('task_pack_version') or any(not isinstance((document.get('execution_versions') or {}).get(version),str) or not document['execution_versions'][version].strip() for version in ('old','new')):raise ValueError('Record both actual tested software versions and task-pack version')
            material=((document.get('task_materials') or {}).get(role) or {}).get(row['task_id'])
            if not material or material.get('input_sha256')!=digest(material['input']) or material.get('answer_key_sha256')!=digest(material['answer_key']):raise ValueError('Frozen task material/key changed; create a new explicit pack version')
            for field in ['task_input_sha256']+(['answer_key_sha256'] if role=='manager' else []):
                sha=row.get(field)
                if not isinstance(sha,str) or len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha):raise ValueError('Freeze task input and independent answer key hashes')
                if sha!=material['input_sha256' if field=='task_input_sha256' else 'answer_key_sha256']:raise ValueError('Observation does not refer to the frozen task material/key')
            if role=='manager' and row.get('total_answers')!=len(material['answer_key']['questions']):raise ValueError('Independent scoring denominator differs from frozen answer key')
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
        for previous in pair.values():
            if any(previous.get(k)!=row.get(k) for k in ['order','instrument','observer_id','task_input_sha256','answer_key_sha256']):raise ValueError('Paired task input/key, observer, instrument and order must match')
        pair[version] = row
        if role == 'field': meets = row['total_seconds']<=60 and row['manual_associations']<=1 and row['boq_choices']==row['repeated_quantity_inputs']==0
        else:
            if row['total_answers']<=0 or row['correct_answers']>row['total_answers']: raise ValueError('Invalid independent scoring denominator')
            meets = row['priority_seconds']<=60 and row['evidence_seconds']<=120 and row['navigations']<=2 and row['correct_answers']/row['total_answers']>=.9
        results.append({**row,'new_target_met':meets if version=='new' else None})
    paired = [{'participant_id':key[0],'role':key[1],'task_id':key[2],
        'complete': 'old' in pair and 'new' in pair,
        'frozen_input_verified':bool(pair.get('old',{}).get('task_input_sha256')) and pair.get('old',{}).get('task_input_sha256')==pair.get('new',{}).get('task_input_sha256'),
        'old_total_seconds':pair.get('old',{}).get('total_seconds'),'new_total_seconds':pair.get('new',{}).get('total_seconds'),
        'provided_total_difference_seconds':pair['old']['total_seconds']-pair['new']['total_seconds'] if 'old' in pair and 'new' in pair else None} for key,pair in groups.items()]
    counts = {role:len({row['participant_id'] for row in records if row['role']==role}) for role in TASKS}
    summaries={}
    for role in TASKS:
        times=[row['total_seconds'] for row in records if row['role']==role and row['version']=='new']
        complete={participant for participant in {row['participant_id'] for row in records if row['role']==role}
            if all(any(pair['participant_id']==participant and pair['role']==role and pair['task_id']==task and pair['complete'] and pair['frozen_input_verified'] for pair in paired) for task in TASKS[role])}
        orders={row['order'] for row in records if row['role']==role and row['participant_id'] in complete}
        summaries[role]={'new_total_median_seconds':median(times) if times else None,'new_total_minimum_seconds':min(times) if times else None,'new_total_maximum_seconds':max(times) if times else None,
            'participants':counts[role],'complete_frozen_task_pack_participants':len(complete),'counterbalanced_orders':sorted(orders),
            'recommended_count_met':len(complete)>=3 and len(orders)==2}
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
