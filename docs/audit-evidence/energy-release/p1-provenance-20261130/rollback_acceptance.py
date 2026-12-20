import json,time,urllib.request,urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
import psycopg
from paho.mqtt.publish import single
from pathlib import Path
def get(path):
    try:r=urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=30)
    except urllib.error.HTTPError as exc:r=exc
    with r:return r.status,json.load(r)
for _ in range(200):
    try:
        if get('/health/ready')[0]==200:break
    except OSError:pass
    time.sleep(.2)
else:raise AssertionError('Old backend did not become ready')
for path in ('/api/power-wall/energy-history?refresh=1','/api/utility/p1/phases?refresh=1','/api/utility/saldo?refresh=1'):
    status,body=get(path);assert status==200,(path,status,body)
fixture=json.loads(Path('/src/infra/backend/tests/fixtures/energy_adapters_v1.json').read_text())['esp']
fixture['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
with psycopg.connect('postgresql://postgres@127.0.0.1/hc_energy_e2e_test',autocommit=True) as conn:
    before=conn.execute('select count(*) from hc.utility_p1_sample').fetchone()[0]
    evidence=conn.execute('select count(*) from hc.utility_p1_provenance').fetchone()[0]
    single('homecontrol/tele/p1/esp-p1-1/telemetry',json.dumps(fixture),qos=1,hostname='127.0.0.1')
    for _ in range(100):
        after=conn.execute('select count(*) from hc.utility_p1_sample').fetchone()[0]
        if after>before:break
        time.sleep(.1)
    assert after>before
    assert conn.execute('select count(*) from hc.utility_p1_provenance').fetchone()[0]==evidence
    assert conn.execute('select count(*) from hc.utility_p1_sample_with_provenance where provenance_version is null').fetchone()[0]>=200001
print(json.dumps(dict(ok=True,previous_images=True,new_schema_retained=True,old_writer_and_readers_work=True,evidence_preserved=True,unknown_legacy_preserved=True)))
