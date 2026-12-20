import importlib.util,tempfile,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('tested_wait',HERE/'deploy.py');a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
KEYS=('irrigation','solar_pump','scheduler','power_sessions')
def counts(value=0):return dict(zip(KEYS,[0,0,0,value]))
def active():return a.r.guard.ReleaseError('active_control_cycle',details=counts(1))
def engine():
 e=MagicMock();e.sql.return_value={'pilots':[]};return e
class WaitingTests(unittest.TestCase):
 def test_idle_returns_without_sleep(self):
  with patch.object(a.r.previous.Engine,'quiet',return_value=counts()):
   sleep=MagicMock();self.assertEqual(a.wait_idle(engine(),30,sleep=sleep),counts());sleep.assert_not_called()
 def test_waits_until_control_finishes(self):
  now=[0.];events=[]
  with patch.object(a.r.previous.Engine,'quiet',side_effect=[active(),active(),counts()]):
   def sleep(seconds):now[0]+=seconds
   result=a.wait_idle(engine(),45,clock=lambda:now[0],sleep=sleep,emit=events.append)
   self.assertEqual(result,counts());self.assertEqual(now[0],30);self.assertEqual(len(events),2);self.assertTrue(all(not e['off_sent'] for e in events))
 def test_timeout_bounded(self):
  now=[0.]
  with patch.object(a.r.previous.Engine,'quiet',side_effect=active()):
   def sleep(seconds):now[0]+=seconds
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'timeout'):a.wait_idle(engine(),16,clock=lambda:now[0],sleep=sleep,emit=lambda e:None)
   self.assertEqual(now[0],16)
 def test_zero_wait_does_not_send_or_sleep(self):
  with patch.object(a.r.previous.Engine,'quiet',side_effect=active()):
   sleep=MagicMock()
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'timeout'):a.wait_idle(engine(),0,sleep=sleep)
   sleep.assert_not_called()
 def test_invalid_bounds(self):
  for value in (-1,3601,True):
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'range'):a.wait_idle(engine(),value)
 def test_database_failure_does_not_wait(self):
  with patch.object(a.r.previous.Engine,'quiet',side_effect=a.r.guard.ReleaseError('database_failed')):
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'database_failed'):a.wait_idle(engine(),30)
 def test_malformed_control_state_does_not_wait(self):
  with patch.object(a.r.previous.Engine,'quiet',side_effect=a.r.guard.ReleaseError('active_control_cycle',details={'power_sessions':1})):
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'invalid'):a.wait_idle(engine(),30)
 def test_running_energy_pilot_aborts(self):
  e=engine();e.sql.return_value={'pilots':[dict(entity_id=867,state='running')]}
  with self.assertRaisesRegex(a.r.guard.ReleaseError,'pilot_not_settled'):a.wait_idle(e,30)
 def test_each_iteration_checks_pilot(self):
  e=engine();e.sql.side_effect=[{'pilots':[]},{'pilots':[dict(entity_id=867,state='running')]}]
  with patch.object(a.r.previous.Engine,'quiet',side_effect=active()):
   with self.assertRaisesRegex(a.r.guard.ReleaseError,'pilot_not_settled'):a.wait_idle(e,30,sleep=lambda _:None)
 def test_unknown_exception_not_swallowed(self):
  with patch.object(a.r.previous.Engine,'quiet',side_effect=ValueError('bad')):
   with self.assertRaises(ValueError):a.wait_idle(engine(),30)
class EntryTests(unittest.TestCase):
 def test_root_required_before_checks(self):
  with patch.object(a.os,'geteuid',return_value=1000),patch('sys.argv',['deploy.py','deploy','--accept-maintenance-window']),patch.object(a.r,'manifest') as m:
   self.assertEqual(a.main(),2);m.assert_not_called()
 def test_maintenance_required(self):
  with patch.object(a.os,'geteuid',return_value=0),patch('sys.argv',['deploy.py','deploy']),patch.object(a.r,'manifest') as m:
   self.assertEqual(a.main(),2);m.assert_not_called()
 def test_structure_only_cannot_deploy(self):
  with patch('sys.argv',['deploy.py','deploy','--structure-only']),patch.object(a.r,'manifest') as m:
   self.assertEqual(a.main(),2);m.assert_not_called()
 def test_preflight_has_no_wait_or_exec(self):
  with patch('sys.argv',['deploy.py','preflight','--structure-only']),patch.object(a.r.guard,'seal'),patch.object(a.r,'manifest',return_value={}),patch.object(a.r,'Engine',return_value=engine()),patch.object(a.r,'preflight',return_value={'ok':True}),patch.object(a,'wait_idle') as wait,patch.object(a.os,'execv') as execute:
   self.assertEqual(a.main(),0);wait.assert_not_called();execute.assert_not_called()
 def test_exec_only_after_wait(self):
  with tempfile.TemporaryDirectory() as name,patch('sys.argv',['deploy.py','deploy','--accept-maintenance-window']),patch.object(a.os,'geteuid',return_value=0),patch.object(a.r.guard,'seal'),patch.object(a.r,'manifest',return_value={}),patch.object(a.r,'Engine',return_value=engine()),patch.object(a.r,'preflight',return_value={'ok':True}),patch.object(a.r,'STATE',Path(name)),patch.object(a,'wait_idle') as wait,patch.object(a.os,'execv',side_effect=SystemExit(0)) as execute:
   with self.assertRaises(SystemExit):a.main()
   wait.assert_called_once();execute.assert_called_once();self.assertEqual(execute.call_args.args[1][-2:],['deploy','--accept-maintenance-window'])
 def test_failed_wait_never_executes(self):
  with tempfile.TemporaryDirectory() as name,patch('sys.argv',['deploy.py','deploy','--accept-maintenance-window']),patch.object(a.os,'geteuid',return_value=0),patch.object(a.r.guard,'seal'),patch.object(a.r,'manifest',return_value={}),patch.object(a.r,'Engine',return_value=engine()),patch.object(a.r,'preflight',return_value={'ok':True}),patch.object(a.r,'STATE',Path(name)),patch.object(a,'wait_idle',side_effect=a.r.guard.ReleaseError('idle_wait_timeout')),patch.object(a.os,'execv') as execute:
   self.assertEqual(a.main(),2);execute.assert_not_called()
if __name__=='__main__':unittest.main()
