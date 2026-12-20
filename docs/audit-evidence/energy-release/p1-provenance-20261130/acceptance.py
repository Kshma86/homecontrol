import concurrent.futures,json,time,urllib.request,urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import psycopg
from paho.mqtt.publish import single

def get(path):
    start=time.monotonic()
    try:r=urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=30)
    except urllib.error.HTTPError as exc:r=exc
    with r:
        raw=r.read();body=json.loads(raw) if r.headers.get_content_type()=='application/json' else raw.decode()
        return r.status,body,time.monotonic()-start

def wait(callback,timeout=45):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            value=callback()
            if value:return value
        except OSError:pass
        time.sleep(.2)
    raise AssertionError('Acceptance deadline exceeded')

wait(lambda:get('/health/ready')[0]==200)
status,health,_=get('/health/workers');assert status==200 and not health.get('missing_workers') and not health.get('stalled_or_dead_workers'),health
paths=['/api/power-wall/energy-history?refresh=1','/api/utility/p1/phases?period=24h','/api/utility/saldo?refresh=1']
responses={}
for path in paths:
    status,body,seconds=get(path);assert status==200,(path,status,body)
    responses[path]={'seconds':seconds,'bytes':len(json.dumps(body)),'data_quality_present':'data_quality' in body or any('data_quality' in x for x in body.get('series',[]))}
    assert seconds<15,(path,seconds)
fixture=json.loads(Path('/src/infra/backend/tests/fixtures/energy_adapters_v1.json').read_text())['esp']
fixture['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
single('homecontrol/tele/p1/esp-p1-1/telemetry',json.dumps(fixture),qos=1,hostname='127.0.0.1')
dsn='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test'
def recorded():
    with psycopg.connect(dsn) as c:return c.execute('select count(*) from hc.utility_p1_provenance').fetchone()[0]>50000
wait(recorded)
snapshot=get('/api/utility/p1');assert snapshot[0]==200,snapshot
assert snapshot[1]['provenance']['origin']=='measured',snapshot[1]
assert snapshot[1]['provenance']['authentication']=='unknown'
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    results=list(pool.map(lambda n:get(paths[n%3]),range(12)))
assert all(r[0]==200 for r in results)
latencies=sorted(r[2] for r in results)
assert max(latencies)<15,latencies
assert get('/health/ready')[0]==200
print(json.dumps(dict(ok=True,real_wsgi=True,mqtt_recording=True,origin_preserved=True,publisher_not_promoted=True,endpoint_results=responses,concurrency=4,requests=12,latencies_seconds=latencies)))
