import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

KIT=Path(__file__).resolve().parent;ROOT=KIT.parents[3];PARENT=KIT.with_name('consumer-profiles-20261201')
def command(args):return subprocess.check_output(list(map(str,args)),stderr=subprocess.PIPE)
def inspect(n):return json.loads(command(['docker','inspect',n]))[0]
def digest(b):return hashlib.sha256(b).hexdigest()
for line in (PARENT/'SHA256SUMS').read_text().splitlines():
    h,n=line.split('  ',1);assert digest((PARENT/n).read_bytes())==h,n
m=json.loads((PARENT/'release-manifest.json').read_text())
raw=(ROOT/'infra/docker-compose.yml').read_bytes();assert digest(raw)==m['compose_sha256']
for role,info in m['services'].items():
    c=inspect(info['container']);assert c['Image']==info['previous_image_id'] and c['State']['Health']['Status']=='healthy'
    info['baseline_container_id']=c['Id']
for n,expected in m['unrelated_containers'].items():
    c=inspect(n);actual={k:c[k] for k in ('Id','Image','RestartCount')};actual['StartedAt']=c['State']['StartedAt'];assert actual==expected,n
directory=KIT/'image-backend';directory.mkdir(exist_ok=False)
shutil.copy2(KIT/'payload/backend/electricity_saldo_service.py',directory/'electricity_saldo_service.py')
(directory/'Dockerfile').write_text('FROM '+m['services']['backend']['candidate_image_id']+'\nCOPY electricity_saldo_service.py /app/\n')
tag='homecontrol-backend:consumer-profiles-recovery-20261201'
with (KIT/'build-backend.log').open('wb') as log:
    subprocess.run(['docker','build','--pull=false','--network','none','-t',tag,str(directory)],
        stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90,env={**os.environ,'DOCKER_BUILDKIT':'0'})
image=inspect(tag);before=inspect(m['services']['backend']['previous_image_id'])
assert image['Config']==before['Config']
layers=before['RootFS']['Layers'];assert image['RootFS']['Layers'][:len(layers)]==layers
m['services']['backend']['candidate_image_id']=image['Id']
m['backend_sources']['electricity_saldo_service.py']=digest((directory/'electricity_saldo_service.py').read_bytes())
code='''import json,hashlib,ast;from pathlib import Path
expected=EXPECTED
for name,h in expected.items():
 p=Path('/app',name);assert hashlib.sha256(p.read_bytes()).hexdigest()==h,name
 if p.suffix=='.py':ast.parse(p.read_text())
print(json.dumps({'source_hashes_verified':len(expected)}))
'''.replace('EXPECTED',repr(m['backend_sources']))
result=json.loads(command(['docker','run','--rm','--pull','never','--network','none','--read-only',
    '--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',image['Id'],'-B','-c',code]))
promoted=raw
for role,info in m['services'].items():
    old=('"image": "'+info['previous_ref']+'"').encode();assert promoted.count(old)==1
    promoted=promoted.replace(old,('"image": "'+info['candidate_image_id']+'"').encode(),1)
m.update(release='consumer-profiles-recovery-20261201',promoted_compose_sha256=digest(promoted),
    previous_attempt_state=str(ROOT/'maintenance/consumer-profiles-20261201-state'),
    previous_release_manifest_sha256=digest((PARENT/'release-manifest.json').read_bytes()))
(KIT/'release-manifest.json').write_text(json.dumps(m,indent=2)+'\n')
print(json.dumps({'ok':True,'backend_image':image['Id'],'frontend_reused':m['services']['frontend']['candidate_image_id'],**result,'production_changed':False}))
