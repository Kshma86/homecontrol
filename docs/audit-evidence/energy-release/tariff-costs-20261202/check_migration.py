"""Real PostgreSQL failed migration atomicity, then successful additive DDL."""
import json,subprocess,time,uuid
from pathlib import Path
import schema_guard
KIT=Path(__file__).resolve().parent
PG='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
name='hc-tariff-ddl-'+uuid.uuid4().hex[:8];created=False;report=dict(ok=False,production_changed=False)
def run(args,data=None):return subprocess.run(args,input=data,capture_output=True,timeout=60)
def sql(text):return run(['docker','exec','-i',name,'psql','-X','-At','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],text.encode())
class Engine:
 def sql(self,text):
  r=sql(text);assert r.returncode==0
  return json.loads([line for line in r.stdout.decode().splitlines() if line.startswith('{')][-1])
try:
 a=['docker','create','--pull','never','--name',name,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','999:999','--memory','384m','--pids-limit','96','--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,uid=999,gid=999,size=256m','--tmpfs','/var/run/postgresql:rw,nosuid,nodev,uid=999,gid=999,size=8m','--env','POSTGRES_HOST_AUTH_METHOD=trust',PG]
 assert run(a).returncode==0;created=True;assert run(['docker','start',name]).returncode==0
 for _ in range(120):
  if run(['docker','exec',name,'pg_isready','-h','127.0.0.1','-U','postgres']).returncode==0:break
  time.sleep(.25)
 else:raise RuntimeError('lab_database_timeout')
 assert sql('create schema hc;create role hc_app login noinherit;revoke create on database postgres from public;create table hc.tariff_release_sentinel(id int primary key);insert into hc.tariff_release_sentinel values(1);').returncode==0
 engine=Engine();before=schema_guard.state(engine);schema_guard.validate(before,False)
 bad=sql(schema_guard.migration_sql().removesuffix('COMMIT;')+'SELECT 1/0;COMMIT;')
 assert bad.returncode!=0 and b'division by zero' in bad.stderr
 assert schema_guard.state(engine)==before
 assert sql(schema_guard.migration_sql()).returncode==0
 schema_guard.validate(schema_guard.state(engine),True)
 duplicate=sql(schema_guard.migration_sql());assert duplicate.returncode!=0
 schema_guard.validate(schema_guard.state(engine),True)
 assert sql('select count(*) from hc.tariff_release_sentinel').stdout.strip()==b'1'
 report.update(ok=True,failed_transaction_all_objects_rolled_back=True,successful_schema_matches_expected=True,repeat_migration_rejected=True,existing_data_unchanged=True)
finally:
 if created:assert run(['docker','rm','-f',name]).returncode==0
 report['lab_removed']=True;(KIT/'migration-check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
