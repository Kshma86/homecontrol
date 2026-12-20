"""Read-only provider probe in the current backend; no app/workers/routes loaded."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import argparse

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
if a.output.exists():p.error('Use a new output file')
manifest=json.loads((KIT/'payload-manifest.json').read_text())
sources={}
for name in ('energy_consumer_constraints','energy_consumer_context'):
    raw=(KIT/'payload/backend'/f'{name}.py').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==manifest[f'backend/{name}.py']
    sources[name]=base64.b64encode(raw).decode()
image=subprocess.run(['docker','inspect','--format','{{.Image}}','homecontrol-backend'],capture_output=True,check=True).stdout.decode().strip()
assert image=='sha256:687df9775b69ae0233aa5fc68fc95f3400957acc7571fa29a5c89c49a163f1e4'
script='''import sys,json,base64,types,os
from collections import Counter
from datetime import datetime,timezone
from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
from settings import BackendSettings
from process_binding_service import ProcessBindingService
from deployment_policy import entity_blocked
from energy_consumer_profiles import build_consumer_profiles
for name,source in json.load(sys.stdin).items():
 module=types.ModuleType(name);sys.modules[name]=module
 exec(compile(base64.b64decode(source),'<read-only-provider-probe>','exec'),module.__dict__)
from energy_consumer_context import ConsumerContextProvider
db=DatabaseRuntime(os.environ['DATABASE_URL'])
def all_rows(sql,args=()):
 with db.conn(dict_row) as conn:
  conn.execute('SET TRANSACTION READ ONLY');conn.execute("SET LOCAL statement_timeout='3000ms'")
  return conn.execute(sql,args).fetchall()
def one_row(sql,args=()):
 rows=all_rows(sql,args);return rows[0] if rows else None
def forbidden(*args,**kwargs):raise RuntimeError('write_callback_forbidden')
bindings=ProcessBindingService(fetch_all=all_rows,fetch_one=one_row,execute_one=forbidden,
 execute_sql=lambda sql:all_rows(sql),normalize_text=lambda value:str(value or '').strip(),
 api_cache_delete_prefix=forbidden,invalidate_context=forbidden,
 legacy_fallbacks={'climate_power_meter_ext_id':BackendSettings.climate_power_meter_ext_id,
 'ai_node_power_entity_id':BackendSettings.ai_node_power_entity_id})
provider=ConsumerContextProvider(lambda:db.conn(dict_row),bindings.binding,entity_blocked)
profiles=build_consumer_profiles(all_rows,entity_blocked)['profiles'];rows=[];issues=Counter()
for profile in profiles:
 ctx=provider(profile['entity_id']);observation=ctx.get('observation') or {}
 issues.update(ctx.get('issues',[]))
 age=(datetime.now(timezone.utc)-datetime.fromisoformat(observation['observed_at'])).total_seconds() if observation else None
 rows.append({'entity_id':profile['entity_id'],'kind':profile['kind'],
  'observation_record_available':bool(observation),'fresh_observation_available':age is not None and -5 <= age <= 30,'transition_bracket_available':observation.get('last_changed_at') is not None,
  'domain_reservations':observation.get('domain_reservations',ctx['profile'].get('existing_automation',[])),
  'history_rows_examined':observation.get('history_rows_examined',0),'issues':ctx.get('issues',[])})
print(json.dumps({'ok':True,'scope':'readonly_current_schema_provider','production_changed':False,
 'profiles':rows,'total':len(rows),'issues':dict(issues),'workers_imported':False,'draft_table_accessed':False}))
'''
r=subprocess.run(['docker','exec','-i','homecontrol-backend','python','-B','-c',script],
    input=json.dumps(sources).encode(),capture_output=True,timeout=120)
if r.returncode:
    # Never echo exception/connection strings from the runtime environment.
    a.output.write_text(json.dumps({'ok':False,'production_changed':False,'error':'provider_probe_failed'})+'\n')
    raise SystemExit('Read-only provider probe failed; no runtime credentials printed')
report=json.loads(r.stdout);a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'ok':report['ok'],'total':report['total'],'issues':report['issues'],'production_changed':False}))
