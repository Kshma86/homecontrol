import json,subprocess
from pathlib import Path
work=Path('/tmp/hc-energy-monitor-work-20261201')
source=Path('/tmp/hc-energy-monitor-candidate-20261201/infra/backend/energy_monitor_service.py').read_text()
config=json.loads((work/'energy_monitor_config.json').read_text())
code='import types,sys\nsys.path.insert(0,"/app")\nm=types.ModuleType("candidate_monitor");m.__file__="/tmp/energy_monitor_service.py"\nexec(compile('+repr(source)+',m.__file__,"exec"),m.__dict__)\nCONFIG='+repr(config)+'\n'
code+='''import os,json,psycopg
from psycopg.rows import dict_row
with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=4) as conn:
 conn.set_read_only(True)
 with conn.cursor() as cur:
  cur.execute('SET LOCAL statement_timeout=7000')
  def fetch(sql,params):
   cur.execute(sql,params)
   return cur.fetchall()
  result=m.EnergyMonitorService(fetch,config=CONFIG).build()
print(json.dumps(result,allow_nan=False))
'''
p=subprocess.run(['docker','exec','-i','homecontrol-backend','python','-B','-'],input=code.encode(),capture_output=True,timeout=40)
if p.returncode:
 print(p.stderr.decode()[-1500:]);raise SystemExit(p.returncode)
r=json.loads(p.stdout);(work/'candidate-real-observation.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
