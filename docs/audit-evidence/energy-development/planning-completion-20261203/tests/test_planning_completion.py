import copy,unittest
from datetime import datetime
from unittest.mock import MagicMock
from flask import Flask
from energy_consumer_simulation import fingerprint
from energy_planning_cost import cost_optimize,priced_score
from energy_planning_api import workflow
from energy_planning_evaluation import evaluate
from energy_power_observation import PowerObservation,summarize_power
from energy_consumer_integration import shared_operator
from test_joint_planning import consumer,forecast,NOW
from test_power_observation import row,START,END

def tariff(mode='gross_interval',buy='10',sell='2'):
 return dict(schema='hc.energy.tariff.snapshot.v1',contract_id='lab',revision=1,currency='HUF',minor_units=2,rounding='half_up',settlement_mode=mode,start='2026-12-05T00:00:00Z',end='2026-12-06T00:00:00Z',rates=[dict(rate_id='all',start='2026-12-05T00:00:00Z',end='2026-12-06T00:00:00Z',import_per_kwh=buy,export_per_kwh=sell)],fixed_charge=None,other_fees_complete=False)
def record(t=None):
 from energy_tariff_model import validate_tariff
 t=validate_tariff(t or tariff());return dict(document=t,document_sha256=fingerprint(t))
def solve(t=None):return cost_optimize([consumer(7),consumer(8)],forecast(),now=NOW,tariff_record=record(t))
class CostTests(unittest.TestCase):
 def test_export_opportunity_cost_and_shared_import(self):
  r=solve();self.assertAlmostEqual(float(r['baseline']['incremental_cost']),12);self.assertAlmostEqual(float(r['recommended']['incremental_cost']),4);self.assertEqual(float(r['cost_difference']),8)
 def test_signed_prices_can_prefer_more_grid_import(self):
  t=tariff(buy='-100',sell='2');r=solve(t);self.assertEqual(r['recommended']['peak_additional_w'],2000);self.assertEqual(r['recommended']['additional_import_kwh'],1)
 def test_export_more_expensive_than_import_prefers_together(self):
  r=solve(tariff(buy='2',sell='10'));self.assertEqual(r['recommended']['additional_import_kwh'],1)
 def test_net_period_timing_invariant_without_invented_annual_balance(self):
  r=solve(tariff('net_period'));self.assertEqual(r['recommended']['incremental_cost'],None);self.assertEqual(r['cost_difference'],'0');self.assertEqual(r['recommended'],r['baseline'])
 def test_missing_prices_never_zero(self):
  for mode in ('net_period','gross_interval'):
   with self.assertRaisesRegex(ValueError,'prices_missing'):solve(tariff(mode,buy=None))
 def test_rate_boundary_inside_run(self):
  t=tariff();t['rates'][0]['end']='2026-12-05T08:30:00Z';t['rates'].append(dict(rate_id='later',start='2026-12-05T08:30:00Z',end=t['end'],import_per_kwh='30',export_per_kwh='6'))
  f=forecast()
  for s in f['slots']:s['grid_import']['kwh']=1;s['grid_export']['kwh']=0
  run=dict(left=datetime.fromisoformat(NOW),right=datetime.fromisoformat('2026-12-05T09:00:00+00:00'),watts=1000,uncertainty_w=0)
  self.assertAlmostEqual(float(priced_score(f,[run],t)['incremental_cost']),20)
 def test_gap_in_prices_rejected(self):
  t=tariff();t['rates'][0]['start']='2026-12-05T08:30:00Z'
  with self.assertRaisesRegex(ValueError,'coverage'):solve(t)
 def test_hash_mismatch(self):
  r=record();r['document']['rates'][0]['import_per_kwh']='99'
  with self.assertRaisesRegex(ValueError,'integrity'):cost_optimize([consumer(7),consumer(8)],forecast(),now=NOW,tariff_record=r)
 def test_no_tariff_keeps_energy_objective(self):
  r=cost_optimize([consumer(7),consumer(8)],forecast(),now=NOW);self.assertEqual(r['objective'],'estimated_joint_additional_grid_import');self.assertIsNone(r['cost_difference'])
 def test_replay_and_inputs_preserved(self):
  t=tariff();a=copy.deepcopy(t);self.assertEqual(solve(t),solve(t));self.assertEqual(a,t)
class MappingTests(unittest.TestCase):
 def test_zigbee_five_minute_interval_is_labelled_estimate(self):
  conn=MagicMock();conn.__enter__.return_value=conn;conn.execute.return_value.fetchone.return_value=dict(platform='zigbee',keys=['power']);conn.execute.return_value.fetchall.return_value=[row(0,12),row(300,12),row(600,12)]
  r=PowerObservation(lambda:conn,lambda:'2026-12-03T11:00:00Z')(7,START,END);self.assertAlmostEqual(r['known_energy_kwh'],.002);self.assertEqual(r['source_metric_key'],'power');self.assertEqual(r['max_gap_seconds'],600);self.assertFalse(r['historical_mapping_verified'])
 def test_ambiguous_mapping_does_not_merge_or_fallback(self):
  conn=MagicMock();conn.__enter__.return_value=conn;conn.execute.return_value.fetchone.return_value=dict(platform='zigbee',keys=['power','power_w'])
  r=PowerObservation(lambda:conn,lambda:'2026-12-03T11:00:00Z')(7,START,END);self.assertIsNone(r['known_energy_kwh']);conn.execute.return_value.fetchall.assert_not_called()
 def test_zigbee_gap_remains_unknown_not_bridged(self):
  r=summarize_power([row(0),row(601)],start=START,end=END,max_gap_seconds=600);self.assertIsNone(r['known_energy_kwh'])
 def test_gap_policy_bound(self):
  for gap in (0,601,True):
   with self.assertRaises(ValueError):summarize_power([],start=START,end=END,max_gap_seconds=gap)
class EvaluationTests(unittest.TestCase):
 def observed(self,entity,plan):
  return dict(period=dict(start=plan['recommended']['start'],end=plan['recommended']['end']),expected_task_energy_kwh=1,channels=[dict(metric_key='energy_kwh',state='complete',known_energy_kwh=2,covered_seconds=3600)])
 def test_differences_not_causal_savings_or_channel_sum(self):
  r=evaluate(dict(simulation=solve()),self.observed);self.assertIsNone(r['actual_savings_kwh']);self.assertIsNone(r['actual_savings_huf']);self.assertTrue(r['no_cross_channel_sum']);self.assertEqual(r['consumers'][1]['comparisons'][0]['observed_period_difference_kwh'],0)
 def test_incomplete_coverage_has_no_difference(self):
  def pending(entity,plan):
   r=self.observed(entity,plan);r['channels'][0].update(state='pending',known_energy_kwh=None,covered_seconds=0);return r
  r=evaluate(dict(simulation=solve()),pending);self.assertIsNone(r['consumers'][0]['comparisons'][0]['observed_period_difference_kwh'])
class ApiTests(unittest.TestCase):
 def setUp(self):
  self.items={i:consumer(i) for i in (7,8)};self.drafts=MagicMock();self.drafts.history.side_effect=lambda i,**k:dict(revisions=[dict(revision=1,document=self.items[i]['document'])]);self.store=MagicMock();self.store.replay.return_value=None;self.tariffs=MagicMock();self.app=Flask(__name__);self.app.register_blueprint(workflow(self.drafts,lambda i:self.items[i]['context'],forecast,self.store,self.tariffs,self.observed,shared_operator,lambda:NOW));self.client=self.app.test_client();self.headers={'Origin':'http://localhost','X-HC-Constraint-Editor':'1'};self.data=dict(consumers=[dict(entity_id=i,revision=1) for i in (7,8)],forecast_sha256=forecast()['forecast_sha256'],tariff_ref=None)
 def observed(self,*a):raise AssertionError('unexpected observation')
 def test_simulation_no_archive_write(self):
  r=self.client.post('/api/energy-planning/simulate',json=self.data,headers=self.headers);self.assertEqual(r.status_code,200);self.store.append.assert_not_called()
 def test_origin_and_both_consumer_rights_required(self):
  self.assertEqual(self.client.post('/api/energy-planning/simulate',json=self.data).status_code,403)
 def test_second_consumer_denied_blocks_pair(self):
  app=Flask('restricted');app.register_blueprint(workflow(self.drafts,lambda i:self.items[i]['context'],forecast,self.store,self.tariffs,self.observed,lambda entity,action:None if entity==8 else 'operator',lambda:NOW))
  self.assertEqual(app.test_client().post('/api/energy-planning/simulate',json=self.data,headers=self.headers).status_code,403)
 def test_revision_changed_during_calculation_rejected(self):
  count={7:0,8:0}
  def history(identity,**kwargs):
   count[identity]+=1
   return dict(revisions=[dict(revision=1 if count[identity]==1 else 2,document=self.items[identity]['document'])])
  self.drafts.history.side_effect=history
  self.assertEqual(self.client.post('/api/energy-planning/simulate',json=self.data,headers=self.headers).status_code,409)
 def test_forecast_drift(self):
  self.data['forecast_sha256']='a'*64;self.assertEqual(self.client.post('/api/energy-planning/simulate',json=self.data,headers=self.headers).status_code,409)
 def test_client_power_injection_rejected(self):
  self.data['consumers'][0]['watts']=1;self.assertEqual(self.client.post('/api/energy-planning/simulate',json=self.data,headers=self.headers).status_code,400)
 def test_save_uses_server_inputs_and_pins_forecast(self):
  r=self.client.post('/api/energy-planning/simulate',json=self.data,headers=self.headers).json['simulation'];self.data.update(recommendation_sha256=r['recommendation_sha256'],request_id='00000000-0000-4000-8000-000000000001');self.store.append.return_value=dict(plan_id=self.data['request_id']);res=self.client.post('/api/energy-planning/plans',json=self.data,headers=self.headers);self.assertEqual(res.status_code,200);doc=self.store.append.call_args.args[2];self.assertEqual(doc['forecast'],forecast());self.assertEqual(len(doc['consumers']),2)
 def test_replayed_request_does_not_read_current_forecast(self):
  self.store.replay.return_value={'plan_id':'old'};self.data.update(recommendation_sha256='a'*64,request_id='00000000-0000-4000-8000-000000000001');self.drafts.history.side_effect=AssertionError('new lookup');r=self.client.post('/api/energy-planning/plans',json=self.data,headers=self.headers);self.assertEqual(r.status_code,200);self.store.append.assert_not_called()
 def test_save_modified_recommendation_rejected(self):
  self.data.update(recommendation_sha256='a'*64,request_id='00000000-0000-4000-8000-000000000001');self.assertEqual(self.client.post('/api/energy-planning/plans',json=self.data,headers=self.headers).status_code,409);self.store.append.assert_not_called()
 def test_invalid_tariff_revision_rejected(self):
  self.data['tariff_ref']=dict(contract_id='lab',revision=True,document_sha256='a'*64);self.assertEqual(self.client.post('/api/energy-planning/simulate',json=self.data,headers=self.headers).status_code,400)
if __name__=='__main__':unittest.main()
