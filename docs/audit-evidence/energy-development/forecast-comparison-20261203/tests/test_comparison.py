import copy,unittest
from datetime import datetime,timedelta,timezone
from comparison import METHODS,candidate,compare,record_forecasts,score_record
from energy_forecast import project
from test_baseline_backtest import rows,case,ISSUED
from energy_consumer_simulation import fingerprint

class ComparisonTests(unittest.TestCase):
 def sample(self,issued=ISSUED+timedelta(minutes=15)):
  history=rows(ISSUED-timedelta(days=3),72)
  return dict(issued_at=issued.isoformat(),history=history,forecast=project(history,now=issued.isoformat()))
 def record(self):
  sample=self.sample();return record_forecasts(sample,recorded_at=(ISSUED+timedelta(minutes=15,seconds=1)).isoformat())
 def test_baseline_is_exact_current_model(self):
  s=self.sample();self.assertEqual(candidate(s['history'],now=s['issued_at'],method=METHODS[0]),s['forecast'])
 def test_four_fixed_methods_with_hand_values(self):
  h=rows(ISSUED-timedelta(days=3),72)
  for i,row in enumerate(h):
   for key in ('grid_import','grid_export','production','household'):row[key]['kwh']=[1,2,9][i//24]
  for method,expected in zip(METHODS,[2,4,9,32/6]):
   with self.subTest(method=method):
    p=candidate(h,now=ISSUED.isoformat(),method=method);self.assertAlmostEqual(p['slots'][0]['production']['kwh'],expected);self.assertEqual(p['method'],method)
 def test_recency_uses_time_not_input_order(self):
  s=self.sample();h=s['history'];h[0]['production']['kwh']=10
  a=candidate(h,now=s['issued_at'],method=METHODS[3]);b=candidate(list(reversed(h)),now=s['issued_at'],method=METHODS[3])
  self.assertEqual([x['production']['kwh'] for x in a['slots']],[x['production']['kwh'] for x in b['slots']])
 def test_missing_channel_never_filled(self):
  s=self.sample()
  for row in s['history']:row['production']=None
  for method in METHODS:self.assertTrue(all(x['production'] is None for x in candidate(s['history'],now=s['issued_at'],method=method)['slots']))
 def test_future_and_low_coverage_values_do_not_enter(self):
  s=self.sample();s['history'][0]['production']=dict(kwh=1000,coverage=.1);s['history']+=rows(ISSUED,1,1e6)
  for method in METHODS:
   p=candidate(s['history'],now=s['issued_at'],method=method);self.assertTrue(all(x['production'] is None or x['production']['kwh']==2 for x in p['slots']))
 def test_unknown_method_refused(self):
  s=self.sample()
  with self.assertRaises(ValueError):candidate(s['history'],now=s['issued_at'],method='tuned-on-truth')
 def test_no_mutation_and_deterministic(self):
  s=self.sample();before=copy.deepcopy(s)
  a=candidate(s['history'],now=s['issued_at'],method=METHODS[1]);b=candidate(s['history'],now=s['issued_at'],method=METHODS[1]);self.assertEqual(a,b);self.assertEqual(s,before)
 def test_method_in_alternative_hash(self):
  s=self.sample();p=[candidate(s['history'],now=s['issued_at'],method=m) for m in METHODS]
  self.assertEqual(len({x['forecast_sha256'] for x in p}),4)
 def test_paired_score_keeps_identical_hours_and_worse_results(self):
  c=case();c['history'][0]['production']['kwh']=10;c['forecast']=project(c['history'],now=c['issued_at'])
  r=compare(dict(cases=[c],truth=rows(ISSUED,24,2),observed_at=(ISSUED+timedelta(days=1)).isoformat()))
  self.assertEqual(r['results'][METHODS[0]]['production']['statistics']['mae_kwh'],0)
  self.assertGreater(r['results'][METHODS[1]]['production']['statistics']['mae_kwh'],0)
  self.assertTrue(all(r['results'][m]['production']['statistics']['matched_hours']==24 for m in METHODS));self.assertIsNone(r['recommended_production_method']);self.assertFalse(r['automatic_model_selection'])
 def test_non_registered_holdout_explicit(self):
  r=compare(dict(cases=[case()],truth=rows(ISSUED,24),observed_at=(ISSUED+timedelta(days=1)).isoformat()))
  self.assertFalse(r['pre_registered_holdout']);self.assertFalse(r['prospective_validation_complete'])
 def test_mid_hour_capture_excludes_already_started_hour(self):
  r=self.record();self.assertEqual(len(r['eligible_hour_starts']),23);self.assertEqual(r['eligible_hour_starts'][0],(ISSUED+timedelta(hours=1)).isoformat())
 def test_60s_recording_margin_excludes_imminent_hour(self):
  s=self.sample(ISSUED+timedelta(minutes=59,seconds=30));r=record_forecasts(s,recorded_at=(ISSUED+timedelta(minutes=59,seconds=31)).isoformat());self.assertEqual(len(r['eligible_hour_starts']),22)
 def test_late_capture_and_clock_backwards_refused(self):
  s=self.sample()
  for offset in [-1,61]:
   with self.assertRaises(ValueError):record_forecasts(s,recorded_at=(datetime.fromisoformat(s['issued_at'])+timedelta(seconds=offset)).isoformat())
 def test_future_training_rejected_even_though_model_ignores(self):
  s=self.sample();s['history']+=rows(ISSUED,1,1e6);s['forecast']=project(s['history'],now=s['issued_at'])
  with self.assertRaisesRegex(ValueError,'training_lookahead'):record_forecasts(s,recorded_at=s['issued_at'])
 def test_baseline_substitution_refused(self):
  s=self.sample();s['forecast']['slots'][0]['production']['kwh']=0
  with self.assertRaisesRegex(ValueError,'forecast_mismatch'):record_forecasts(s,recorded_at=s['issued_at'])
 def test_future_score_stays_pending_without_zero_errors(self):
  r=score_record(self.record(),[],observed_at=(ISSUED+timedelta(minutes=20)).isoformat())
  c=r['results'][METHODS[0]]['production'];self.assertEqual(c['pending_hours'],23);self.assertIsNone(c['statistics']['mae_kwh']);self.assertFalse(r['outcome_collection_complete'])
 def test_only_eligible_closed_hours_scored(self):
  r=score_record(self.record(),rows(ISSUED,24,3),observed_at=(ISSUED+timedelta(days=1)).isoformat())
  c=r['results'][METHODS[0]]['production'];self.assertEqual(c['statistics']['matched_hours'],23);self.assertEqual(c['statistics']['mae_kwh'],1);self.assertTrue(r['outcome_collection_complete'])
 def test_modified_record_refused(self):
  r=self.record();r['forecasts'][METHODS[1]]['slots'][0]['production']['kwh']=100
  with self.assertRaisesRegex(ValueError,'record_changed'):score_record(r,[],observed_at=(ISSUED+timedelta(days=1)).isoformat())
 def test_rehashed_forged_candidate_also_refused(self):
  r=self.record();r['forecasts'][METHODS[1]]['slots'][0]['production']['kwh']=100;r.pop('record_sha256');r['record_sha256']=fingerprint(r)
  with self.assertRaisesRegex(ValueError,'forecast_mismatch'):score_record(r,[],observed_at=(ISSUED+timedelta(days=1)).isoformat())
 def test_score_excludes_partial_missing_and_not_zero(self):
  truth=rows(ISSUED,24,0);truth[1]['production']['coverage']=.8;truth[2]['production']=None
  c=score_record(self.record(),truth,observed_at=(ISSUED+timedelta(days=1)).isoformat())['results'][METHODS[0]]['production']
  self.assertEqual(c['excluded_closed_hours'],2);self.assertEqual(c['statistics']['matched_hours'],21);self.assertEqual(c['statistics']['observed_sum_kwh'],0)
if __name__=='__main__':unittest.main()
