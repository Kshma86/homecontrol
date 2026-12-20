import copy,importlib.util,json,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import MagicMock,patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('tested_launch',HERE/'deploy.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
NOW=datetime.fromisoformat('2026-12-03T20:20:00+00:00').timestamp()
def row(on=False,age=0,**changes):
 stamp=NOW-age
 value=dict(entity_id=867,state='unknown',intent_at='2026-12-02T21:42:36+00:00',enabled=False,manual_value=False,online=True,is_on=on,observed_at=datetime.fromtimestamp(stamp,timezone.utc).isoformat(),meta=dict(retained=False,recv_ts=stamp,topic_base='lab/second'))
 value.update(changes);return value
def payload(entity=867,enabled=False,manual=False,outdoor=4):return dict(ok=True,channels=[dict(slot='outdoor',entity_id=outdoor,enabled=True),dict(slot='second',entity_id=entity,enabled=enabled,manual_value=manual)])
def pc(on=True):return dict(ok=True,context=dict(observation=dict(is_on=on)),draft=dict(revision=1),history=[])
class EligibilityTests(unittest.TestCase):
 def test_no_unsettled_pilot_needs_no_command(self):self.assertIsNone(a.candidate([]))
 def test_exact_unknown_disabled_manual_off_candidate(self):self.assertEqual(a.candidate([row(on=True,age=300)])['entity_id'],867)
 def test_other_identity_rejected(self):
  with self.assertRaises(a.r.guard.ReleaseError):a.candidate([row(entity_id=4)])
 def test_active_pilot_not_cancelled(self):
  for state in ('running','start_intent','stop_intent','planned'):
   with self.assertRaises(a.r.guard.ReleaseError):a.candidate([row(state=state)])
 def test_online_and_known_state_required(self):
  for change in (dict(online=False),dict(is_on=None)):
   with self.assertRaises(a.r.guard.ReleaseError):a.candidate([row(**change)])
 def test_manual_on_or_enabled_schedule_not_changed(self):
  for change in (dict(enabled=True),dict(manual_value=True),dict(manual_value=None)):
   with self.assertRaises(a.r.guard.ReleaseError):a.candidate([row(**change)])
 def test_multiple_pilots_rejected(self):
  with self.assertRaises(a.r.guard.ReleaseError):a.candidate([row(),row(entity_id=123)])
 def test_changed_play_binding_rejected(self):
  for value in (payload(entity=123),payload(enabled=True),payload(manual=True)):
   with self.assertRaises(a.r.guard.ReleaseError):a.binding(value)
class OffTests(unittest.TestCase):
 def setup_engine(self,initial=None,confirmed=None):
  engine=MagicMock();engine.sql.side_effect=[dict(pilots=[initial or row(age=300)]),dict(pilots=[confirmed or row()])];return engine
 def http(self,*responses):return MagicMock(side_effect=responses or [payload(),pc(),payload(),payload(),pc()])
 def test_one_off_confirmed_before_original_gate(self):
  with tempfile.TemporaryDirectory() as name:
   engine=self.setup_engine();http=self.http();result=a.fresh_off(engine,Path(name),clock=lambda:NOW,sleep=lambda _:None,http=http)
   self.assertTrue(result['off_sent']);self.assertEqual(http.call_args_list[2].args,('/api/play/second/command',{'value':False}));self.assertEqual(len([c for c in http.call_args_list if len(c.args)==2]),1);self.assertEqual(json.loads((Path(name)/'launch-off-status.json').read_text())['phase'],'confirmed')
 def test_fresh_existing_off_needs_no_http(self):
  with tempfile.TemporaryDirectory() as name:
   engine=MagicMock();engine.sql.return_value=dict(pilots=[row()]);http=MagicMock();result=a.fresh_off(engine,Path(name),clock=lambda:NOW,http=http);self.assertFalse(result['off_sent']);http.assert_not_called()
 def test_http_timeout_records_intent_and_no_blind_retry(self):
  with tempfile.TemporaryDirectory() as name:
   state=Path(name);engine=self.setup_engine();http=self.http(payload(),pc(),TimeoutError('synthetic'))
   with self.assertRaises(TimeoutError):a.fresh_off(engine,state,clock=lambda:NOW,http=http)
   self.assertEqual(json.loads((state/'launch-off-status.json').read_text())['phase'],'intent')
   engine=MagicMock();engine.sql.return_value=dict(pilots=[row(on=True)]);http=MagicMock()
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'unconfirmed'):a.fresh_off(engine,state,clock=lambda:NOW,http=http)
   http.assert_not_called()
 def test_unconfirmed_off_wait_is_bounded_and_single_send(self):
  with tempfile.TemporaryDirectory() as name:
   engine=MagicMock();engine.sql.return_value=dict(pilots=[row(on=True,age=300)]);http=self.http(payload(),pc(),payload())
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'not_confirmed'):a.fresh_off(engine,Path(name),clock=lambda:NOW,sleep=lambda _:None,http=http)
   self.assertEqual(len([c for c in http.call_args_list if len(c.args)==2]),1)
 def test_retained_off_is_not_confirmation(self):
  with tempfile.TemporaryDirectory() as name:
   engine=MagicMock();r=row();r['meta']['retained']=True;engine.sql.side_effect=[dict(pilots=[row(age=300)])]+[dict(pilots=[r])]*15
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'not_confirmed'):a.fresh_off(engine,Path(name),clock=lambda:NOW,sleep=lambda _:None,http=self.http(payload(),pc(),payload()))
 def test_off_before_current_send_is_not_confirmation(self):
  with tempfile.TemporaryDirectory() as name:
   engine=MagicMock();engine.sql.side_effect=[dict(pilots=[row(age=300)])]+[dict(pilots=[row(age=1)])]*15
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'not_confirmed'):a.fresh_off(engine,Path(name),clock=lambda:NOW,sleep=lambda _:None,http=self.http(payload(),pc(),payload()))
 def test_pc_must_be_on_before_send(self):
  with tempfile.TemporaryDirectory() as name:
   http=self.http(payload(),pc(False))
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'pc_not_on'):a.fresh_off(self.setup_engine(),Path(name),clock=lambda:NOW,http=http)
   self.assertFalse(any(len(c.args)==2 for c in http.call_args_list))
 def test_first_light_change_rejected(self):
  with tempfile.TemporaryDirectory() as name:
   http=self.http(payload(),pc(),payload(),payload(outdoor=7))
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'first_light_changed'):a.fresh_off(self.setup_engine(),Path(name),clock=lambda:NOW,http=http)
 def test_pc_plan_change_rejected(self):
  with tempfile.TemporaryDirectory() as name:
   changed=pc();changed['draft']['revision']=2
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'pc_plan_changed'):a.fresh_off(self.setup_engine(),Path(name),clock=lambda:NOW,http=self.http(payload(),pc(),payload(),payload(),changed))
 def test_prior_unknown_send_can_be_resolved_by_newer_off(self):
  with tempfile.TemporaryDirectory() as name:
   state=Path(name);(state/'launch-off-status.json').write_text(json.dumps(dict(phase='intent',sent_at=NOW-1)));engine=MagicMock();engine.sql.return_value=dict(pilots=[row()]);http=MagicMock();result=a.fresh_off(engine,state,clock=lambda:NOW,http=http);self.assertFalse(result['off_sent']);http.assert_not_called();self.assertEqual(json.loads((state/'launch-off-status.json').read_text())['phase'],'confirmed')
class LaunchTests(unittest.TestCase):
 def test_other_control_stops_before_off(self):
  with tempfile.TemporaryDirectory() as name,patch.object(a.r,'preflight',return_value=dict(release_ready=True,quiet=dict(irrigation=1,solar_pump=0,scheduler=0,power_sessions=0))),patch.object(a,'fresh_off') as off:
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'other_active'):a.launch({},MagicMock(),Path(name))
   off.assert_not_called()
 def test_original_gate_and_deployer_used_after_off(self):
  with tempfile.TemporaryDirectory() as name,patch.object(a.r,'preflight',return_value=dict(release_ready=True,quiet=dict(irrigation=0,solar_pump=0,scheduler=0,power_sessions=0))),patch.object(a,'fresh_off',return_value={'off_sent':True}) as off,patch.object(a.r,'deploy',return_value=dict(ok=True)) as deploy:
   engine=MagicMock();engine.sql.return_value=dict(pilots=[row(age=300)]);a.launch({},engine,Path(name));off.assert_called_once();engine.quiet.assert_called_once();deploy.assert_called_once_with({},engine,Path(name))
 def test_previous_deploy_attempt_prevents_new_off(self):
  with tempfile.TemporaryDirectory() as name,patch.object(a,'fresh_off') as off:
   (Path(name)/'compose.before.json').write_text('old')
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'previous_attempt'):a.launch({},MagicMock(),Path(name))
   off.assert_not_called()
 def test_original_gate_failure_blocks_deploy(self):
  with tempfile.TemporaryDirectory() as name,patch.object(a.r,'preflight',return_value=dict(release_ready=True,quiet=dict(irrigation=0,solar_pump=0,scheduler=0,power_sessions=0))),patch.object(a,'fresh_off',return_value={}),patch.object(a.r,'deploy') as deploy:
   engine=MagicMock();engine.sql.return_value=dict(pilots=[]);engine.quiet.side_effect=a.r.guard.ReleaseError('active_control_cycle')
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'active_control_cycle'):a.launch({},engine,Path(name))
   deploy.assert_not_called()
 def test_deploy_requires_root_and_maintenance_acceptance(self):
  for uid,args in [(1000,['deploy.py','deploy','--accept-maintenance-window']),(0,['deploy.py','deploy'])]:
   with patch.object(a.os,'geteuid',return_value=uid),patch('sys.argv',args),patch.object(a.r,'manifest') as manifest:
    self.assertEqual(a.main(),2);manifest.assert_not_called()
 def test_structure_only_cannot_deploy(self):
  with patch('sys.argv',['deploy.py','deploy','--structure-only']),patch.object(a.r,'manifest') as manifest:
   self.assertEqual(a.main(),2);manifest.assert_not_called()
if __name__=='__main__':unittest.main()
