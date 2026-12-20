"""Read-only, bounded actual P1 probe. Candidate code exists only in process RAM."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
if a.output.exists():p.error('Use a new output file')
manifest=json.loads((KIT/'payload-manifest.json').read_text());sources={}
for name in ['energy_tariff_model','energy_tariff_store','energy_tariff_p1','energy_tariff_p1_provider']:
 raw=(KIT/'payload/backend'/f'{name}.py').read_bytes()
 assert hashlib.sha256(raw).hexdigest()==manifest[f'backend/{name}.py']
 sources[name]=base64.b64encode(raw).decode()

def runtime():
 r=subprocess.run(['docker','inspect','--format','{{json .}}','homecontrol-backend'],capture_output=True,check=True)
 value=json.loads(r.stdout)
 return dict(Id=value['Id'],Image=value['Image'],RestartCount=value['RestartCount'],StartedAt=value['State']['StartedAt'])

before=runtime()
script='''import sys,json,types,base64,os
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
for name,source in json.load(sys.stdin).items():
 module=types.ModuleType(name);sys.modules[name]=module
 exec(compile(base64.b64decode(source),'<read-only-tariff-p1-probe>','exec'),module.__dict__)
from energy_tariff_p1_provider import P1TariffProvider
db=DatabaseRuntime(os.environ['DATABASE_URL'])
end=datetime.now(timezone.utc);start=end-timedelta(hours=1)
data=P1TariffProvider(lambda:db.conn(dict_row)).snapshot('esp-p1-1',start,end)
intervals=data['energy_input']['intervals'];known=[r for r in intervals if r['quality']!='unknown']
report=dict(ok=True,production_changed=False,scope='one_hour_read_only_provider_probe',
 period=dict(start=start.isoformat(),end=end.isoformat()),source_id='esp-p1-1',
 input_source_revision=data['energy_input']['source_revision'],diagnostics=data['diagnostics'],
 observed_import_kwh=str(sum((Decimal(r['import_kwh']) for r in known),Decimal(0))),
 observed_export_kwh=str(sum((Decimal(r['export_kwh']) for r in known),Decimal(0))),
 actual_tariff_configured=False,model_total=None,no_tariff_table_read_or_write=True)
print(json.dumps(report))
'''
r=subprocess.run(['docker','exec','-i','homecontrol-backend','python','-B','-c',script],input=json.dumps(sources).encode(),capture_output=True,timeout=45)
if r.returncode:
 # No exception, DB DSN, environment or connection detail is printed/persisted.
 result=dict(ok=False,production_changed=False,error='read_only_p1_probe_failed')
else:
 result=json.loads(r.stdout);result['runtime_before']=before;result['runtime_after']=runtime()
 result['backend_container_unchanged']=result['runtime_before']==result['runtime_after']
 result['payload_sources_sha256']={name:manifest[f'backend/{name}.py'] for name in sources}
 if not result['backend_container_unchanged']:result['ok']=False

a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({key:result[key] for key in ['ok','production_changed']} | ({'diagnostics':result['diagnostics']} if 'diagnostics' in result else {'error':result['error']})))
raise SystemExit(0 if result['ok'] else 1)
