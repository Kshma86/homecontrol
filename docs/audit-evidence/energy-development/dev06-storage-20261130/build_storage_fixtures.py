"""Offline serialization of candidate storage service and current HA fanout recording."""
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import sys
source=Path(sys.argv[1]).resolve();output=Path(sys.argv[2])
if source.parent!=Path('/tmp') or not (source/'.hc-energy-input.json').is_file():raise ValueError('Use restored /tmp source')
sys.path.insert(0,str(source/'infra/backend'))
def guard(event,args):
    if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.posix_spawn','os.posix_spawnp'):raise RuntimeError('Offline builder forbids '+event)
sys.addaudithook(guard)
from tests.test_energy_storage import storage_payload,storage_samples,storage_wire_payload,BASE
from energy_power_balance import power_balance
cases=[]
def add(name,payload,now=100):
    cases.append(dict(id=name,payload=payload,monotonic_now=now,expected=power_balance(payload['input'],elapsed_seconds=now/1000) if payload['input'] else power_balance(None)))
add('synthetic_ac_charging',storage_payload()[0])
samples=storage_samples();samples['battery_charge']=replace(samples['battery_charge'],value=0);samples['battery_discharge']=replace(samples['battery_discharge'],value=900)
add('synthetic_ac_discharging',storage_payload(samples=samples)[0])
for name,changes in [('unknown_charge',dict(origin='unknown')),('missing_physical_time',dict(measured_at=None)),
    ('different_storage_time',dict(measured_at=BASE-timedelta(seconds=1))),('old_storage',dict(measured_at=BASE-timedelta(seconds=45))),
    ('invalid_latest_storage',dict(invalid=True)),('wrong_storage_point',dict(measurement_point='other'))]:
    samples=storage_samples();samples['battery_charge']=replace(samples['battery_charge'],**changes);add(name,storage_payload(samples=samples)[0])
samples=storage_samples();samples['battery_discharge']=replace(samples['battery_discharge'],value=100);add('bidirectional_conflict',storage_payload(samples=samples)[0])
samples=storage_samples();samples['production']=replace(samples['production'],origin='unknown');add('unknown_pv_valid_storage_grid',storage_payload(samples=samples)[0])
samples=storage_samples();samples['battery_charge']=None;add('missing_latest_storage',storage_payload(samples=samples)[0])
samples={r:replace(s,value=0) for r,s in storage_samples().items()};add('zero_idle',storage_payload(samples=samples)[0])
add('browser_expired',storage_payload()[0],38001)
add('storage_disabled',storage_payload(storage_enabled=False)[0])
add('current_ha_multiple_physical_points_unknown',storage_wire_payload()[0])
add('microsecond_clock',storage_payload(now=BASE+timedelta(seconds=2,microseconds=123456))[0])
output.write_text(json.dumps(dict(schema='hc.energy.storage.pipeline.v1',synthetic_physical_storage_and_pv=True,
    boundary='actual candidate service/adapters/recording; in-memory SQL fake, not PostgreSQL or HTTP',cases=cases),indent=2)+'\n')
print(json.dumps(dict(cases=len(cases),output=str(output))))
