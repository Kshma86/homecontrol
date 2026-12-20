"""SELECT-only check with the existing app role, no DSN/credentials in output."""
import hashlib
import json
from pathlib import Path
import subprocess

kit = Path(__file__).resolve().parent
manifest = json.loads((kit / 'source-manifest.json').read_text())
for name, expected in manifest['files'].items():
    assert hashlib.sha256((kit / name).read_bytes()).hexdigest() == expected, name

def docker_python(container, code):
    result = subprocess.run(['docker', 'exec', '-i', container, 'python', '-B', '-c', code],
                            capture_output=True, timeout=30)
    if result.returncode:
        # Do not echo arbitrary runtime errors containing connection details.
        raise SystemExit('Read-only inventory probe failed (runtime details suppressed)')
    return json.loads(result.stdout)

baseline = docker_python('homecontrol-backend', '''import json,hashlib,pathlib,deployment_policy
print(json.dumps({'policy':deployment_policy.policy(),'hashes':{n:hashlib.sha256(pathlib.Path('/app',n).read_bytes()).hexdigest()
 for n in ('power_wall_service.py','api_route_modules.py')}}))''')
for name, expected in manifest['parent_files'].items():
    assert baseline['hashes'][Path(name).name] == expected, 'Production source drift'
module = (kit / 'payload/backend/energy_consumer_profiles.py').read_text()
code = '''import json,psycopg2
from psycopg2.extras import RealDictCursor
import mqtt_ingest_multi as runtime
scope={};exec(MODULE,scope)
policy=POLICY
def blocked(row):
 return bool(policy['restricted'] and (not policy['valid'] or
    str(row['entity_id']) in {str(x) for x in policy.get('blocked_entity_ids',[])}))
conn=psycopg2.connect(runtime.PG_DSN)
runtime.verify_runtime_role(conn);conn.rollback();conn.set_session(readonly=True)
try:
 with conn.cursor(cursor_factory=RealDictCursor) as cur:
  cur.execute("set local statement_timeout = '3000ms'")
  cur.execute('show transaction_read_only');assert cur.fetchone()['transaction_read_only']=='on'
  def fetch(sql,params):
   cur.execute(sql,params);return list(cur.fetchall())
  report=scope['build_consumer_profiles'](fetch,blocked)
  boiler=[p for p in report['profiles'] if p['entity_id']==866]
  assert len(boiler)==1 and boiler[0]['kind']=='measurement_only'
  assert not boiler[0]['switch_mapping'] and not boiler[0]['can_issue_energy_commands']
  assert all(not p['can_issue_energy_commands'] for p in report['profiles'])
  print(json.dumps({'ok':True,'read_only':True,'schema':report['schema'],
    'summary':report['summary'],'boiler_profile':boiler[0],
    'policy_applied':True,'runtime_parent_hashes_match':True,'production_changed':False}))
finally:
 conn.rollback();conn.close()
'''.replace('MODULE', repr(module)).replace('POLICY', repr(baseline['policy']))
report = docker_python('homecontrol-ingest', code)
(kit / 'inventory-read-check.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report))
