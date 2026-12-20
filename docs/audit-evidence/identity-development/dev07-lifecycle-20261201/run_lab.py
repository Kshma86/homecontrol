import argparse,hashlib,json,pathlib,subprocess,time,uuid
p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('output');args=p.parse_args()
source=str(pathlib.Path(args.source).resolve());out=pathlib.Path(args.output).resolve()
if not pathlib.Path(source).is_relative_to('/tmp') or not out.is_relative_to('/tmp') or out.exists():
 raise SystemExit('source/output must be under /tmp; output must be new')
manifest_path=pathlib.Path(__file__).with_name('source-manifest.json')
manifest=json.loads(manifest_path.read_text())
for name,expected in manifest['source_sha256'].items():
 path=pathlib.Path(source)/name
 if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
  raise SystemExit('source_hash_mismatch: '+name)
out.mkdir(parents=True)

backend='sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca';pg='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
net='hc-identity-lifecycle-'+uuid.uuid4().hex[:8];db='hc-identity-session-db';test_container=net+'-tests';created=False;network=False
start=time.monotonic()
def run(cmd,**kwargs):return subprocess.run(cmd,text=True,capture_output=True,timeout=120,**kwargs)
try:
 r=run(['docker','network','create','--internal',net]);assert r.returncode==0,r.stderr;network=True
 r=run(['docker','run','-d','--pull','never','--name',db,'--network',net,'--user','999:999','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--cpus','0.5','--memory','384m','--pids-limit','96','--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,size=256m,uid=999,gid=999,mode=0700','--tmpfs','/var/run/postgresql:rw,nosuid,nodev,size=8m,uid=999,gid=999','--tmpfs','/tmp:rw,nosuid,nodev,size=16m','-e','POSTGRES_HOST_AUTH_METHOD=trust','-e','POSTGRES_DB=identity_lab',pg,'postgres','-c','shared_buffers=16MB','-c','max_connections=30']);assert r.returncode==0,r.stderr;created=True
 for _ in range(40):
  r=run(['docker','exec',db,'pg_isready','-U','postgres','-d','identity_lab'])
  if r.returncode==0:break
  time.sleep(.25)
 else:raise RuntimeError('isolated_pg_not_ready')
 pg_version=run(['docker','exec',db,'psql','-U','postgres','-d','identity_lab','-Atc','SHOW server_version']).stdout.strip()
 code="import sys,unittest,json,importlib.metadata as md;print('HC_IDENTITY_VERSIONS='+json.dumps({n:md.version(n) for n in ('Flask','Werkzeug','psycopg')}));sys.path[:0]=['/src/infra/backend','/src/infra/backend/tests'];s=unittest.defaultTestLoader.loadTestsFromNames(['test_identity_slice','tests.test_api_route_modules','tests.test_mower_operator_auth','tests.test_deployment_policy','test_identity_login','test_identity_lifecycle']);r=unittest.TextTestRunner(verbosity=2).run(s);print('HC_IDENTITY_RESULT='+json.dumps(dict(tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped))));sys.exit(not (r.wasSuccessful() and r.testsRun==152 and not r.skipped))"
 r=run(['docker','run','--rm','--name',test_container,'--pull','never','--network',net,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--cpus','1','--memory','512m','--pids-limit','128','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=64m','--mount','type=bind,src='+source+',dst=/src,readonly','-e','HC_IDENTITY_LAB_DSN=host=hc-identity-session-db dbname=identity_lab user=postgres','--entrypoint','python',backend,'-B','-c',code])
 (out/'tests.log').write_text(r.stdout+r.stderr)
 print(r.stdout+r.stderr)
 summary=[line for line in r.stdout.splitlines() if line.startswith('HC_IDENTITY_RESULT=')];counts=json.loads(summary[0].split('=',1)[1]) if len(summary)==1 else {}
 versions=[line for line in r.stdout.splitlines() if line.startswith('HC_IDENTITY_VERSIONS=')];dependencies=json.loads(versions[0].split('=',1)[1]) if len(versions)==1 else {}
 result={'ok':r.returncode==0,'postgres_version':pg_version,'dependencies':dependencies,'source_manifest_sha256':hashlib.sha256(manifest_path.read_bytes()).hexdigest(),'test_counts':counts,'verified_source_count':len(manifest['source_sha256']),'backend_image':backend,'postgres_image':pg,'source':source,'internal_network':True,'published_ports':False,'production_mounts':False,'schema_applied_only_in_tmpfs_lab':True,'test_exit_code':r.returncode,'seconds':round(time.monotonic()-start,3)}
 (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
finally:
 # Remove only our uniquely named test container, including a timed-out client.
 run(['docker','rm','-f',test_container])
 if created:
  r=run(['docker','rm','-f',db]);assert r.returncode==0,r.stderr
 if network:
  r=run(['docker','network','rm',net]);assert r.returncode==0,r.stderr
if not result['ok']:raise SystemExit(1)
