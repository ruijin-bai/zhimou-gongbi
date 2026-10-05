import unittest
from role_measurement import analyze, template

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

if __name__=='__main__': unittest.main()
