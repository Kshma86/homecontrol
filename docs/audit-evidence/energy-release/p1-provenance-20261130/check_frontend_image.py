import hashlib,io,json,subprocess,tarfile,time,uuid
from pathlib import Path
root=Path(__file__).resolve().parent
info=json.loads((root/'runtime-baseline.json').read_text())['homecontrol-frontend'];new=(root/'frontend-image.id').read_text().strip()
def cmd(args):return subprocess.run(args,capture_output=True,check=True).stdout
before=json.loads(cmd(['docker','image','inspect',info['image']]))[0];after=json.loads(cmd(['docker','image','inspect',new]))[0]
assert before['Config']==after['Config'] and after['RootFS']['Layers'][:-1]==before['RootFS']['Layers']
name='hc-p1-ui-'+uuid.uuid4().hex[:10]
args=['docker','run','-d','--pull','never','--name',name,'--label','hc.audit=p1-release-ui-20261130','--network','none','--add-host','backend:127.0.0.1','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','101:101','--memory','128m','--cpus','.5','--pids-limit','64','--tmpfs','/tmp:rw,size=16m,uid=101,gid=101','--tmpfs','/run:rw,size=8m,uid=101,gid=101','--tmpfs','/var/cache/nginx:rw,size=16m,uid=101,gid=101','--entrypoint','nginx',new,'-g','daemon off;']
ident=cmd(args).decode().strip();report={'ok':False}
try:
 for _ in range(30):
  p=subprocess.run(['docker','exec',name,'wget','-q','-O','-','http://127.0.0.1:3000/index.html'],capture_output=True)
  if p.returncode==0:break
  time.sleep(.2)
 assert p.returncode==0,'Nginx HTTP smoke failed'
 assert p.stdout==(root/'frontend-results/dist/index.html').read_bytes()
 raw=cmd(['docker','cp',name+':/usr/share/nginx/html/.','-'])
 with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
  hashes={m.name.removeprefix('./'):hashlib.sha256(archive.extractfile(m).read()).hexdigest() for m in archive.getmembers() if m.isreg()}
 expected={str(p.relative_to(root/'frontend-results/dist')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (root/'frontend-results/dist').rglob('*') if p.is_file()}
 assert all(hashes.get(n)==h for n,h in expected.items()),[(n,hashes.get(n)) for n,h in expected.items() if hashes.get(n)!=h][:3]
 report.update(ok=True,image_id=new,new_dist_files_verified=len(expected),nginx_http_200=True,image_configuration_unchanged=True,source_hashes=expected,production_changed=False)
finally:
 row=json.loads(cmd(['docker','inspect',name]))[0];assert row['Id']==ident
 p=subprocess.run(['docker','logs',name],capture_output=True);(root/'frontend-image.log').write_bytes(p.stdout+p.stderr)
 cmd(['docker','rm','-f',name]);(root/'frontend-image-check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='source_hashes'}))
