import hashlib,io,json,subprocess,tarfile
from pathlib import Path
lab=Path('/tmp/hc-utility-clock-ui-fix-20261201');out=Path('/srv/docker/homecontrol/docs/audit-evidence/energy-release/utility-clock-ui-20261201');m=json.loads((out/'release-manifest.json').read_text())
base=['docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','128m','--pids-limit','32']
code='import hashlib,json;from pathlib import Path;print(json.dumps({n:hashlib.sha256(Path("/app",n).read_bytes()).hexdigest() for n in '+repr(list(m['backend_sources']))+'}))'
p=subprocess.run(base+['--entrypoint','python',m['services']['backend']['candidate_image_id'],'-B','-c',code],capture_output=True,check=True,timeout=30);assert json.loads(p.stdout)==m['backend_sources']
p=subprocess.run(base+['--entrypoint','tar',m['services']['frontend']['candidate_image_id'],'-C','/usr/share/nginx/html','-cf','-','.'],capture_output=True,check=True,timeout=30)
with tarfile.open(fileobj=io.BytesIO(p.stdout),mode='r:') as archive:actual={i.name.removeprefix('./'):hashlib.sha256(archive.extractfile(i).read()).hexdigest() for i in archive.getmembers() if i.isfile()}
assert actual==json.loads((out/'frontend-dist-sha256.json').read_text())
result={'ok':True,'backend_source_files_verified':len(m['backend_sources']),'frontend_dist_files_verified':len(actual),'production_changed':False};(lab/'image-content-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
