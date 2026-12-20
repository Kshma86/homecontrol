import unittest
from datetime import datetime,timedelta
from test_energy_workbench import context,plan,NOW
from energy_manager import advance,new_session

class FreshnessTests(unittest.TestCase):
 def run_state(self,age=31,seconds=300,state='running',**changes):
  session=new_session(plan(),867,mode='live',now=NOW);session['state']=state
  now=datetime.fromisoformat(session['start'])+timedelta(seconds=seconds)
  ctx=context((now-timedelta(seconds=age)).isoformat());ctx['observation']['is_on']=True
  ctx['observation'].update(changes)
  return advance(session,ctx,now=now.isoformat(),approved=True,domain_ok=True)
 def test_31_seconds_waits_without_command(self):
  r=self.run_state();self.assertEqual(r['state'],'running');self.assertIsNone(r['command_intent'])
 def test_60_seconds_waits_without_command(self):self.assertEqual(self.run_state(60)['state'],'running')
 def test_90_seconds_is_last_wait(self):self.assertEqual(self.run_state(90)['state'],'running')
 def test_91_seconds_requires_operator(self):self.assertEqual(self.run_state(91)['state'],'unknown')
 def test_stale_off_is_not_waited_as_on(self):self.assertEqual(self.run_state(is_on=False)['state'],'unknown')
 def test_stale_manual_override_never_dispatches(self):
  r=self.run_state(manual_override_active=True);self.assertEqual(r['state'],'unknown');self.assertIsNone(r['command_intent'])
 def test_wrong_entity_cannot_wait(self):self.assertEqual(self.run_state(entity_id=999)['state'],'unknown')
 def test_start_ack_timeout_not_extended(self):self.assertEqual(self.run_state(state='start_intent')['state'],'unknown')
 def test_at_end_stale_does_not_send_off(self):
  r=self.run_state(seconds=3600);self.assertEqual(r['state'],'running');self.assertIsNone(r['command_intent'])
 def test_fresh_state_within_finish_grace_can_stop(self):
  r=self.run_state(age=0,seconds=3620);self.assertEqual(r['state'],'stop_intent');self.assertFalse(r['command_intent']['value'])
 def test_fresh_state_after_grace_cannot_send_late_off(self):
  r=self.run_state(age=0,seconds=3631);self.assertEqual(r['state'],'unknown');self.assertIsNone(r['command_intent'])
 def test_stale_state_after_grace_cannot_wait_forever(self):self.assertEqual(self.run_state(seconds=3631)['state'],'unknown')

if __name__=='__main__':unittest.main()
