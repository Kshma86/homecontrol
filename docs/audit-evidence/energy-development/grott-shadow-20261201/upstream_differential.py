"""Synthetic differential checks against pinned upstream decoder; no real MQTT."""
import ast,contextlib,io,json,sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path[:0]=['/shadow','/shadow/tests','/upstream']
import grottdata
from grott_shadow import Binding,decode_frame
from fixtures import BASE,frame
up=Path('/upstream');module=ast.parse((up/'grottconf.py').read_text());profiles=json.loads((up/'T06NNNNXMOD.json').read_text())
for node in ast.walk(module):
 if isinstance(node,ast.Assign) and any(isinstance(t,ast.Attribute) and t.attr=='recorddict9' for t in node.targets):profiles.update(ast.literal_eval(node.value))
def audit(event,args):
 if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system'):raise RuntimeError('external_io_forbidden')
sys.addaudithook(audit)
results=[]
for profile in ['T06NNNNXMOD','T06NNNNXTL3']:
 captured=[]
 conf=SimpleNamespace(verbose=False,trace=False,compat=False,invtype='mod' if profile.endswith('MOD') else 'tl3',invtypemap={},
  recorddict={profile:profiles[profile]},includeall=False,offset=6,gtime='auto',sendbuf=True,nomqtt=False,
  mqttinverterintopic=False,mqttmtopic=False,mqtttopic='test-only-memory',mqttip='not-used.invalid',mqttport=1,mqttretain=False,
  inverterid='test-only',pubauth=None,pvoutput=False,influx=False,extension=False)
 with patch.object(grottdata.publish,'single',side_effect=lambda *a,**kw:captured.append(json.loads(kw['payload']))),contextlib.redirect_stdout(io.StringIO()):
  grottdata.procdata(conf,frame(profile))
 assert len(captured)==1,'upstream_failed_to_decode_synthetic_profile'
 old=captured[0];new=decode_frame(frame(profile),binding=Binding(profile,'LABINV0001','LABLOG0001'),received_at=BASE)
 for out,key in [('output_power_w','pvpowerout'),('energy_today_kwh','pvenergytoday'),('lifetime_energy_kwh','pvenergytotal')]:assert old['values'][key]/10==new['metrics'][out]
 assert old['time']==new['source_time_original']
 results.append(dict(profile=profile,three_metrics_match=True,original_wall_time_matches=True))
print(json.dumps(dict(ok=True,evidence_kind='synthetic_differential_only',upstream_commit='fb52e2d4ff3065f60db45a7c2c82f2ad7e9f8463',profiles=results,real_mqtt_published=False,network_blocked_by_audit_hook=True,real_logger_compatibility_verified=False,cutover_allowed=False)))
