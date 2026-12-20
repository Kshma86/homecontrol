"""Capture the real read-only inventory for an explicitly injected browser preview."""
import hashlib
import json
from pathlib import Path
import subprocess

kit = Path(__file__).resolve().parent
parent = kit.parent / 'consumer-profiles-20261201'
manifest = json.loads((parent / 'source-manifest.json').read_text())
module_path = parent / 'payload/backend/energy_consumer_profiles.py'
assert hashlib.sha256(module_path.read_bytes()).hexdigest() == manifest['files']['payload/backend/energy_consumer_profiles.py']

def read(container, code):
    result = subprocess.run(['docker', 'exec', '-i', container, 'python', '-B', '-c', code],
                            capture_output=True, timeout=30)
    if result.returncode:
        raise SystemExit('Inventory snapshot failed; runtime details suppressed')
    return json.loads(result.stdout)

baseline = read('homecontrol-backend', '''import json,hashlib,pathlib,deployment_policy
print(json.dumps({'policy':deployment_policy.policy(),'hashes':{n:hashlib.sha256(pathlib.Path('/app',n).read_bytes()).hexdigest()
 for n in ('power_wall_service.py','api_route_modules.py')}}))''')
for path, digest in manifest['parent_files'].items():
    assert baseline['hashes'][Path(path).name] == digest, 'Production source drift'
code = '''import json,psycopg2
from psycopg2.extras import RealDictCursor
import mqtt_ingest_multi as runtime
scope={};exec(MODULE,scope);policy=POLICY
def blocked(row):return bool(policy['restricted'] and (not policy['valid'] or str(row['entity_id']) in {str(x) for x in policy.get('blocked_entity_ids',[])}))
conn=psycopg2.connect(runtime.PG_DSN)
runtime.verify_runtime_role(conn);conn.rollback();conn.set_session(readonly=True)
try:
 with conn.cursor(cursor_factory=RealDictCursor) as cur:
  cur.execute("set local statement_timeout = '3000ms'")
  cur.execute('show transaction_read_only');assert cur.fetchone()['transaction_read_only']=='on'
  def fetch(sql,params):cur.execute(sql,params);return list(cur.fetchall())
  report=scope['build_consumer_profiles'](fetch,blocked)
  assert all(not p['can_issue_energy_commands'] for p in report['profiles'])
  print(json.dumps(report))
finally:conn.rollback();conn.close()
'''.replace('MODULE', repr(module_path.read_text())).replace('POLICY', repr(baseline['policy']))
inventory = read('homecontrol-ingest', code)
(kit / 'inventory-snapshot.json').write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'ok': True, 'read_only': True, 'summary': inventory['summary'],
                  'browser_api_injection_required': True, 'production_changed': False}))
