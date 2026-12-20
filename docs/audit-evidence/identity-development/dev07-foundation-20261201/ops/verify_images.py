import datetime,hashlib,json,subprocess
from pathlib import Path
work=Path('/tmp/hc-identity-plan-20261201');source=Path('/tmp/hc-utility-periods-restored-20261201');r=json.loads((work/'routes-final.json').read_text());expected={Path(p).name:h for p,h in r['input_sha256'].items()}
base=['docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','128m','--pids-limit','32']
code='import hashlib,json;from pathlib import Path;print(json.dumps({n:hashlib.sha256(Path("/app",n).read_bytes()).hexdigest() for n in '+repr(list(expected))+'}))'
p=subprocess.run(base+['--entrypoint','python','sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca','-B','-c',code],capture_output=True,check=True,timeout=30);actual=json.loads(p.stdout)
assert actual==expected,[n for n in expected if actual.get(n)!=expected[n]]
p=subprocess.run(base+['--entrypoint','sha256sum','sha256:73db5b53d1c3ecdfff0c04f5a4ee82c37c0bd374cb18512ecebe01744d79d07d','/etc/nginx/conf.d/default.conf'],capture_output=True,check=True,timeout=30)
frontend_expected=hashlib.sha256((source/'infra/frontend/nginx.conf').read_bytes()).hexdigest();assert p.stdout.decode().split()[0]==frontend_expected
result={'ok':True,'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'deployed_backend_image':'sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca','backend_source_files_verified':len(actual),'backend_source_sha256':actual,'deployed_frontend_nginx_verified':True,'frontend_nginx_sha256':frontend_expected,'app_imported':False,'production_changed':False};(work/'image-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='backend_source_sha256'}))
