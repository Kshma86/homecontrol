import importlib.util,json,subprocess
from pathlib import Path
s=importlib.util.spec_from_file_location('release','/srv/docker/homecontrol/docs/audit-evidence/energy-release/site-foundation-20261130/release.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);e=m.Engine()
snapshot=e.sql("select jsonb_build_object('now',now(),'rows',(select jsonb_agg(to_jsonb(s) order by received_at) from (select * from hc.utility_p1_sample_with_provenance order by received_at desc limit 60) s))")
code="""import json,sys,types,math
from pathlib import Path
from datetime import datetime
snapshot=json.loads(sys.stdin.read());rows=snapshot['rows'];now=datetime.fromisoformat(snapshot['now'])
for row in rows:
 for key in ['source_time','received_at']:
  if row.get(key):row[key]=datetime.fromisoformat(row[key])
 fields=row['field_values']
 for key in ['active_import_energy_total','active_export_energy_total','meter_serial_number','cosem_logical_device_name']:row[key]=fields.get(key)
 row.update(imported=fields.get('active_import_energy_total'),exported=fields.get('active_export_energy_total'),meter_serial=fields.get('meter_serial_number'),logical_device=fields.get('cosem_logical_device_name'))
 for phase in ['l1','l2','l3']:row[phase]=fields.get('current_phase_'+phase);row[phase+'_stored']='current_phase_'+phase in fields
 for name,key in [('import','active_import_energy_total'),('export','active_export_energy_total')]:row[name+'_stored']=key in fields;row[name+'ed_stored']=key in fields
start=rows[0]['received_at'];end=now.timestamp()
def run():
 from p1_phase_service import statistics
 from energy_history_service import p1_hourly_energy
 from electricity_saldo_service import counter_rows,point,daily_balance
 phase=statistics(rows,start.timestamp(),end,[16]*3);history=p1_hourly_energy(rows,start.timestamp(),end);rebuilt=counter_rows(rows);closing=point(rebuilt[-1]) if rebuilt else None
 saldo=daily_balance(rows,start,closing)
 return dict(phase_covered_seconds=phase['covered_seconds'],phase_valid_samples=phase['valid_samples'],grid_import_kwh=history[0]['values_kwh'],grid_export_kwh=history[1]['values_kwh'],saldo_kwh=saldo['balance_kwh'],saldo_estimated=saldo.get('estimated'))
before=run()
for name in ['p1_provenance_contract','energy_history_service','p1_phase_service','electricity_saldo_service']:
 module=types.ModuleType(name);module.__file__='/src/infra/backend/'+name+'.py';sys.modules[name]=module;exec(compile(Path(module.__file__).read_text(),module.__file__,'exec'),module.__dict__)
after=run()
assert before['phase_covered_seconds']==0 and before['saldo_kwh'] is None
assert after['phase_covered_seconds']>0 and after['phase_valid_samples']>0
assert any(v is not None for v in after['grid_import_kwh']) and any(v is not None for v in after['grid_export_kwh'])
assert after['saldo_kwh'] is not None
print(json.dumps(dict(ok=True,sample_count=len(rows),before=before,after=after,read_only=True,network='none',raw_sample_values_not_persisted=True,production_changed=False)))
"""
args=['docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','512m','--cpus','1','--pids-limit','128','--tmpfs','/tmp:rw,nosuid,nodev,size=64m','--mount','type=bind,src=/tmp/hc-utility-clock-candidate-20261201,dst=/src,readonly','--entrypoint','python','-i','sha256:08f15a897d4c87e2e2a8f7e3de8973c47fe1723bfd5f6147f893de4ca6f303a5','-B','-c',code]
p=subprocess.run(args,input=json.dumps(snapshot).encode(),capture_output=True,timeout=60)
if p.returncode:
 print(json.dumps({'ok':False,'exit_code':p.returncode,'failure':'isolated_live_window_comparison'}));raise SystemExit(2)
result=json.loads(p.stdout);Path('/tmp/hc-utility-clock-fix-20261201/live-window-comparison.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
