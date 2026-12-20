import copy,unittest,time
from datetime import datetime,timedelta,timezone
from unittest.mock import MagicMock
from flask import Flask
from energy_forecast import project
from energy_joint_optimizer import joint_optimize,compiled_slots,score
from energy_workbench_api import workflow
from energy_consumer_integration import shared_operator
from energy_manager import new_session
from test_energy_workbench import draft,context
NOW='2026-12-05T08:00:00+00:00'
def forecast():
 history=[];anchor=datetime.fromisoformat(NOW)
 for i in range(-72,0):
  start=anchor+timedelta(hours=i);h=start.hour;value=1 if h in (8,9) else 0
  history.append(dict(start=start.isoformat(),end=(start+timedelta(hours=1)).isoformat(),**{k:dict(kwh=0 if k in ('grid_import','household') else value,coverage=1) for k in ('grid_import','grid_export','production','household')}))
 return project(history,now=NOW)
def consumer(entity,run=3600,watts=1000,uncertainty=0):
 d=draft();d['power']=dict(basis='estimated',watts=watts,uncertainty_w=uncertainty)
 d['timing'].update(required_run_seconds=run,earliest_start=NOW,deadline='2026-12-05T10:00:00Z',min_on_seconds=None,max_on_seconds=None,min_off_seconds=None,max_off_seconds=None)
 d['control']=dict(can_start=False,can_stop=False,interruptible=False,ack_timeout_seconds=None)
 c=context(NOW);c['profile'].update(entity_id=entity,name='Load '+str(entity),existing_automation=['always_on']);c['observation']['is_on']=True
 return dict(entity_id=entity,revision=1,document=d,context=c)
def solve(items=None,f=None):return joint_optimize(items or [consumer(7),consumer(8)],f or forecast(),now=NOW)
class JointTests(unittest.TestCase):
 def test_export_is_not_used_twice(self):
  r=solve();self.assertEqual(r['status'],'ready');self.assertEqual(r['baseline']['additional_import_kwh'],1);self.assertEqual(r['recommended']['additional_import_kwh'],0);self.assertEqual(r['recommended']['lost_export_kwh'],2);self.assertEqual(r['recommended']['load_kwh'],2)
 def test_same_service_and_exhaustive_search(self):
  r=solve();self.assertEqual(r['scenarios_checked'],25);self.assertEqual(r['baseline']['load_kwh'],r['recommended']['load_kwh']);self.assertEqual([x['start'] for x in r['recommended']['runs']],['2026-12-05T08:00:00+00:00','2026-12-05T09:00:00+00:00'])
 def test_input_order_does_not_change_recommendation(self):
  a=solve();b=solve([consumer(8),consumer(7)]);self.assertEqual(a,b)
 def test_high_power_is_combined_not_independently_allocated(self):
  r=solve([consumer(7,uncertainty=500),consumer(8,uncertainty=500)]);self.assertEqual(r['recommended']['high_power_additional_import_kwh'],1);self.assertEqual(r['baseline']['peak_additional_w'],2000);self.assertEqual(r['recommended']['peak_additional_w'],1000)
 def test_no_fake_reduction_when_export_cannot_help(self):
  f=forecast()
  for slot in f['slots']:slot['grid_export']['kwh']=0
  r=solve(f=f);self.assertEqual(r['recommended']['additional_import_kwh'],2);self.assertEqual(r['estimated_import_reduction_kwh'],0)
 def test_partial_hour_and_non_grid_run_duration_conserve_energy(self):
  r=solve([consumer(7,run=1001,watts=123),consumer(8,run=1201,watts=345)])
  for plan in [r['baseline'],r['recommended']]:
   expected=(1001*123+1201*345)/3600000
   self.assertAlmostEqual(plan['load_kwh'],expected);self.assertAlmostEqual(plan['additional_import_kwh']+plan['lost_export_kwh'],expected)
 def test_each_consumer_window_respected(self):
  a,b=consumer(7),consumer(8);b['document']['timing']['earliest_start']='2026-12-05T09:00:00Z'
  r=solve([a,b]);self.assertEqual(r['recommended']['runs'][1]['start'],'2026-12-05T09:00:00+00:00')
 def test_missing_power_blocks_whole_group(self):
  a,b=consumer(7),consumer(8);b['document']['power']=dict(basis='unknown',watts=None,uncertainty_w=None)
  r=solve([a,b]);self.assertEqual(r['status'],'insufficient_data');self.assertIsNone(r['recommended']);self.assertEqual(len(r['consumers']),2)
 def test_stale_forecast_and_expired_windows_have_no_plan(self):
  f=forecast();f['stale']=True;self.assertEqual(solve(f=f)['status'],'insufficient_data')
  a,b=consumer(7),consumer(8)
  for x in [a,b]:x['document']['timing'].update(earliest_start='2026-12-04T08:00:00Z',deadline='2026-12-04T10:00:00Z')
  self.assertEqual(solve([a,b])['status'],'insufficient_data')
 def test_unknown_grid_is_not_zero(self):
  f=forecast()
  for slot in f['slots']:slot['grid_import']=None
  r=solve(f=f);self.assertIsNone(r['recommended'])
 def test_bad_forecast_shape_and_overlaps_refused(self):
  for transform in [lambda f:f['slots'].pop(),lambda f:f['slots'].__setitem__(1,f['slots'][0]),lambda f:f['slots'][0]['grid_import'].update(kwh=-1),lambda f:f['slots'][0]['grid_export'].update(kwh=True)]:
   f=forecast();transform(f)
   with self.assertRaises(ValueError):solve(f=f)
 def test_duplicate_or_more_than_two_consumers_refused(self):
  for items in [[consumer(7)],[consumer(7)]*2,[consumer(7),consumer(8),consumer(9)]]:
   with self.assertRaises(ValueError):solve(items)
 def test_identity_mismatch_refused(self):
  a=consumer(7);a['context']['profile']['entity_id']=99
  with self.assertRaises(ValueError):solve([a,consumer(8)])
 def test_never_authorizes_control_or_savings(self):
  r=solve()
  for key in ['execution_eligible','can_create_session','can_issue_energy_commands','physical_balance_verified']:self.assertIs(r[key],False)
  self.assertIsNone(r['actual_savings_kwh']);self.assertIsNone(r['actual_savings_huf'])
  with self.assertRaisesRegex(ValueError,'planning_only'):new_session(r,7,mode='live',now=NOW)
 def test_inputs_not_mutated(self):
  items=[consumer(7),consumer(8)];f=forecast();before=copy.deepcopy((items,f));solve(items,f);self.assertEqual((items,f),before)
 def test_full_horizon_is_bounded_and_exhaustive(self):
  a,b=consumer(7,run=1),consumer(8,run=1)
  for x in [a,b]:x['document']['timing']['deadline']='2026-12-06T08:00:00Z'
  start=time.monotonic();r=solve([a,b]);elapsed=time.monotonic()-start
  self.assertEqual(r['scenarios_checked'],9216);self.assertLess(elapsed,10)
class ApiTests(unittest.TestCase):
 def client(self,authorize=None,planning=True):
  self.items={i:consumer(i) for i in (7,8)};self.drafts=MagicMock();self.events=MagicMock();self.current=forecast()
  self.drafts.history.side_effect=lambda i,limit:dict(revisions=[dict(revision=1,document=self.items[i]['document'])])
  app=Flask(__name__);app.register_blueprint(workflow(self.drafts,lambda i:self.items[i]['context'],lambda:self.current,self.events,authorize or (lambda *a:'operator'),clock=lambda:NOW,planning_only=planning))
  return app.test_client()
 def body(self):return dict(consumers=[dict(entity_id=7,revision=1),dict(entity_id=8,revision=1)],forecast_sha256=self.current['forecast_sha256'])
 def test_real_post_reads_only_and_keeps_control_disabled(self):
  c=self.client();r=c.post('/api/energy-workbench/joint/simulate',json=self.body());self.assertEqual(r.status_code,200);self.assertEqual(r.json['simulation']['status'],'ready');self.assertEqual(r.headers['Cache-Control'],'no-store');self.events.append.assert_not_called();self.events.history.assert_not_called()
 def test_requires_saved_revision_and_forecast(self):
  for field in ['revision','forecast']:
   c=self.client();body=self.body()
   if field=='revision':body['consumers'][0]['revision']=2
   else:body['forecast_sha256']='bad'
   self.assertEqual(c.post('/api/energy-workbench/joint/simulate',json=body).status_code,409)
 def test_both_participants_authorized(self):
  calls=[]
  def auth(entity,action):
   calls.append((entity,action));return None if entity==8 else 'operator'
  c=self.client(authorize=auth);self.assertEqual(c.post('/api/energy-workbench/joint/simulate',json=self.body()).status_code,403);self.assertIn((7,'simulate'),calls);self.assertIn((8,'simulate'),calls)
 def test_shared_operator_origin_guard(self):
  c=self.client(authorize=shared_operator);self.assertEqual(c.post('/api/energy-workbench/joint/simulate',json=self.body()).status_code,403)
  r=c.post('/api/energy-workbench/joint/simulate',json=self.body(),headers={'Origin':'http://localhost','X-HC-Constraint-Editor':'1'});self.assertEqual(r.status_code,200)
 def test_input_fields_and_duplicates_strict(self):
  c=self.client()
  for edit in [lambda b:b.update(extra=1),lambda b:b['consumers'][0].update(entity_id=True),lambda b:b['consumers'][0].update(watts=1),lambda b:b['consumers'][1].update(entity_id=7),lambda b:b['consumers'].append(dict(entity_id=9,revision=1))]:
   body=self.body();edit(body);self.assertEqual(c.post('/api/energy-workbench/joint/simulate',json=body).status_code,400)
 def test_planning_mode_required(self):
  c=self.client(planning=False);self.assertEqual(c.post('/api/energy-workbench/joint/simulate',json=self.body()).status_code,400)
 def test_concurrent_draft_update_detected_after_search(self):
  c=self.client();calls={7:0,8:0}
  def history(i,limit):calls[i]+=1;return dict(revisions=[dict(revision=2 if calls[i]>1 else 1,document=self.items[i]['document'])])
  self.drafts.history.side_effect=history
  self.assertEqual(c.post('/api/energy-workbench/joint/simulate',json=self.body()).status_code,409)
if __name__=='__main__':unittest.main()
