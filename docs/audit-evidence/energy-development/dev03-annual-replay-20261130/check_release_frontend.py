import hashlib,io,json,subprocess,tarfile,time,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent;old='sha256:c110b2b1ff6d45c82feb01695ebe33fec47ee273bafce5d9eef824df2b3ef5ea';new=(HERE/'release-frontend-image.id').read_text().strip()
def run(args):return subprocess.check_output(args,timeout=60)
before=json.loads(run(['docker','image','inspect',old]))[0];after=json.loads(run(['docker','image','inspect',new]))[0]
assert before['Config']==after['Config'] and after['RootFS']['Layers'][:len(before['RootFS']['Layers'])]==before['RootFS']['Layers']
name='hc-site-ui-'+uuid.uuid4().hex[:12];label='energy-site-ui-20261130'
args=['docker','run','-d','--pull','never','--name',name,'--label','hc.audit='+label,'--network','none','--add-host','backend:127.0.0.1','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','101:101','--memory','128m','--cpus','.5','--pids-limit','64','--tmpfs','/tmp:rw,size=16m,uid=101,gid=101','--tmpfs','/run:rw,size=8m,uid=101,gid=101','--tmpfs','/var/cache/nginx:rw,size=16m,uid=101,gid=101','--entrypoint','nginx',new,'-g','daemon off;']
cid=run(args).decode().strip();report={'ok':False,'production_changed':False}
try:
 for _ in range(50):
  p=subprocess.run(['docker','exec',name,'wget','-q','-O','-','http://127.0.0.1:3000/index.html'],capture_output=True,timeout=5)
  if p.returncode==0:break
  time.sleep(.2)
 assert p.returncode==0;expected=json.loads((HERE/'frontend-dist-sha256.json').read_text());assert hashlib.sha256(p.stdout).hexdigest()==expected['index.html']
 raw=run(['docker','cp',name+':/usr/share/nginx/html/.','-'])
 with tarfile.open(fileobj=io.BytesIO(raw)) as archive:actual={m.name.removeprefix('./'):hashlib.sha256(archive.extractfile(m).read()).hexdigest() for m in archive.getmembers() if m.isreg()}
 assert actual==expected
 report.update(ok=True,image_id=new,index_sha256=expected['index.html'],dist_files_verified=len(expected),no_stale_assets=True,configuration_unchanged=True,base_layers_retained=True,network_none=True,published_ports=False)
finally:
 row=json.loads(run(['docker','inspect',name]))[0];assert row['Id']==cid and row['Config']['Labels']['hc.audit']==label
 p=subprocess.run(['docker','logs',name],capture_output=True);(HERE/'frontend-image.log').write_bytes(p.stdout+p.stderr)
 run(['docker','rm','-f',name]);report['lab_cleanup_verified']=True;(HERE/'frontend-image-check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
