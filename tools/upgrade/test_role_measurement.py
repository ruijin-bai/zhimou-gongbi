import unittest
from role_measurement import analyze, template, TASKS

class MeasurementContract(unittest.TestCase):
    def test_empty_is_not_run_and_has_no_invented_time(self):
        result=analyze(template())
        self.assertEqual(result['state'],'not_run')
        self.assertIsNone(result['summaries']['field']['new_total_median_seconds'])
    def test_missing_time_rejected_and_unpaired_has_no_benefit(self):
        row=dict(participant_id='p',observer_id='o',instrument='stopwatch',order='new_first',role='field',task_id='known_quantity_no_photo',version='new',total_seconds=60,active_seconds=50,model_wait_seconds=0,network_wait_seconds=10,manual_associations=1,boq_choices=1,repeated_quantity_inputs=0)
        result=analyze({'schema':'role-pair-v1','records':[row]})
        self.assertFalse(result['raw_observations'][0]['new_target_met'])
        self.assertIsNone(result['pairs'][0]['provided_total_difference_seconds'])
        with self.assertRaises(ValueError): analyze({'schema':'role-pair-v1','records':[{**row,'active_seconds':None}]})
        with self.assertRaises(ValueError): analyze({'schema':'role-pair-v1','records':[row,row]})

    def test_old_only_participants_do_not_complete_paired_task_packs(self):
        rows=[dict(participant_id=str(i),observer_id='independent',instrument='stopwatch',order='old_first',role='field',task_id='known_quantity_no_photo',version='old',total_seconds=60,active_seconds=50,model_wait_seconds=0,network_wait_seconds=10,manual_associations=1,boq_choices=0,repeated_quantity_inputs=0) for i in range(3)]
        result=analyze({'schema':'role-pair-v1','records':rows})
        self.assertEqual(result['summaries']['field']['participants'],3)
        self.assertFalse(result['summaries']['field']['recommended_count_met'])
        self.assertEqual(result['summaries']['field']['complete_frozen_task_pack_participants'],0)

    def test_frozen_pair_mismatch_refused_and_counterbalance_required(self):
        base=dict(observer_id='independent',instrument='stopwatch',role='field',total_seconds=50,active_seconds=40,model_wait_seconds=0,network_wait_seconds=10,manual_associations=0,boq_choices=0,repeated_quantity_inputs=0,task_input_sha256='a'*64)
        rows=[dict(base,participant_id=str(i),order='old_first',task_id=task,version=version) for i in range(3) for task in TASKS['field'] for version in ('old','new')]
        document=template();document['records']=rows;document['execution_versions']={'old':'synthetic-old-contract','new':'synthetic-new-contract'}
        for row in rows:row['task_input_sha256']=document['task_materials']['field'][row['task_id']]['input_sha256']
        result=analyze(document)
        self.assertEqual(result['summaries']['field']['complete_frozen_task_pack_participants'],3)
        self.assertFalse(result['summaries']['field']['recommended_count_met'])
        rows[0]['task_input_sha256']='b'*64
        with self.assertRaises(ValueError):analyze(document)
        rows[0]['task_input_sha256']=document['task_materials']['field'][rows[0]['task_id']]['input_sha256']
        for row in rows:
            if row['participant_id']=='2':row['order']='new_first'
        self.assertTrue(analyze(document)['summaries']['field']['recommended_count_met'])

if __name__=='__main__': unittest.main()
