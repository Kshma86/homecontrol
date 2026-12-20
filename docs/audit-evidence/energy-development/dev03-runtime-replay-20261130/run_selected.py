"""Explicit selected Energy integration suites, only inside disposable namespaces."""
import argparse,hashlib,json,os,subprocess,sys,time,uuid
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
LABEL='energy-runtime-replay-20261130'
PG='sha256:518afd764e2fde609ec89ad9873fef6143d754faeffd7b49a93101ccb9e76787'
MODULES={
 'test_energy_provenance_postgres':('backend','ENERGY_PROVENANCE','hc_energy_provenance_test'),
 'test_p1_source_postgres':('ingest','P1_SOURCE','hc_p1_source_test'),
 'test_energy_site_postgres':('backend','ENERGY_SITE','hc_energy_site_test'),
 'test_energy_site_aggregate_postgres':('backend','ENERGY_SITE_AGGREGATE','hc_energy_site_aggregate_test'),
}
def now():return datetime.now(timezone.utc).isoformat()
def call(args,**kwargs):return subprocess.run(args,capture_output=True,check=True,timeout=120,**kwargs)
def image(role):
 value=(HERE/(role+'-image.id')).read_text().strip()
 if not __import__('re').fullmatch(r'sha256:[a-f0-9]{64}',value):raise ValueError('Immutable image required')
 return value

def client_args(role,namespace=None):
 return ['docker','run','--rm','--pull','never','--label','hc.audit='+LABEL,'--network','container:'+namespace if namespace else 'none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','1000:1000','--pids-limit','128','--memory','512m','--cpus','1','--tmpfs','/tmp:rw,nosuid,nodev,size=64m','--env','PYTHONDONTWRITEBYTECODE=1']

@contextmanager
def database(database):
 name='hc-energy-pg-'+uuid.uuid4().hex[:12]
 args=['docker','run','-d','--pull','never','--name',name,'--label','hc.audit='+LABEL,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','999:999','--pids-limit','128','--memory','512m','--cpus','1','--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,size=256m,uid=999,gid=999,mode=0700','--tmpfs','/var/run/postgresql:rw,nosuid,nodev,size=8m,uid=999,gid=999','--tmpfs','/tmp:rw,nosuid,nodev,size=16m','--env','PGDATA=/var/lib/postgresql/data/db','--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_USER=postgres',PG]
 created=call(args).stdout.decode().strip()
 details={}
 try:
  for _ in range(80):
   ready=subprocess.run(['docker','exec',name,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True,timeout=5)
   if ready.returncode==0:break
   time.sleep(.25)
  else:raise RuntimeError('Disposable PostgreSQL startup failed')
  details=json.loads(call(['docker','inspect',name]).stdout)[0]
  assert details['Id']==created and details['HostConfig']['NetworkMode']=='none'
  assert details['HostConfig']['ReadonlyRootfs'] and not details['HostConfig'].get('PortBindings')
  assert all(m['Type']=='tmpfs' for m in details.get('Mounts',[])),details.get('Mounts')
  call(['docker','exec',name,'createdb','-h','127.0.0.1','-U','postgres',database])
  yield name,dict(container_id=created,network='none',ports_published=False,host_mounts=False,tmpfs_only=True,image_id=details['Image'])
 finally:
  current=json.loads(call(['docker','inspect',name]).stdout)[0]
  assert current['Id']==created and current['Config']['Labels'].get('hc.audit')==LABEL
  call(['docker','rm','-f',name])


def verify_baked(role,out):
 code="import hashlib,json,sys;from pathlib import Path;from importlib.metadata import version;r=Path('/src');m=json.loads((r/'.hc-test-source.json').read_text());assert not Path('/app').exists();assert all(hashlib.sha256((r/n).read_bytes()).hexdigest()==h for n,h in m['source_sha256'].items());print(json.dumps({'source_files_verified':len(m['source_sha256']),'python':sys.version,'driver_version':version('psycopg' if sys.version_info.minor==12 else 'psycopg2-binary'),'flask_version':version('Flask') if sys.version_info.minor==12 else None,'legacy_app_absent':True}))"
 expected=json.loads((HERE/'source-reference.json').read_text())['source_sha256']
 expected_sha=hashlib.sha256(json.dumps(expected,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 code=code.replace("assert not Path('/app').exists();","assert hashlib.sha256(json.dumps(m['source_sha256'],sort_keys=True,separators=(',',':')).encode()).hexdigest()=="+repr(expected_sha)+";assert not Path('/app').exists();")
 args=client_args(role)+[image(role),'python','-B','-c',code]
 result=json.loads(call(args).stdout)
 assert result['source_files_verified']==860
 assert result['driver_version']==('3.2.1' if role=='backend' else '2.9.13')
 (out/('baked-source-'+role+'.json')).write_text(json.dumps(result,indent=2)+'\n')
 return result

def selected(module,out):
 role,prefix,db=MODULES[module]
 with database(db) as (name,isolation):
  dsn='postgresql://postgres@127.0.0.1:5432/'+db
  env={'P1_SOURCE_TEST_DSN':dsn} if prefix=='P1_SOURCE' else {prefix+'_TEST_POSTGRES':'1',prefix+'_TEST_DATABASE_URL':dsn}
  args=client_args(role,name)
  for key,value in env.items():args+=['--env',key+'='+value]
  args += [image(role),'python','-B','/src/scripts/hc_test_suite.py','postgres','--module','tests.'+module]
  p=subprocess.run(args,capture_output=True,text=True,timeout=180)
  (out/(module+'.log')).write_text(p.stderr+p.stdout)
  records=[json.loads(line) for line in p.stdout.splitlines() if line.startswith('{')]
  result=records[-1] if records else dict(tests=0,failures=0,errors=1,skipped=0)
  ok=p.returncode==0 and result['tests']>0 and not any(result[k] for k in ('failures','errors','skipped'))
  report=dict(ok=ok,returncode=p.returncode,image_id=image(role),module=module,result=result,isolation=isolation,client_invocation=args,production_changed=False)
  (out/(module+'.json')).write_text(json.dumps(report,indent=2)+'\n')
 return report

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--module',action='append',choices=sorted(MODULES),required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
 if args.output.exists():raise ValueError('Use new result directory')
 args.output.mkdir(parents=True);report=dict(started_at=now(),production_changed=False,profiles={},source_profiles={})
 try:
  for role in sorted({MODULES[m][0] for m in args.module}):report['source_profiles'][role]=verify_baked(role,args.output)
  for module in args.module:
   r=selected(module,args.output);report['profiles'][module]=r
   print(module,r['result']['tests'],r['ok'],flush=True)
  report['ok']=all(p['ok'] for p in report['profiles'].values())
 finally:
  report['finished_at']=now();(args.output/'selected-test-summary.json').write_text(json.dumps(report,indent=2)+'\n')
 return 0 if report.get('ok') else 1
if __name__=='__main__':raise SystemExit(main())
