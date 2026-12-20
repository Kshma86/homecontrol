"""Generate sanitized actual diagnostic service payloads; no PostgreSQL or physical claim."""
from datetime import timedelta
import json
from pathlib import Path
import sys
source=Path(sys.argv[1]).resolve();output=Path(sys.argv[2])
if source.parent!=Path('/tmp') or not (source/'.hc-energy-input.json').is_file():raise ValueError('Use restored direct /tmp source')
sys.path.insert(0,str(source/'infra/backend'))
def guard(event,args):
    if event in ('socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.posix_spawn','os.posix_spawnp'):raise RuntimeError('Offline builder forbids '+event)
sys.addaudithook(guard)
from tests.test_energy_readiness import readiness_payload,diagnostic_rows,current_wire_readiness,BASE
from tests.test_energy_site import FIXTURE
from tests.test_energy_storage import storage_configuration
from energy_site_contract import SiteConfiguration
from energy_readiness_service import EnergyReadinessService
cases=[]
def add(name,payload):
    expected=dict(state=payload['state'],counterInputs=False,powerInputs=False,commonTime=False,powerBalance=False,powerApiEnabled=False)
    if payload['state']=='inspected':
        s=payload['summary'];expected.update(counterInputs=s['counter_inputs_eligible'],powerInputs=s['power_inputs_eligible'],commonTime=s['common_physical_time'],powerBalance=s['power_balance_eligible'],powerApiEnabled=s['power_api_enabled'])
    cases.append(dict(id=name,payload=payload,expected=expected))
add('synthetic_eligible',readiness_payload()[0])
add('current_esp_ha_unknown_pv',current_wire_readiness())
add('near_power_expiry',readiness_payload(now=BASE+timedelta(seconds=39,microseconds=800000))[0])
rows=diagnostic_rows();rows[3]['sample']['measured_at']=(BASE+timedelta(microseconds=1)).isoformat()
add('different_microsecond_power_times',readiness_payload(rows=rows)[0])
rows=diagnostic_rows();next(r for r in rows if r['role']=='grid_export' and r['kind']=='power')['sample']['value']='4'
add('contradictory_balance',readiness_payload(rows=rows)[0])
add('power_feature_disabled',readiness_payload(power_enabled=False)[0])
add('disabled',EnergyReadinessService(lambda *a:None,now=lambda:BASE+timedelta(seconds=2)).build())
add('unconfigured',EnergyReadinessService(lambda *a:[],enabled=True,now=lambda:BASE+timedelta(seconds=2)).build())
add('unsupported_profile',readiness_payload(storage_configuration(),[])[0])
add('power_bindings_unconfigured',readiness_payload(SiteConfiguration.parse(FIXTURE))[0])
for name,changes in [('stale_latest',dict(measured_at=(BASE-timedelta(seconds=50)).isoformat())),('retained_latest',dict(retained=True)),('mismatched_source',dict(source_id='other'))]:
    rows=diagnostic_rows();rows[3]['sample'].update(changes);add(name,readiness_payload(rows=rows)[0])
rows=diagnostic_rows();rows[0]['sample']=None;add('missing_latest',readiness_payload(rows=rows)[0])
add('microsecond_server_clock',readiness_payload(now=BASE+timedelta(seconds=2,microseconds=123456))[0])
rows=diagnostic_rows()
for row in rows:row['sample']['value']='0'
add('measured_zero',readiness_payload(rows=rows)[0])
output.write_text(json.dumps(dict(schema='hc.energy.readiness.references.v1',synthetic=True,boundary='actual candidate service with SQL-boundary fake; not HTTP/DB/physical acceptance',cases=cases),indent=2)+'\n')
print(json.dumps(dict(cases=len(cases),output=str(output))))
