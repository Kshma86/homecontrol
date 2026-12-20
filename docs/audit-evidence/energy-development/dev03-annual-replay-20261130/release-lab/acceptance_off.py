"""The intended first rollout: defaults off, existing P1 path remains live."""
import copy,json,time,urllib.request,urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
import psycopg
from paho.mqtt.publish import single
from tests.test_energy_site import WIRE,FIXTURE
http_count=0
ADMIN='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test'
def get(path):
 global http_count
 http_count+=1
 try:r=urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=8)
 except urllib.error.HTTPError as exc:r=exc
 with r:return r.status,json.load(r)
def sql(query):
 with psycopg.connect(ADMIN,autocommit=True) as conn:return conn.execute(query).fetchone()[0]
for _ in range(120):
 try:
  if get('/health/ready')[0]==200:break
 except OSError:pass
 time.sleep(.1)
else:raise AssertionError('Off rollout did not become ready')
for endpoint in ('energy-readiness','energy-power','energy-balance'):
 status,body=get('/api/power-wall/'+endpoint);assert status==200 and body['state']=='disabled',body
assert sql('select count(*) from hc.energy_site_revision')==0
assert sql('select count(*) from hc.energy_site_sample')==0
data=copy.deepcopy(WIRE['esp']);data['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W'
single(FIXTURE['sources'][0]['topic'],json.dumps(data),qos=1,hostname='127.0.0.1',port=1883)
for _ in range(80):
 if sql('select count(*) from hc.utility_p1_provenance')==1:break
 time.sleep(.1)
else:raise AssertionError('P1 provenance did not commit while site disabled')
assert sql('select count(*) from hc.energy_site_sample')==0
assert sql("select origin='measured' and authentication='unknown' from hc.utility_p1_provenance limit 1")
print(json.dumps(dict(ok=True,check_count=3,http_requests=http_count,checks=[{'name':'default_disabled_routes','ok':True},{'name':'no_site_activation','ok':True},{'name':'legacy_p1_continues','ok':True}],production_changed=False)))
