import copy
from datetime import datetime, timedelta, timezone
import unittest
from baseline_backtest import CHANNELS, evaluate
from energy_forecast import project

ISSUED = datetime(2026, 12, 2, 0, tzinfo=timezone.utc)


def rows(start, count, value=2, coverage=1):
    result = []
    for index in range(count):
        a = start+timedelta(hours=index)
        result.append(dict(start=a.isoformat(), end=(a+timedelta(hours=1)).isoformat(),
                           **{key:dict(kwh=value, coverage=coverage) for key in CHANNELS}))
    return result


def case(issued=ISSUED):
    history = rows(issued-timedelta(hours=72), 72)
    return dict(issued_at=issued.isoformat(), history=history,
                forecast=project(history, now=issued.isoformat()))


class BacktestTests(unittest.TestCase):
    def run_case(self, current=None, truth=None, observed=None):
        return evaluate([current or case()], rows(ISSUED, 24, 3) if truth is None else truth,
                        observed_at=(observed or ISSUED+timedelta(hours=24)).isoformat())

    def test_exact_hand_calculated_metrics(self):
        result=self.run_case()['channels']['grid_import']
        self.assertEqual(result['status'],'complete')
        self.assertEqual(result['statistics'],dict(matched_hours=24,mae_kwh=1,rmse_kwh=1,bias_kwh=-1,
            observed_sum_kwh=72,predicted_sum_kwh=48,normalized_absolute_error=1/3,envelope_hit_ratio=0))

    def test_mixed_errors_bias_cancels_but_rmse_does_not(self):
        truth=rows(ISSUED,24,2)
        truth[0]['grid_import']['kwh']=0
        truth[1]['grid_import']['kwh']=4
        s=self.run_case(truth=truth)['channels']['grid_import']['statistics']
        self.assertAlmostEqual(s['mae_kwh'],4/24)
        self.assertAlmostEqual(s['rmse_kwh'],(8/24)**.5)
        self.assertEqual(s['bias_kwh'],0)

    def test_true_zero_is_scored(self):
        r=self.run_case(truth=rows(ISSUED,24,0))['channels']['grid_import']['statistics']
        self.assertEqual(r['matched_hours'],24)
        self.assertEqual(r['observed_sum_kwh'],0)
        self.assertEqual(r['mae_kwh'],2)
        self.assertIsNone(r['normalized_absolute_error'])

    def test_missing_is_not_zero(self):
        r=self.run_case(truth=[])['channels']['grid_import']
        self.assertEqual(r['status'],'no_matched_data')
        self.assertEqual(r['exclusions'],{'observation_missing':24})
        for key in ['mae_kwh','rmse_kwh','bias_kwh','observed_sum_kwh','envelope_hit_ratio']:
            self.assertIsNone(r['statistics'][key])

    def test_partial_not_rescaled(self):
        truth=rows(ISSUED,24,3)
        truth[0]['grid_import']=dict(kwh=100,coverage=.89)
        r=self.run_case(truth=truth)['channels']['grid_import']
        self.assertEqual(r['exclusions'],{'observation_partial':1})
        self.assertEqual(r['statistics']['observed_sum_kwh'],69)
        self.assertEqual(r['statistics']['matched_hours'],23)
        self.assertEqual(r['status'],'partial')

    def test_coverage_threshold_inclusive(self):
        r=self.run_case(truth=rows(ISSUED,24,3,.9))
        self.assertEqual(r['channels']['grid_import']['statistics']['matched_hours'],24)

    def test_other_channels_not_substituted(self):
        truth=rows(ISSUED,24,3)
        for row in truth:row['production']=None
        r=self.run_case(truth=truth)['channels']
        self.assertEqual(r['production']['statistics']['matched_hours'],0)
        self.assertEqual(r['grid_export']['statistics']['matched_hours'],24)
        self.assertEqual(r['household']['observation_basis'],'derived_grid_plus_cloud_pv')

    def test_missing_prediction_is_excluded(self):
        c=case()
        for row in c['history']:row['production']=None
        c['forecast']=project(c['history'],now=c['issued_at'])
        r=self.run_case(c)['channels']['production']
        self.assertEqual(r['predicted_hours'],0)
        self.assertEqual(r['exclusions'],{'prediction_missing':24})

    def test_stale_forecast_not_silently_scored(self):
        c=case()
        for row in c['history']:row['grid_import']=None
        c['forecast']=project(c['history'],now=c['issued_at'])
        r=self.run_case(c)['channels']['production']
        self.assertEqual(r['exclusions'],{'forecast_stale':24})

    def test_unclosed_targets_excluded_even_if_truth_supplied(self):
        r=self.run_case(observed=ISSUED+timedelta(hours=5,minutes=30))['channels']['grid_import']
        self.assertEqual(r['statistics']['matched_hours'],5)
        self.assertEqual(r['exclusions'],{'target_not_closed':19})

    def test_no_training_lookahead(self):
        c=case();c['history'].append(rows(ISSUED,1,1e6)[0])
        c['forecast']=project(c['history'],now=c['issued_at'])
        with self.assertRaisesRegex(ValueError,'training_lookahead'):self.run_case(c)

    def test_forecast_substitution_rejected(self):
        c=case();c['forecast']['slots'][0]['grid_import']['kwh']=3
        with self.assertRaisesRegex(ValueError,'reconstruction_mismatch'):self.run_case(c)

    def test_training_mutation_rejected(self):
        c=case();c['history'][0]['grid_import']['kwh']=3
        with self.assertRaisesRegex(ValueError,'reconstruction_mismatch'):self.run_case(c)

    def test_duplicate_truth_hour_rejected(self):
        truth=rows(ISSUED,24);truth.append(truth[0])
        with self.assertRaisesRegex(ValueError,'duplicate_history_hour'):self.run_case(truth=truth)

    def test_duplicate_training_hour_rejected(self):
        c=case();c['history'].append(c['history'][0])
        with self.assertRaisesRegex(ValueError,'duplicate_history_hour'):self.run_case(c)

    def test_three_distinct_horizons_scored_once(self):
        cases=[case(ISSUED+timedelta(days=i)) for i in range(3)]
        r=evaluate(cases,rows(ISSUED,72,3),observed_at=(ISSUED+timedelta(days=3)).isoformat())
        self.assertEqual(r['channels']['grid_import']['statistics']['matched_hours'],72)

    def test_overlapping_horizons_rejected(self):
        with self.assertRaisesRegex(ValueError,'overlapping_evaluation_horizons'):
            evaluate([case(),case(ISSUED+timedelta(hours=1))],rows(ISSUED,72),observed_at=(ISSUED+timedelta(days=3)).isoformat())

    def test_invalid_checkpoints(self):
        for cases in [[],[case()]*4,[case(),case()], [case(ISSUED+timedelta(minutes=1))]]:
            with self.subTest(cases=len(cases)),self.assertRaises(ValueError):
                evaluate(cases,[],observed_at=(ISSUED+timedelta(days=1)).isoformat())

    def test_future_issue_rejected(self):
        with self.assertRaisesRegex(ValueError,'checkpoint_time'):
            self.run_case(observed=ISSUED-timedelta(hours=1))

    def test_non_hour_rows_rejected(self):
        truth=rows(ISSUED,24);truth[0]['end']=(ISSUED+timedelta(minutes=59)).isoformat()
        with self.assertRaisesRegex(ValueError,'full_utc_hour_required'):self.run_case(truth=truth)

    def test_invalid_observed_numbers_excluded(self):
        for value in [True,-1,None,'2']:
            truth=rows(ISSUED,24);truth[0]['grid_import']['kwh']=value
            r=self.run_case(truth=truth)['channels']['grid_import']
            self.assertEqual(r['exclusions'],{'observation_invalid':1})

    def test_invalid_coverage_excluded(self):
        for value in [True,-1,None,'1',1.001]:
            truth=rows(ISSUED,24);truth[0]['grid_import']['coverage']=value
            self.assertEqual(self.run_case(truth=truth)['channels']['grid_import']['exclusions'],{'observation_invalid':1})

    def test_nonfinite_json_refused(self):
        for value in [float('nan'),float('inf')]:
            truth=rows(ISSUED,24,value)
            with self.assertRaises(ValueError):self.run_case(truth=truth)

    def test_hour_equivalence_in_dst_offsets(self):
        truth=rows(ISSUED,24,3)
        truth[0]['start']='2026-12-02T01:00:00+01:00'
        truth[0]['end']='2026-12-02T02:00:00+01:00'
        self.assertEqual(self.run_case(truth=truth)['channels']['grid_import']['statistics']['matched_hours'],24)

    def test_envelope_hits_are_empirical(self):
        r=self.run_case(truth=rows(ISSUED,24,2))
        self.assertEqual(r['channels']['grid_import']['statistics']['envelope_hit_ratio'],1)
        self.assertFalse(r['envelope_is_calibrated_confidence'])

    def test_reproducibility_and_no_input_mutation(self):
        c=case();truth=rows(ISSUED,24,3);before=copy.deepcopy((c,truth))
        a=self.run_case(c,truth);b=self.run_case(c,truth)
        self.assertEqual(a,b);self.assertEqual((c,truth),before)

    def test_no_authority_no_proven_savings(self):
        r=self.run_case()
        for key in ['can_issue_energy_commands','production_changed','historical_forecasts_actually_issued',
                    'physical_measurement_accuracy_verified','prospective_validation_complete',
                    'historical_commit_availability_verified','historical_inventory_configuration_verified']:
            self.assertIs(r[key],False)
        self.assertIsNone(r['actual_savings_kwh']);self.assertIsNone(r['actual_savings_huf'])


if __name__=='__main__':unittest.main()
