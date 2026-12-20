import copy,unittest
from datetime import datetime,timedelta
from unittest.mock import MagicMock
from energy_power_observation import summarize_power,PowerObservation
from energy_recommendation_observation import RecommendationObservation
START='2026-12-03T10:15:00Z';END='2026-12-03T10:45:00Z';NOW='2026-12-03T11:00:00Z'
def row(seconds,watts=120,**meta):
 return dict(ts=datetime.fromisoformat('2026-12-03T10:15:00+00:00')+timedelta(seconds=seconds),v_num=watts,meta=dict(retained=False,topic_base='lab/pc',**meta))
def full():return [row(n) for n in range(0,1801,30)]
def summary(rows):return summarize_power(rows,start=START,end=END)
class PowerTests(unittest.TestCase):
 def test_hand_calculated_half_hour(self):
  r=summary(full());self.assertAlmostEqual(r['known_energy_kwh'],.06);self.assertEqual(r['covered_seconds'],1800)
 def test_left_hold_not_trapezoid(self):
  r=summary([row(0,120),row(30,240),row(60,0)]);self.assertAlmostEqual(r['known_energy_kwh'],.003);self.assertEqual(r['covered_seconds'],60)
 def test_no_edge_fill_or_rescale(self):
  r=summary([row(30),row(60)]);self.assertEqual(r['covered_seconds'],30);self.assertAlmostEqual(r['known_energy_kwh'],.001)
 def test_zero_is_known(self):
  r=summary([row(0,0),row(30,0)]);self.assertEqual(r['known_energy_kwh'],0);self.assertEqual(r['covered_seconds'],30)
 def test_empty_and_single_are_unknown(self):
  for rows in [[],[row(0)]]:self.assertIsNone(summary(rows)['known_energy_kwh']);self.assertEqual(summary(rows)['covered_seconds'],0)
 def test_60_seconds_inclusive_and_long_gap_not_integrated(self):
  self.assertEqual(summary([row(0),row(60)])['covered_seconds'],60)
  r=summary([row(0),row(61),row(91)]);self.assertEqual(r['covered_seconds'],30);self.assertEqual(r['issues'],['power_sample_gap'])
 def test_invalid_breaks_both_adjacent_pairs(self):
  for value in [-1,True,None,'NaN',float('inf'),1000001,'not a number']:
   rows=[row(0),row(30,value),row(60),row(90)];r=summary(rows);self.assertEqual(r['covered_seconds'],30);self.assertEqual(r['issues'],['invalid_power'])
 def test_retained_or_missing_metadata_breaks_continuity(self):
  for meta in [None,{},dict(retained=True,topic_base='lab/pc'),dict(retained=False)]:
   rows=full()[:4];rows[1]['meta']=meta;r=summary(rows);self.assertEqual(r['covered_seconds'],30);self.assertIn('unverified_or_retained_row',r['issues'])
 def test_source_change_never_bridged(self):
  rows=[row(0),row(30),row(60),row(90)];rows[2]['meta']['topic_base']='other';rows[3]['meta']['topic_base']='other'
  r=summary(rows);self.assertEqual(r['covered_seconds'],60);self.assertIn('source_changed',r['issues'])
 def test_conflicting_duplicates_break_continuity(self):
  r=summary([row(0),row(30),row(30,500),row(60),row(90)]);self.assertEqual(r['covered_seconds'],30);self.assertIn('duplicate_timestamp',r['issues'])
 def test_no_sorting_away_invalid_order(self):
  with self.assertRaisesRegex(ValueError,'not_ordered'):summary([row(30),row(0)])
 def test_outside_points_not_clipped_into_period(self):
  for seconds in [-1,1801]:
   with self.assertRaisesRegex(ValueError,'outside_period'):summary([row(seconds)])
 def test_oversized_read_rejected(self):
  with self.assertRaisesRegex(ValueError,'row_limit'):summary([row(0)]*40001)
 def test_microsecond_coverage_does_not_accumulate_roundoff(self):
  rows=[row(n*.123456) for n in range(1000)];r=summary(rows);self.assertEqual(r['covered_seconds'],123.332544)
 def test_inputs_unchanged(self):
  rows=full();before=copy.deepcopy(rows);summary(rows);self.assertEqual(rows,before)
 def test_provider_readonly_parameterized_and_pinned(self):
  conn=MagicMock();conn.__enter__.return_value=conn;conn.execute.return_value.fetchall.return_value=full();conn.execute.return_value.fetchone.return_value=dict(platform='tuya',keys=['power_w'])
  r=PowerObservation(lambda:conn,lambda:NOW)(123,START,END);self.assertEqual(r['covered_seconds'],1800)
  sql,args=conn.execute.call_args.args;self.assertIn('key=%s',sql);self.assertIn('limit 40001',sql);self.assertEqual(args[0:2],(123,'power_w'));self.assertIn('read only',conn.execute.call_args_list[0].args[0]);self.assertIn('3s',conn.execute.call_args_list[1].args[0])
 def test_provider_future_does_not_query(self):
  connection=MagicMock();r=PowerObservation(connection,lambda:START)(123,START,END);self.assertEqual(r['reason'],'run_period_not_completed');connection.assert_not_called()
 def test_provider_interval_limit_before_connection(self):
  connection=MagicMock()
  with self.assertRaises(ValueError):PowerObservation(connection,lambda:NOW)(123,START,'2026-12-04T10:15:00Z')
  connection.assert_not_called()
 def test_third_channel_does_not_replace_missing_counters(self):
  missing=lambda *a,**kw:dict(known_energy_kwh=None,covered_seconds=0,rows=0,issues=[])
  plan=dict(recommendation_sha256='a'*64,recommended=dict(start=START,end=END,load_kwh=.064))
  r=RecommendationObservation(missing,lambda:NOW,power_evidence=lambda *a:summary(full()))(123,plan)
  self.assertEqual(len(r['channels']),3);self.assertTrue(all(c['state']=='no_data' for c in r['channels'][:2]));self.assertEqual(r['channels'][2]['metric_key'],'power_w_integrated_kwh');self.assertEqual(r['channels'][2]['state'],'complete');self.assertEqual(r['channels'][2]['basis'],'saved_power_samples');self.assertAlmostEqual(r['channels'][2]['known_energy_kwh'],.06);self.assertIsNone(r['actual_savings_kwh']);self.assertFalse(r['can_issue_energy_commands'])
 def test_future_report_does_not_query_any_source(self):
  evidence=MagicMock();power=MagicMock();plan=dict(recommendation_sha256='a'*64,recommended=dict(start=START,end=END))
  r=RecommendationObservation(evidence,lambda:START,power_evidence=power)(123,plan);evidence.assert_not_called();power.assert_not_called();self.assertEqual(len(r['channels']),3);self.assertTrue(all(c['state']=='pending' for c in r['channels']))
if __name__=='__main__':unittest.main()
