"""Serialize actual candidate service/adapter/ledger-boundary output; offline only."""
import copy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import sys

source=Path(sys.argv[1]).resolve();output=Path(sys.argv[2])
if source.parent != Path('/tmp') or not (source/'.hc-energy-input.json').is_file():
    raise ValueError('Use restored direct /tmp source')
sys.path.insert(0,str(source/'infra/backend'))
def guard(event,args):
    if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.posix_spawn','os.posix_spawnp'):
        raise RuntimeError('Offline fixture builder forbids '+event)
sys.addaudithook(guard)
from tests.test_energy_power import power_configuration,power_samples,service_payload,wire_service_payload,BASE
from energy_power_balance import power_balance
from energy_power_service import EnergyPowerService
cases=[]
def add(name,payload,monotonic_now=100):
    elapsed=monotonic_now/1000
    cases.append(dict(id=name,payload=payload,monotonic_now=monotonic_now,
        expected=power_balance(payload['input'],elapsed_seconds=elapsed) if payload['input'] else power_balance(None)))
add('synthetic_complete',service_payload()[0])
add('microsecond_server_clock',service_payload(now=BASE+timedelta(seconds=2,microseconds=123456))[0])
for name,changes in [('unknown_pv',dict(origin='unknown')),('unknown_time',dict(measured_at=None)),
    ('mismatched_physical_time',dict(measured_at=BASE-timedelta(seconds=1))),('late_old_measurement',dict(measured_at=BASE-timedelta(seconds=41))),
    ('bad_latest_pv',dict(invalid=True)),('wrong_device',dict(device_id='changed'))]:
    samples=power_samples();samples['production']=replace(samples['production'],**changes);add(name,service_payload(samples=samples)[0])
samples={k:replace(v,value=0) for k,v in power_samples().items()};add('synthetic_night_zero',service_payload(samples=samples)[0])
config=power_configuration(topology='storage');add('storage',service_payload(config,power_samples(config))[0])
add('browser_expired',service_payload()[0],38001)
add('current_esp_ha_wire_ledger',wire_service_payload()[0])
add('disabled',EnergyPowerService(lambda *a:None).build())
samples=power_samples();samples['production']=None;add('missing_latest',service_payload(samples=samples)[0])
output.write_text(json.dumps(dict(schema='hc.energy.power.pipeline.v1',synthetic_physical_pv=True,
    boundary='actual adapters/recording/service with in-memory SQL-boundary fake; not PostgreSQL or HTTP',cases=cases),indent=2)+'\n')
print(json.dumps(dict(cases=len(cases),output=str(output))))
