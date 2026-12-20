"""Read-only completed UTC-day collector probe; no artifact-table creation/write."""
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
for name in ['energy_tariff_model','energy_tariff_store','energy_tariff_p1','energy_tariff_p1_provider','energy_tariff_annual','energy_tariff_annual_store']:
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
from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
for name,source in json.load(sys.stdin).items():
 module=types.ModuleType(name);sys.modules[name]=module
 exec(compile(base64.b64decode(source),'<read-only-annual-day-probe>','exec'),module.__dict__)
from energy_tariff_annual_store import P1DayCollector
from energy_tariff_annual import make_manifest,assemble_period
from energy_tariff_model import _hash
db=DatabaseRuntime(os.environ['DATABASE_URL'])
end=datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0);start=end-timedelta(days=1)
report=P1DayCollector(lambda:db.conn(dict_row)).snapshot('esp-p1-1',start)
manifest=make_manifest('esp-p1-1',start,end,{report['bucket_start']:_hash(report)})
data=assemble_period(manifest,[report])
print(json.dumps(dict(ok=True,production_changed=False,scope='one_completed_utc_day_read_only',
 bucket_start=report['bucket_start'],bucket_end=report['bucket_end'],rows_examined=report['rows_examined'],
 compacted_segments=len(report['segments']),issues=report['issues'],artifact_sha256=_hash(report),
 diagnostics=data['diagnostics'],actual_tariff_configured=False,model_total=None,
 artifact_table_read_or_written=False,annual_history_backfilled=False)))
'''
r=subprocess.run(['docker','exec','-i','homecontrol-backend','python','-B','-c',script],input=json.dumps(sources).encode(),capture_output=True,timeout=45)
if r.returncode:result=dict(ok=False,production_changed=False,error='read_only_day_probe_failed')
else:
 result=json.loads(r.stdout);result['runtime_before']=before;result['runtime_after']=runtime()
 result['backend_container_unchanged']=result['runtime_before']==result['runtime_after']
 result['payload_sources_sha256']={name:manifest[f'backend/{name}.py'] for name in sources}
 if not result['backend_container_unchanged']:result['ok']=False
a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({key:result[key] for key in ['ok','production_changed']} | ({'diagnostics':result['diagnostics']} if 'diagnostics' in result else {'error':result['error']})))
raise SystemExit(0 if result['ok'] else 1)
