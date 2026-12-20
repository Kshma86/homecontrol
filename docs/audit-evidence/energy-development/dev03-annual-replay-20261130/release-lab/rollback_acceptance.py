import copy,json,time,urllib.request,urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo
import psycopg
from paho.mqtt.publish import single
from tests.test_energy_site import WIRE,FIXTURE
DSN='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test'
for _ in range(100):
 try:
  with urllib.request.urlopen('http://127.0.0.1:5000/health/ready',timeout=5) as r:
   if r.status==200:break
 except (OSError,urllib.error.HTTPError):pass
 time.sleep(.1)
else:raise AssertionError('Old image rollback unready')
with psycopg.connect(DSN,autocommit=True) as conn:before=conn.execute('select count(*) from hc.utility_p1_provenance').fetchone()[0]
data=copy.deepcopy(WIRE['esp']);data['meter_time']=datetime.now(ZoneInfo('Europe/Budapest')).strftime('%y%m%d%H%M%S')+'W';data['obis']['1.8.0']='100.555*kWh'
single(FIXTURE['sources'][0]['topic'],json.dumps(data),qos=1,hostname='127.0.0.1',port=1883)
with psycopg.connect(DSN,autocommit=True) as conn:
 for _ in range(100):
  if conn.execute('select count(*) from hc.utility_p1_provenance').fetchone()[0]>before:break
  time.sleep(.1)
 else:raise AssertionError('Old image did not retain P1 after rollback')
 assert conn.execute("select count(*) from pg_tables where schemaname='hc' and tablename in ('energy_site_revision','energy_site_sample','energy_site_counter_rollup','energy_site_hour_rollup')").fetchone()[0]==4
 assert conn.execute('select count(*) from hc.energy_site_sample').fetchone()[0]==0
print(json.dumps({'ok':True,'old_images_operate_with_additive_schema':True,'fresh_p1_after_rollback':True,'derived_tables_retained':True,'production_changed':False}))
