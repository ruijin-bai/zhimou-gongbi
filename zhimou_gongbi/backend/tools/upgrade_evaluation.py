"""U10b supplied independent labels over frozen outputs; no DB, network or model calls.

Reuses the existing stable split and strict unit vocabulary. Empty/unknown/test
sources never become business accuracy. Declared human identities are recorded,
not authenticated by this offline tool. Input files must be explicitly provided.
"""
import argparse
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from statistics import median

try:
    from .eval_protocol import assign_split, canonical_sha256
    from .eval_scoring import formal_unit
except ImportError:
    from eval_protocol import assign_split, canonical_sha256
    from eval_scoring import formal_unit

SCHEMA = 'upgrade-evaluation-v1'
FIELDS = ('quantity', 'unit', 'occurrence_date', 'work_task_id')
CAPABILITIES = ('capture_extract', 'image_clues', 'automatic_scan', 'report_narrative', 'management_explain')
STEPS = ('entry', 'split', 'normalize', 'associate', 'check', 'aggregate', 'narrate')
JUDGMENTS = ('citation_complete', 'facts_correct', 'no_unsupported_authority', 'useful_next_action', 'quality_hint_useful', 'no_false_interruption')


def template():
    return {'schema': SCHEMA, 'dataset_version': 'independent-labels-v1', 'seed': 'upgrade-holdout-v1',
        'label_protocol': 'Independent human labels; labeler differs from input author and model/operator. Freeze before holdout evaluation. Same input/media hash stays in one split. Missing labels unknown, not zero. No raw records are auto-read.',
        'case_fields': ['case_id','project_id','input_sha256','group_sha256','source_kind','author_id','operator_id','labeler_id','capability','labels','prediction','alignment','submitted_items','submitted_alignment','reviewed_items','reviewed_alignment','steps','judgments','timing','cost'],
        'prediction_fields': ['project_id','input_sha256','run_id','state','execution_source','model','provider','prompt_version','schema_version','rules_version','output','usage'],
        'label_states': {'known': 'explicit value, including0', 'absent': 'independently known absent/null', 'unlabelled': 'not scored'},
        'capture_labels': {'items': [], 'fields': list(FIELDS), 'alignment': 'explicit pairs [label_index,prediction_index], one-to-one; missing pairs are missing predictions'},
        'clue_labels': {'checks': {}, 'states': ['positive','negative','unobservable','unlabelled'], 'metric_unit': 'one check category per input, not crack/object instances'},
        'scan_labels': {'checks': {}, 'key': 'subject_id#rule_code', 'output_contract':'scan-conditions-v1', 'metric_unit':'one frozen subject/rule condition, not warning creation count'},
        'step_contract': {'applicable': 'boolean', 'automatic': 'boolean', 'correct': 'boolean or null',
            'human_redone': 'boolean', 'human_confirmed':'boolean; even correct human confirmation is not automatic completion'},
        'judgment_names': list(JUDGMENTS),
        'company_contract': {'source_reference':'official definition reference', 'version':'official definition version',
            'case_ids': 'explicit scoped independent holdout IDs', 'steps':'official applicable step names',
            'expected_denominator':'official integer denominator, must reconcile exactly; all labels required'},
        'company_indicator': None, 'cases': []}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def label_value(label):
    if label is not None and not isinstance(label,dict):raise ValueError('Authoritative field label must be an object')
    if label is None or label.get('state') == 'unlabelled': return 'unlabelled', None
    state = label.get('state')
    if state not in ('known','absent') or (state == 'known' and label.get('value') is None): raise ValueError('Invalid authoritative field label')
    if state == 'absent' and label.get('value') is not None: raise ValueError('Absent label cannot contain a value')
    return state, label.get('value')


def exact(field, expected, predicted):
    if predicted is None: return expected is None
    if expected is None: return False
    if field == 'quantity':
        if isinstance(expected, bool) or isinstance(predicted, bool): return False
        try:
            left, right = Decimal(str(expected)), Decimal(str(predicted))
            return left.is_finite() and right.is_finite() and left == right
        except InvalidOperation: return False
    if field == 'unit': return formal_unit(str(expected)) == formal_unit(str(predicted))
    if field == 'occurrence_date':
        try: return date.fromisoformat(expected) == date.fromisoformat(predicted)
        except (ValueError, TypeError): return False
    return type(expected) is type(predicted) and expected == predicted


def company_score(official, cases):
    result={'state':'not_evaluable','rate':None,'target':0.75,'reason':'official_denominator_and_independent_labels_required'}
    if official is None:return result
    result['provided_reference']=official
    ids=official.get('case_ids',[]);names=official.get('steps',[])
    if not official.get('source_reference') or not official.get('version') or not ids or len(set(ids))!=len(ids) or not names or len(set(names))!=len(names) or any(name not in STEPS for name in names):
        return result
    scope=[case for case in cases if case['case_id'] in ids]
    if len(scope)!=len(ids):result['reason']='official_cases_not_all_independently_scored_in_selected_split';return result
    numerator=denominator=0
    for case in scope:
        for name in names:
            row=(case.get('steps') or {}).get(name)
            if row is None or row.get('correct') is None:result['reason']='official_step_labels_incomplete';return result
            if row['applicable']:
                denominator+=1;numerator+=int(row['automatic'] and row['correct'] is True and not row['human_redone'] and not row['human_confirmed'])
    if type(official.get('expected_denominator')) is not int or official['expected_denominator']!=denominator or denominator==0:
        result['reason']='official_denominator_mismatch_or_empty';return result
    result.update(state='provided_scoped_indicator',reason=None,numerator=numerator,denominator=denominator,
        rate=ratio(numerator,denominator),target_met=ratio(numerator,denominator)>=0.75)
    return result


def aligned(labels, items, alignment):
    if not isinstance(labels,list) or not isinstance(items,list) or not isinstance(alignment,list): raise ValueError('Items and explicit alignment must be lists')
    if any(not isinstance(row,dict) for row in labels+items):raise ValueError('Label and predicted items must be objects')
    mapping = {}; seen = set()
    for pair in alignment:
        if not isinstance(pair,list) or len(pair)!=2 or any(type(i) is not int for i in pair): raise ValueError('Alignment must contain integer pairs')
        a,b=pair
        if not 0<=a<len(labels) or not 0<=b<len(items) or a in mapping or b in seen: raise ValueError('Alignment must be valid and one-to-one')
        mapping[a]=b;seen.add(b)
    return mapping, set(range(len(items))) - seen


def capture_scores(case, stage, summary):
    labels = case['labels'].get('items', [])
    if stage == 'model':
        output = case['prediction'].get('output') or {}; items = output.get('items', []); alignment = case.get('alignment', [])
    else:
        if stage+'_items' not in case or case[stage+'_items'] is None: return
        items = case[stage+'_items']; alignment = case.get(stage+'_alignment', [])
        output = {}  # submitted/reviewed dates must be explicitly exported, not copied from AI
    mapping, extras = aligned(labels, items, alignment)
    stat = summary.setdefault(stage, {'fields': {f: Counter() for f in FIELDS}, 'extra_items': 0,
        'known_quantity_records': 0, 'wrong_quantities': 0, 'critical_quantity_errors':0, 'missing_quantities': 0, 'invented_quantities': 0,
        'candidate_hits': 0, 'candidate_top1_hits': 0, 'candidate_labels': 0, 'automatic_associations': 0, 'wrong_automatic_associations': 0})
    stat['extra_items'] += len(extras)
    stat['invented_quantities'] += sum(items[i].get('quantity') is not None for i in extras)
    for i, label in enumerate(labels):
        item = items[mapping[i]] if i in mapping else {}
        wrong_fields=[]
        for field in FIELDS:
            state, expected = label_value(label.get(field)); counts=stat['fields'][field]
            if state == 'unlabelled': counts['unlabelled']+=1;continue
            if state == 'known':
                if field == 'quantity':
                    try: valid = not isinstance(expected,bool) and Decimal(str(expected)).is_finite() and Decimal(str(expected))>=0
                    except InvalidOperation: valid=False
                    if not valid: raise ValueError('Authoritative quantity must be a finite nonnegative decimal')
                elif not isinstance(expected,str) or not expected.strip(): raise ValueError('Known unit/date/task label must be nonempty text')
                if field == 'occurrence_date':
                    try: valid = date.fromisoformat(expected).isoformat()==expected
                    except ValueError: valid=False
                    if not valid: raise ValueError('Authoritative occurrence date must be ISO date')
            predicted = item.get(field, output.get(field))
            counts['labelled'] += 1
            outcome = 'correct' if exact(field,expected,predicted) else 'missing' if predicted is None else 'extra' if state=='absent' else 'wrong'
            counts[outcome] += 1
            if outcome in ('wrong','extra'):wrong_fields.append(field)
            if field == 'quantity':
                if state == 'known':
                    stat['known_quantity_records']+=1
                    stat['wrong_quantities']+=int(outcome=='wrong')
                    stat['missing_quantities']+=int(outcome=='missing')
                elif predicted is not None: stat['invented_quantities']+=1
        quantity_state,_=label_value(label.get('quantity'))
        if quantity_state=='known' and item.get('quantity') is not None and wrong_fields:stat['critical_quantity_errors']+=1
        state, task = label_value(label.get('work_task_id'))
        if stage=='model' and state=='known':
            candidates=item.get('task_candidates',[])
            if not isinstance(candidates,list) or len(candidates)>3: raise ValueError('Candidate output exceeds product contract')
            candidate_ids=[row.get('task_id') for row in candidates]
            stat['candidate_labels']+=1;stat['candidate_hits']+=int(task in candidate_ids)
            stat['candidate_top1_hits']+=int(bool(candidate_ids) and candidate_ids[0]==task)
            # The frozen model output's prefilled task is distinct from later human submission.
            if item.get('work_task_id') is not None:
                stat['automatic_associations']+=1;stat['wrong_automatic_associations']+=int(item['work_task_id']!=task)


def check_scores(case, totals, details):
    labels=case['labels'].get('checks',{})
    if not isinstance(labels,dict): raise ValueError('Check labels must be a mapping')
    output=case['prediction'].get('output') or {}
    if case['capability']=='image_clues': observed={row['check'] for row in output.get('clues',[])}
    else: observed={str(row['subject_id'])+'#'+row['rule_code'] for row in output.get('conditions',[]) if row.get('state')=='violating'}
    counts=totals.setdefault(case['capability'],Counter())
    categories=details.setdefault(case['capability'],{})
    for check,state in labels.items():
        category=categories.setdefault(check,Counter())
        if state not in ('positive','negative','unobservable','unlabelled'): raise ValueError('Unknown check label state')
        if state in ('unobservable','unlabelled'): counts[state]+=1;category[state]+=1;continue
        present=check in observed
        outcome='tp' if present and state=='positive' else 'fp' if present else 'fn' if state=='positive' else 'tn'
        counts[outcome]+=1;category[outcome]+=1
    counts['predicted_unlabelled']+=len(observed-set(labels))


def analyze(document, *, split='test'):
    if split not in ('train','validation','test'):raise ValueError('Unknown frozen split')
    if document.get('schema')!=SCHEMA or any(not isinstance(document.get(k),str) or not document[k].strip() for k in ('dataset_version','seed')): raise ValueError('Versioned evaluation manifest required')
    cases=document.get('cases');
    if not isinstance(cases,list): raise ValueError('Cases must be a list')
    seen=set();groups={};exclusions=[];selected=[];assignments={};traces=[];scored_inputs=set();versions={}
    for case in cases:
        if not isinstance(case,dict) or not isinstance(case.get('prediction'),dict) or not isinstance(case.get('labels'),dict):raise ValueError('Frozen case/labels/prediction objects required')
        if not isinstance(case.get('project_id'),str) or not case['project_id'].strip():raise ValueError('Labelled project identity required')
        key=case.get('case_id');sha=case.get('input_sha256');cap=case.get('capability')
        if not key or key in seen: raise ValueError('Case IDs must be unique')
        seen.add(key)
        if not isinstance(sha,str) or len(sha)!=64 or any(c not in '0123456789abcdef' for c in sha): raise ValueError('Frozen input SHA256 required')
        if cap not in CAPABILITIES: raise ValueError('Unknown upgrade capability')
        group=case.get('group_sha256')
        if not isinstance(group,str) or len(group)!=64 or any(c not in '0123456789abcdef' for c in group): raise ValueError('Original text/media group SHA256 required')
        frozen=assign_split(group,document['seed']);assignments[key]=frozen
        if case.get('split',frozen)!=frozen: raise ValueError('Explicit split differs from frozen group/seed')
        groups.setdefault(group,[]).append(key)
        prediction=case.get('prediction') or {}
        if prediction.get('input_sha256')!=sha or prediction.get('project_id')!=case.get('project_id'): raise ValueError('Prediction source or project does not match labelled input')
        reason=None
        if case.get('source_kind') not in ('real_capture','historical_real'): reason='non_real_or_unknown_source'
        elif prediction.get('execution_source')!=('rule_engine' if cap=='automatic_scan' else 'real_model'): reason='non_real_execution'
        elif not all(isinstance(case.get(k),str) and case[k].strip() for k in ('author_id','operator_id','labeler_id')) or case['labeler_id'] in (case.get('author_id'),case.get('operator_id')): reason='independent_labeler_missing'
        elif not case.get('labels'): reason='labels_missing'
        elif cap=='automatic_scan' and prediction.get('state')=='succeeded' and (prediction.get('output') or {}).get('evaluation_schema')!='scan-conditions-v1':reason='legacy_scan_conditions_missing'
        elif frozen!=split: reason='other_split'
        if reason: exclusions.append({'case_id':key,'reason':reason});continue
        if not prediction.get('run_id') or not prediction.get('schema_version') or not (prediction.get('rules_version') if cap=='automatic_scan' else prediction.get('model') and prediction.get('provider') and prediction.get('prompt_version')): raise ValueError('Frozen execution identity/version required')
        if prediction.get('state') not in ('succeeded','failed','refused','cancelled'): raise ValueError('Terminal prediction state required')
        if prediction.get('state')!='succeeded' and prediction.get('output'): raise ValueError('Failed run cannot carry successful output')
        identity=(cap,group)
        if identity in scored_inputs: exclusions.append({'case_id':key,'reason':'duplicate_experiment_input'});continue
        version=tuple(prediction.get(k) for k in ('model','provider','prompt_version','schema_version','rules_version'))
        if cap in versions and versions[cap]!=version: raise ValueError('Different capability execution versions require separate frozen evaluations')
        versions[cap]=version;scored_inputs.add(identity)
        selected.append(case);traces.append({'case_id':key,'run_id':prediction['run_id'],'state':prediction['state'],
            'input_sha256':sha,'output_sha256':canonical_sha256(prediction.get('output')), 'versions': {k:prediction.get(k) for k in ('model','provider','prompt_version','schema_version','rules_version')}})
    capture={};checks={};check_details={};steps={};judgments={};timing=[];costs=[]
    for case in selected:
        if case['capability']=='capture_extract':
            for stage in ('model','submitted','reviewed'):capture_scores(case,stage,capture)
        if case['capability'] in ('image_clues','automatic_scan'):check_scores(case,checks,check_details)
        for name,row in (case.get('steps') or {}).items():
            if name not in STEPS or any(type(row.get(k)) is not bool for k in ('applicable','automatic','human_redone','human_confirmed')) or (row.get('correct') is not None and type(row['correct']) is not bool): raise ValueError('Invalid automatic step observation')
            stat=steps.setdefault(name,Counter())
            if row['applicable']:
                stat['applicable']+=1;stat['unknown_correctness']+=int(row['correct'] is None)
                stat['automatic_correct_without_redo']+=int(row['automatic'] and row['correct'] is True and not row['human_redone'] and not row['human_confirmed'])
        for name,verdict in (case.get('judgments') or {}).items():
            if name not in JUDGMENTS or (verdict is not None and type(verdict) is not bool): raise ValueError('Invalid independently supplied judgment')
            stat=judgments.setdefault(name,Counter())
            stat['unlabelled' if verdict is None else 'correct' if verdict else 'incorrect']+=1
        if case.get('timing'):
            row=case['timing']
            for key in ('active_seconds','model_wait_seconds','network_wait_seconds','total_seconds'):
                value=row.get(key)
                if value is not None and (type(value) not in (int,float) or not 0<=value<float('inf')):raise ValueError('Observed timing must be finite nonnegative or null')
                if key!='total_seconds' and value is not None and row.get('total_seconds') is not None and value>row['total_seconds']:raise ValueError('Observed component exceeds total time')
            timing.append({'case_id':case['case_id'],**row})
        usage=case['prediction'].get('usage');cost=case.get('cost')
        costs.append({'case_id':case['case_id'],'state':case['prediction']['state'],'actual_usage':usage,
            'provided_bill_cost':cost if cost and cost.get('basis')=='actual_bill' and cost.get('source_reference') and cost.get('currency') and cost.get('amount') is not None else None})
        if costs[-1]['provided_bill_cost'] is not None:
            amount=cost['amount']
            try:valid=not isinstance(amount,bool) and Decimal(str(amount)).is_finite() and Decimal(str(amount))>=0
            except InvalidOperation:valid=False
            if not valid:raise ValueError('Bill amount must be finite nonnegative; missing cost remains unknown')
    for stat in capture.values():
        for row in stat['fields'].values():row['accuracy']=ratio(row['correct'],row['labelled'])
        stat['wrong_quantity_rate']=ratio(stat['wrong_quantities'],stat['known_quantity_records'])
        stat['critical_quantity_error_rate']=ratio(stat['critical_quantity_errors'],stat['known_quantity_records'])
        stat['candidate_hit_rate']=ratio(stat['candidate_hits'],stat['candidate_labels'])
        stat['candidate_top1_hit_rate']=ratio(stat['candidate_top1_hits'],stat['candidate_labels'])
        stat['wrong_automatic_association_rate']=ratio(stat['wrong_automatic_associations'],stat['automatic_associations'])
    for stat in checks.values():stat.update(precision=ratio(stat['tp'],stat['tp']+stat['fp']),recall=ratio(stat['tp'],stat['tp']+stat['fn']))
    for stat in steps.values():stat['rate']=None if stat['unknown_correctness'] else ratio(stat['automatic_correct_without_redo'],stat['applicable'])
    for stat in judgments.values():stat['rate']=ratio(stat['correct'],stat['correct']+stat['incorrect'])
    company=company_score(document.get('company_indicator'),selected)
    return {'schema':SCHEMA,'dataset_version':document['dataset_version'],'dataset_sha256':canonical_sha256(document),
        'split':split,'frozen_assignments':assignments,'duplicate_groups':[ids for ids in groups.values() if len(ids)>1],
        'state':'provided_exploratory_labels' if selected else 'not_evaluable','selected_cases':len(selected),
        'recommended_30_independent_capture_cases_met':sum(c['capability']=='capture_extract' for c in selected)>=30,
        'exclusions':exclusions,'capture':capture,'checks':checks,'check_details':check_details,
        'missed_check_categories':{cap:{code:stat['fn'] for code,stat in categories.items() if stat['fn']} for cap,categories in check_details.items()},
        'steps':steps,'judgments':judgments,
        'timing_observations':timing,'timing_summary':{key:{'provided_count':len(values),'median':median(values) if values else None,
            'minimum':min(values) if values else None,'maximum':max(values) if values else None} for key in ('active_seconds','model_wait_seconds','network_wait_seconds','total_seconds')
            for values in [[row[key] for row in timing if row.get(key) is not None]]},
        'cost_observations':costs,'execution_traces':traces,'company_indicator':company,
        'limits':['Operator-declared independent human labels and run metadata; this offline tool does not authenticate authors or certify engineering truth.',
            'Company indicator applies only to the explicitly referenced independent cases/steps; not company-wide product readiness.',
            'Category-per-input confusion, not object-instance accuracy. Unlabelled/unobservable checks never TN.',
            'Wrong quantity and missing/invented quantity counts are separate; no missing submitted/reviewed stage is inferred from AI output.',
            'Successes and failed/refused/cancelled outputs remain separate. Unknown usage/cost/time stays unknown; no savings inferred.']}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--init',action='store_true');parser.add_argument('--input');parser.add_argument('--split',choices=('train','validation','test'),default='test');parser.add_argument('--output',required=True)
    args=parser.parse_args();result=template() if args.init else analyze(json.loads(Path(args.input).read_text(encoding='utf-8')),split=args.split)
    output=Path(args.output)
    if output.exists():raise FileExistsError('Preserve previous frozen evaluation: choose a new output path')
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'output':str(output.resolve()),'state':result.get('state','empty label pack')},ensure_ascii=True))
