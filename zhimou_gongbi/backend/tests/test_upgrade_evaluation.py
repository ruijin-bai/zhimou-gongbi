"""Synthetic contract fixtures declare metadata to exercise evaluator; never real evaluation evidence."""
import copy
import hashlib
import pytest
from tools.upgrade_evaluation import analyze, template, assign_split


def hash_for(index=0, split='test'):
    while True:
        sha=hashlib.sha256(str(index).encode()).hexdigest()
        if assign_split(sha,'upgrade-holdout-v1')==split:return sha
        index+=1


def known(value):return {'state':'known','value':value}
def absent():return {'state':'absent'}


def case(index=0, capability='capture_extract'):
    sha=hash_for(index)
    return {'case_id':'contract-'+str(index),'project_id':'isolated-contract-project','input_sha256':sha,'group_sha256':sha,
        'source_kind':'real_capture','author_id':'declared-source-author','operator_id':'declared-model-operator',
        'labeler_id':'declared-independent-human','capability':capability,
        'labels':{'items':[{'quantity':known('80'),'unit':known('m3'),'occurrence_date':known('2026-10-01'),'work_task_id':known('task-1')}]},
        'alignment':[[0,0]],'prediction':{'project_id':'isolated-contract-project','input_sha256':sha,
            'run_id':'contract-run-'+str(index),'state':'succeeded','execution_source':'real_model',
            'model':'contract-model','provider':'contract-provider','prompt_version':'contract-p1','schema_version':'contract-s1',
            'usage':None,'output':{'occurrence_date':'2026-10-01','items':[{'quantity':'80.000','unit':'m³','work_task_id':'task-1',
                'task_candidates':[{'task_id':'task-1'}]}]}}}


def doc(*cases):
    value=template();value['cases']=list(cases);return value


def test_empty_never_passes_accuracy_cost_or_official_company_target():
    result=analyze(template())
    assert result['state']=='not_evaluable' and result['selected_cases']==0
    assert result['capture']==result['checks']==result['steps']=={}
    assert result['company_indicator']['rate'] is None
    assert result['timing_summary']['active_seconds']['median'] is None
    assert result['cost_observations']==[]


@pytest.mark.parametrize('source',['synthetic','demo','legacy_unknown',None])
def test_nonreal_input_cannot_become_ai_business_accuracy(source):
    row=case();row['source_kind']=source
    result=analyze(doc(row));assert result['capture']=={}
    assert result['exclusions'][0]['reason']=='non_real_or_unknown_source'


@pytest.mark.parametrize('change',[{'execution_source':'local_synthetic_protocol'}, {'labeler_id':'declared-model-operator'}, {'author_id':None}])
def test_model_protocol_and_self_labels_are_excluded(change):
    row=case()
    if 'execution_source' in change:row['prediction'].update(change)
    else:row.update(change)
    result=analyze(doc(row));assert result['selected_cases']==0 and result['state']=='not_evaluable'


def test_exact_field_unit_date_task_and_candidates_not_fuzzy_match():
    row=case();item=row['prediction']['output']['items'][0]
    item.update(quantity='8',unit='m2',work_task_id='task-2',task_candidates=[{'task_id':'task-2'}]);row['prediction']['output']['occurrence_date']='2026-10-02'
    result=analyze(doc(row));stat=result['capture']['model']
    assert all(counts['wrong']==1 and counts['accuracy']==0 for counts in stat['fields'].values())
    assert stat['wrong_quantity_rate']==1 and stat['candidate_hit_rate']==0


def test_observed_zero_not_missing_and_unknown_labels_never_correct_zero():
    row=case();row['labels']['items'][0]['quantity']=known('0');row['prediction']['output']['items'][0]['quantity']='0.000'
    result=analyze(doc(row));assert result['capture']['model']['fields']['quantity']['accuracy']==1
    row['prediction']['output']['items'][0]['quantity']=None
    result=analyze(doc(row));stat=result['capture']['model'];assert stat['fields']['quantity']['missing']==1 and stat['missing_quantities']==1
    row['labels']['items'][0]['quantity']={'state':'unlabelled'}
    result=analyze(doc(row));assert result['capture']['model']['fields']['quantity']['accuracy'] is None


def test_failed_run_remains_missing_and_does_not_disappear_from_label_denominator():
    row=case();row['prediction'].update(state='failed',output=None);row['alignment']=[]
    result=analyze(doc(row));stat=result['capture']['model']
    assert stat['fields']['quantity']['labelled']==stat['missing_quantities']==1
    assert result['execution_traces'][0]['state']=='failed' and result['cost_observations'][0]['actual_usage'] is None


def test_extra_quantities_and_post_human_values_stay_separate():
    row=case();row['prediction']['output']['items'][0]['quantity']='18'
    row['prediction']['output']['items'].append({'quantity':'80','unit':'m3'})
    row['submitted_items']=[{'quantity':'80','unit':'m3','occurrence_date':'2026-10-01','work_task_id':'task-1'}];row['submitted_alignment']=[[0,0]]
    result=analyze(doc(row));assert result['capture']['model']['invented_quantities']==1
    assert result['capture']['model']['wrong_quantity_rate']==1 and result['capture']['submitted']['wrong_quantity_rate']==0
    assert 'reviewed' not in result['capture']


def test_alignment_is_explicit_one_to_one_not_a_best_match_search():
    row=case();row['alignment']=[]
    stat=analyze(doc(row))['capture']['model'];assert stat['missing_quantities']==1 and stat['extra_items']==1
    row['alignment']=[[0,0],[0,0]]
    with pytest.raises(ValueError):analyze(doc(row))


def test_duplicate_original_group_is_not_independent_and_split_cannot_drift():
    one=case();two=copy.deepcopy(one);two['case_id']='duplicate';two['prediction']['run_id']='run2'
    result=analyze(doc(one,two));assert result['selected_cases']==1 and result['duplicate_groups']==[[one['case_id'],'duplicate']]
    assert result['exclusions'][0]['reason']=='duplicate_experiment_input'
    two['split']='train'
    with pytest.raises(ValueError):analyze(doc(one,two))


def test_cross_project_source_and_mixed_execution_versions_refused():
    row=case();row['prediction']['project_id']='foreign'
    with pytest.raises(ValueError):analyze(doc(row))
    one=case();two=case(2000);two['prediction']['prompt_version']='different-version'
    assert one['group_sha256']!=two['group_sha256']
    with pytest.raises(ValueError):analyze(doc(one,two))


@pytest.mark.parametrize('capability',['image_clues','automatic_scan'])
def test_confusion_matrix_uses_only_independent_observable_checks(capability):
    row=case(capability=capability);row['labels']={'checks':{'crack':'positive','edge':'negative','invisible':'unobservable','no_label':'unlabelled'}}
    if capability=='image_clues':row['prediction']['output']={'clues':[{'check':x} for x in ['edge','invisible','additional']]}
    else:
        row['prediction'].update(execution_source='rule_engine',rules_version='catalogue-sha')
        row['labels']['checks']={'task-1#'+code:state for code,state in row['labels']['checks'].items()}
        row['prediction']['output']={'evaluation_schema':'scan-conditions-v1','conditions':[{'subject_id':'task-1','rule_code':x,'state':'violating'} for x in ['edge','invisible','additional']]}
    stat=analyze(doc(row))['checks'][capability]
    assert stat['fp']==stat['fn']==stat['unobservable']==stat['unlabelled']==stat['predicted_unlabelled']==1
    assert stat['tn']==stat['tp']==0 and stat['precision']==stat['recall']==0


def test_automatic_correctness_unknown_and_human_redo_are_not_completed_automatic_steps():
    row=case();row['steps']={'entry':{'applicable':True,'automatic':True,'correct':True,'human_redone':True,'human_confirmed':False},
        'check':{'applicable':True,'automatic':True,'correct':None,'human_redone':False,'human_confirmed':False}}
    result=analyze(doc(row));assert result['steps']['entry']['rate']==0 and result['steps']['check']['rate'] is None
    row['steps']['entry']['correct']=1
    with pytest.raises(ValueError):analyze(doc(row))


def test_official_indicator_needs_exact_reference_denominator_and_complete_independent_steps():
    row=case();row['steps']={name:{'applicable':True,'automatic':True,'correct':True,'human_redone':name=='narrate','human_confirmed':False} for name in ('entry','split','normalize','narrate')}
    document=doc(row);document['company_indicator']={'source_reference':'declared-official-scope','version':'v1','case_ids':[row['case_id']],
        'steps':list(row['steps']),'expected_denominator':4}
    result=analyze(document)['company_indicator'];assert result['rate']==0.75 and result['target_met'] is True
    document['company_indicator']['expected_denominator']=3
    assert analyze(document)['company_indicator']['rate'] is None
    document['company_indicator']['expected_denominator']=4;row['steps']['split']['correct']=None
    assert analyze(document)['company_indicator']['rate'] is None


def test_unknown_usage_cost_wait_stays_unknown_actual_zero_wait_is_retained():
    row=case();row['timing']={'active_seconds':12,'total_seconds':12,'model_wait_seconds':0,'network_wait_seconds':None}
    row['cost']={'basis':'estimated_reservation','amount':'0','currency':'USD'}
    result=analyze(doc(row));assert result['timing_summary']['model_wait_seconds']['median']==0
    assert result['timing_summary']['network_wait_seconds']['median'] is None
    assert result['cost_observations'][0]['provided_bill_cost'] is None
    row['prediction'].update(state='failed',output=None,usage={'total_tokens':123});row['alignment']=[];row['cost']={'basis':'actual_bill','source_reference':'declared-bill','amount':'0.01','currency':'USD'}
    result=analyze(doc(row));assert result['cost_observations'][0]['actual_usage']['total_tokens']==123
    assert result['cost_observations'][0]['state']=='failed' and result['cost_observations'][0]['provided_bill_cost']['amount']=='0.01'


def test_legacy_scan_aggregate_not_reconstructed_as_per_subject_conditions():
    row=case(capability='automatic_scan');row['prediction'].update(execution_source='rule_engine',rules_version='catalogue-sha',output={'created':1})
    row['labels']={'checks':{'task-1#low_float':'positive'}}
    result=analyze(doc(row));assert result['checks']=={} and result['exclusions'][0]['reason']=='legacy_scan_conditions_missing'


@pytest.mark.parametrize('capability',['management_explain','report_narrative'])
def test_semantic_judgment_requires_supplied_human_label_not_model_assertion(capability):
    row=case(capability=capability);row['judgments']={'citation_complete':True,'facts_correct':None,'no_unsupported_authority':False}
    result=analyze(doc(row));assert result['judgments']['citation_complete']['rate']==1
    assert result['judgments']['facts_correct']['rate'] is None and result['judgments']['no_unsupported_authority']['rate']==0
    row['judgments']['facts_correct']=1
    with pytest.raises(ValueError):analyze(doc(row))


def test_same_numeric_quantity_wrong_dimension_is_critical_and_human_confirmation_not_automatic():
    row=case();row['prediction']['output']['items'][0]['unit']='m2'
    row['steps']={'associate':{'applicable':True,'automatic':True,'correct':True,'human_redone':False,'human_confirmed':True}}
    result=analyze(doc(row));stat=result['capture']['model']
    assert stat['wrong_quantity_rate']==0 and stat['critical_quantity_error_rate']==1
    assert result['steps']['associate']['rate']==0


def test_candidate_top1_top3_and_wrong_prefill_are_not_the_same_metric():
    row=case();item=row['prediction']['output']['items'][0]
    item.update(work_task_id='task-wrong',task_candidates=[{'task_id':'task-wrong'},{'task_id':'task-1'}])
    row['submitted_items']=[{'quantity':'80','unit':'m3','occurrence_date':'2026-10-01','work_task_id':'task-1'}];row['submitted_alignment']=[[0,0]]
    result=analyze(doc(row));stat=result['capture']['model']
    assert stat['candidate_hit_rate']==1 and stat['candidate_top1_hit_rate']==0
    assert stat['wrong_automatic_associations']==1 and stat['wrong_automatic_association_rate']==1
    assert result['capture']['submitted']['fields']['work_task_id']['accuracy']==1
    assert result['capture']['submitted']['wrong_automatic_association_rate'] is None


def test_quality_prompt_usefulness_requires_independent_judgment():
    row=case();row['judgments']={'quality_hint_useful':None,'no_false_interruption':False}
    result=analyze(doc(row))['judgments']
    assert result['quality_hint_useful']['rate'] is None and result['no_false_interruption']['rate']==0


@pytest.mark.parametrize('bad',[True,'NaN','Infinity','-1'])
def test_invalid_authoritative_quantity_or_bill_is_not_scored_as_known(bad):
    row=case();row['labels']['items'][0]['quantity']=known(bad)
    with pytest.raises(ValueError):analyze(doc(row))
    row=case();row['cost']={'basis':'actual_bill','source_reference':'declared-bill','amount':bad,'currency':'USD'}
    with pytest.raises(ValueError):analyze(doc(row))
