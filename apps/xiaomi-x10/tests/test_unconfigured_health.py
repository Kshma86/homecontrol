"""Exercise the actual unconfigured main loop across the 300-second grace period."""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from worker_health import WorkerHealth

class UnconfiguredHealthTest(unittest.TestCase):
 def test_waiting_for_config_remains_live_but_never_ready(self):
  tree=ast.parse((ROOT/'xiaomi_x10_bridge.py').read_text())
  main=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
  clock=[0.0];cycles=[];health=WorkerHealth(maximum=300,clock=lambda:clock[0])
  observations=[];health.start=lambda observe:observations.append(observe)
  dispatcher=SimpleNamespace(start=lambda:None,snapshot=lambda:dict(worker_alive=True,closed=False,last_loop_age_sec=0))
  class Finished(Exception):pass
  def sleep(seconds):
   self.assertEqual(seconds,60);clock[0]+=seconds
   status=health.snapshot(**observations[0]())
   self.assertTrue(status['live']);self.assertFalse(status['ready']);self.assertFalse(status['configured']);self.assertIsNone(status['last_success_age_sec'])
   cycles.append(status)
   if len(cycles)==8:raise Finished
  no_transport=Mock(side_effect=AssertionError('Unconfigured loop must not access the robot'))
  client=SimpleNamespace(is_connected=lambda:True,will_set=lambda *a,**k:None,connect_async=lambda *a:None,loop_start=lambda:None)
  ns=dict(CommandDispatcher=SimpleNamespace(configured=lambda *a,**k:dispatcher),run_command_worker=None,reject_queued_command=None,ConsumablesReader=lambda transport:object(),run_miio=no_transport,bridge_health=health,client=client,CONFIG=dict(robot_ip='',robot_token='',mqtt_host='127.0.0.1',mqtt_port=1883),on_connect=None,on_message=None,on_disconnect=None,topic=lambda s:s,publish=lambda *a,**k:None,publish_capture_status=lambda **k:None,time=SimpleNamespace(time=lambda:clock[0],sleep=sleep))
  exec(compile(ast.Module(body=[main],type_ignores=[]),'<actual X10 main>','exec'),ns)
  with self.assertRaises(Finished):ns['main']()
  self.assertGreater(clock[0],300);no_transport.assert_not_called()

if __name__=='__main__':unittest.main()
