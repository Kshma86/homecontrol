import copy,unittest
from unittest.mock import MagicMock,patch
from flask import Flask
from energy_forecast import project
from energy_optimizer import optimize,readiness
from energy_manager import new_session,advance
from energy_workbench_api import workflow,install
from test_energy_workbench import draft,context,history,NOW

def document():
 d=draft();d['timing'].update(min_on_seconds=None,max_on_seconds=None,min_off_seconds=None,max_off_seconds=None,required_run_seconds=1800)
 d['control']=dict(can_start=False,can_stop=False,interruptible=False,ack_timeout_seconds=None);d['comfort_note']=d['safety_note']=None
 return d

def calculate(doc=None,ctx=None,fc=None):return optimize(doc or document(),ctx or context(),fc or project(history(),now=NOW),now=NOW,planning_only=True)
class PlanningTests(unittest.TestCase):
 def test_no_switch_permission_or_relay_durations_required(self):
  p=calculate();self.assertEqual(p['status'],'ready');self.assertTrue(p['planning_only']);self.assertFalse(p['execution_eligible']);self.assertFalse(p['can_create_session']);self.assertFalse(p['can_issue_energy_commands'])
 def test_running_pc_with_unknown_transition_can_be_modelled(self):
  c=context();c['observation'].update(is_on=True,last_changed_at=None,last_changed_earliest_at=None);self.assertEqual(calculate(ctx=c)['status'],'ready')
 def test_missing_stale_state_is_not_required_for_energy_calculation(self):
  c=context();c['observation']=None;self.assertEqual(calculate(ctx=c)['status'],'ready')
 def test_measurement_only_appliance_needs_no_command_adapter(self):
  c=context();c['profile'].update(kind='measurement_only',switch_mapping=False,switch_command_supported=False);self.assertEqual(calculate(ctx=c)['status'],'ready')
 def test_existing_domain_is_not_taken_over_or_its_window_used_as_task_window(self):
  c=context();c['profile']['existing_automation']=['always_on','process:example'];c['profile']['existing_policy'].update(window_start='23:00',window_end='23:01');before=copy.deepcopy(c)
  p=calculate(ctx=c);self.assertEqual(p['status'],'ready');self.assertFalse(p['existing_switch_policy_applied']);self.assertEqual(c,before)
 def test_task_window_and_fixed_duration_are_respected(self):
  from energy_consumer_simulation import instant
  p=calculate();d=document()
  self.assertTrue(all(instant(d['timing']['earliest_start'])<=instant(row['start'])<instant(row['end'])<=instant(d['timing']['deadline']) and (instant(row['end'])-instant(row['start'])).total_seconds()==1800 for row in p['candidates']))
 def test_missing_forecast_still_blocks(self):self.assertEqual(calculate(fc=project([],now=NOW))['status'],'insufficient_data')
 def test_unknown_power_still_requires_input(self):
  d=document();d['power']=dict(basis='unknown',watts=None,uncertainty_w=None);self.assertIn('power_estimate_required',calculate(doc=d)['reasons'])
 def test_unknown_run_still_requires_input(self):
  d=document();d['timing']['required_run_seconds']=None;self.assertIn('timing.required_run_seconds',calculate(doc=d)['reasons'])
 def test_inventory_identity_is_required(self):
  c=context();c['profile']=None;self.assertIn('inventory_unavailable',calculate(ctx=c)['reasons'])
 def test_state_refresh_does_not_change_planning_recommendation_identity(self):
  c=context();first=calculate(ctx=c);c['observation']=None;self.assertEqual(first['recommendation_sha256'],calculate(ctx=c)['recommendation_sha256'])
 def test_planning_result_cannot_create_live_or_shadow_control_session(self):
  for mode in ('live','shadow'):
   with self.assertRaisesRegex(ValueError,'planning_only_cannot_create_control_session'):new_session(calculate(),867,mode=mode,now=NOW)
 def test_forged_planning_session_cannot_emit_start_or_stop_intent(self):
  for state in ('planned','running','stop_intent'):
   value=advance(dict(planning_only=True,state=state,revision=0),{},now=NOW,approved=True,domain_ok=True)
   self.assertEqual(value['state'],'blocked');self.assertIsNone(value['command_intent'])
 def test_switching_path_keeps_existing_controls_required(self):
  p=optimize(document(),context(),project(history(),now=NOW),now=NOW);self.assertEqual(p['status'],'insufficient_data')
class ApiTests(unittest.TestCase):
 def client(self):
  app=Flask(__name__);drafts=MagicMock();drafts.history.return_value=dict(revisions=[dict(revision=1,document=document())]);events=MagicMock();events.history.return_value=[];events.replay.return_value=None
  app.register_blueprint(workflow(drafts,lambda entity:context(),lambda:project(history(),now=NOW),events,lambda *args:'test-operator',clock=lambda:NOW,planning_only=True))
  return app.test_client(),events
 def test_http_simulation_can_only_return_nonexecuting_plan(self):
  client,_=self.client();fc=project(history(),now=NOW);r=client.post('/api/energy-workbench/consumers/867/simulate',json=dict(revision=1,forecast_sha256=fc['forecast_sha256'],reviewed_policy_sha256=None));self.assertEqual(r.status_code,200);self.assertTrue(r.json['simulation']['planning_only'])
 def test_http_planning_archive_cannot_create_control_session(self):
  client,events=self.client();p=calculate();events.history.return_value=[dict(kind='recommendation',document=p)]
  r=client.post('/api/energy-workbench/consumers/867/sessions',json=dict(recommendation_sha256=p['recommendation_sha256'],expected_event_revision=1,request_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'))
  self.assertEqual(r.status_code,400);self.assertEqual(r.json['error'],'planning_only_cannot_create_control_session');events.append.assert_not_called()
 def test_planning_install_also_rejects_sessions_from_old_archives(self):
  client,events=self.client();p=calculate();p.pop('planning_only');p.pop('execution_eligible');events.history.return_value=[dict(kind='recommendation',document=p)]
  r=client.post('/api/energy-workbench/consumers/867/sessions',json=dict(recommendation_sha256=p['recommendation_sha256'],expected_event_revision=1,request_id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'))
  self.assertEqual(r.status_code,400);events.append.assert_not_called()
 def test_request_cannot_opt_out_of_server_planning_mode(self):
  client,_=self.client();self.assertEqual(client.post('/api/energy-workbench/consumers/867/simulate',json=dict(revision=1,forecast_sha256='a'*64,reviewed_policy_sha256=None,planning_only=False)).status_code,400)
 def test_planner_capability_does_not_grant_switching(self):
  app=Flask(__name__);app.register_blueprint(workflow(None,None,None,None,lambda *args:'test-operator',pilot=object(),planning_only=True))
  data=app.test_client().get('/api/energy-workbench/capabilities').json
  self.assertFalse(data['can_issue_energy_commands']);self.assertFalse(data['can_create_control_session']);self.assertTrue(data['pilot_control_available'])
 def test_production_install_enables_planning_only_by_default(self):
  import energy_workbench_api as api
  app=Flask(__name__)
  with patch.object(api,'workflow',wraps=api.workflow) as spy:
   install(app,db=MagicMock(),get_bindings=MagicMock(),environ=dict(ENERGY_WORKBENCH_ENABLED='1',ENERGY_CONSUMER_OPERATOR_MODE='legacy_shared'))
  self.assertIs(spy.call_args.kwargs['planning_only'],True)
if __name__=='__main__':unittest.main()
