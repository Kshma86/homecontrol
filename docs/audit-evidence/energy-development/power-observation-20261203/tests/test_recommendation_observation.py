import copy,unittest
from unittest.mock import MagicMock
from flask import Flask
from energy_recommendation_observation import RecommendationObservation
from energy_outcome import ConsumptionEvidence
from energy_workbench_api import workflow
START='2026-12-03T10:00:00Z';END='2026-12-03T10:30:00Z';NOW='2026-12-03T11:00:00Z';SHA='a'*64

def plan():return dict(recommendation_sha256=SHA,recommended=dict(start=START,end=END,load_kwh=.064))
def evidence(entity,start,end,*,metric_key):return dict(known_energy_kwh=0 if metric_key=='energy_kwh' else .08,covered_seconds=1800,partial=False,rows=2,issues=[])
class ObservationTests(unittest.TestCase):
 def report(self,provider=evidence,clock=NOW):return RecommendationObservation(provider,lambda:clock)(123,plan())
 def test_two_independent_channels_and_true_zero(self):
  r=self.report();self.assertEqual(r['channels'][0]['known_energy_kwh'],0);self.assertEqual(r['channels'][1]['known_energy_kwh'],.08);self.assertFalse(r['channels'][0]['estimated']);self.assertTrue(r['channels'][1]['estimated']);self.assertIsNone(r['actual_savings_kwh']);self.assertFalse(r['task_execution_verified'])
 def test_future_period_is_pending_without_querying(self):
  provider=MagicMock();r=self.report(provider,'2026-12-03T10:15:00Z');provider.assert_not_called();self.assertFalse(r['period_complete']);self.assertTrue(all(c['state']=='pending' and c['known_energy_kwh'] is None for c in r['channels']))
 def test_missing_is_not_zero(self):
  r=self.report(lambda *a,**kw:dict(known_energy_kwh=None,covered_seconds=0,rows=0,issues=[]));self.assertTrue(all(c['state']=='no_data' and c['known_energy_kwh'] is None for c in r['channels']))
 def test_partial_is_not_scaled_to_full_run(self):
  r=self.report(lambda *a,**kw:dict(known_energy_kwh=.01,covered_seconds=60,rows=2,issues=['counter_reset']));self.assertEqual(r['channels'][0]['state'],'partial');self.assertEqual(r['channels'][0]['known_energy_kwh'],.01);self.assertAlmostEqual(r['channels'][0]['coverage_ratio'],1/30)
 def test_full_period_is_distinct_from_partial(self):self.assertTrue(all(c['state']=='complete' for c in self.report()['channels']))
 def test_invalid_coverage_is_rejected(self):
  for covered in (-1,1801,True,float('nan')):
   with self.subTest(covered=covered),self.assertRaises(ValueError):self.report(lambda *a,**kw:dict(known_energy_kwh=1,covered_seconds=covered))
 def test_energy_requires_coverage(self):
  with self.assertRaises(ValueError):self.report(lambda *a,**kw:dict(known_energy_kwh=0,covered_seconds=0))
 def test_missing_energy_cannot_have_coverage(self):
  with self.assertRaises(ValueError):self.report(lambda *a,**kw:dict(known_energy_kwh=None,covered_seconds=100))
 def test_negative_or_nonfinite_energy_is_rejected(self):
  for value in (-1,float('inf'),True):
   with self.subTest(value=value),self.assertRaises(ValueError):self.report(lambda *a,**kw:dict(known_energy_kwh=value,covered_seconds=100))
 def test_counter_calls_are_bound_to_plan_period(self):
  calls=[]
  def read(*args,**kwargs):calls.append((args,kwargs));return evidence(*args,**kwargs)
  self.report(read);self.assertEqual(calls,[((123,START,END),dict(metric_key='energy_kwh')),((123,START,END),dict(metric_key='energy_calc_kwh'))])
 def test_period_limit_applies_before_reads(self):
  p=plan();p['recommended']['end']='2026-12-04T10:00:00Z';read=MagicMock()
  with self.assertRaises(ValueError):RecommendationObservation(read,lambda:NOW)(123,p)
  read.assert_not_called()
class CounterProviderTests(unittest.TestCase):
 def test_unknown_metric_rejected_before_connection(self):
  connection=MagicMock()
  with self.assertRaisesRegex(ValueError,'outcome_metric'):ConsumptionEvidence(connection,lambda:NOW)(123,START,END,metric_key='other')
  connection.assert_not_called()
 def test_metric_is_parameterized_and_only_reads(self):
  conn=MagicMock();conn.__enter__.return_value=conn;conn.execute.return_value.fetchall.return_value=[]
  result=ConsumptionEvidence(lambda:conn,lambda:NOW)(123,START,END,metric_key='energy_calc_kwh')
  self.assertIsNone(result['known_energy_kwh']);sql,args=conn.execute.call_args.args;self.assertIn('key=%s',sql);self.assertEqual(args[1],'energy_calc_kwh');self.assertIn('read only',conn.execute.call_args_list[0].args[0])
 def test_future_native_consumer_call_remains_nonquerying(self):
  connection=MagicMock();r=ConsumptionEvidence(connection,lambda:'2026-12-03T10:15:00Z')(123,START,END);self.assertEqual(r['reason'],'run_period_not_completed');connection.assert_not_called()
class ApiTests(unittest.TestCase):
 def client(self,provider=True,deny=False):
  app=Flask(__name__);events=MagicMock();events.history.return_value=[dict(kind='recommendation',revision=7,document=plan())]
  def authorize(*a):
   if deny:raise PermissionError()
   return 'test-operator'
  app.register_blueprint(workflow(None,None,None,events,authorize,planning_only=True,recommendation_observation=RecommendationObservation(evidence,lambda:NOW) if provider else None))
  return app.test_client(),events
 def path(self,sha=SHA):return '/api/energy-workbench/consumers/123/recommendations/'+sha+'/observation'
 def test_actual_get_uses_pinned_archive_only(self):
  client,events=self.client();r=client.get(self.path());self.assertEqual(r.status_code,200);self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertEqual(r.json['report']['recommendation_revision'],7);events.append.assert_not_called();events.history.assert_called_once_with(123,limit=100)
 def test_method_is_read_only(self):self.assertEqual(self.client()[0].post(self.path()).status_code,405)
 def test_unknown_archive_is_rejected(self):self.assertEqual(self.client()[0].get(self.path('b'*64)).status_code,400)
 def test_arbitrary_period_query_is_rejected(self):self.assertEqual(self.client()[0].get(self.path()+'?start='+START).status_code,400)
 def test_invalid_hash_is_rejected(self):self.assertEqual(self.client()[0].get(self.path('bad')).status_code,400)
 def test_disabled_provider_is_explicit(self):self.assertFalse(self.client(provider=False)[0].get(self.path()).json['available'])
 def test_authorization_remains_required(self):self.assertEqual(self.client(deny=True)[0].get(self.path()).status_code,403)
if __name__=='__main__':unittest.main()
