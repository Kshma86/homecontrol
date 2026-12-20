"""Build immutable overlays from the deployed baseline, without changing production."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

KIT=Path(__file__).resolve().parent;ROOT=KIT.parents[3]
DEV=ROOT/'docs/audit-evidence/energy-development/consumer-integration-20261202'
OLD=KIT.with_name('consumer-profiles-recovery-20261201')
digest=lambda raw:hashlib.sha256(raw).hexdigest()
def command(args):return subprocess.check_output(list(map(str,args)),stderr=subprocess.PIPE)
def inspect(name):return json.loads(command(['docker','inspect',name]))[0]
for package in (DEV,OLD):
    for line in (package/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1);assert digest((package/name).read_bytes())==expected,name
parent=json.loads((OLD/'release-manifest.json').read_text())
raw=(ROOT/'infra/docker-compose.yml').read_bytes()
assert digest(raw)==parent['promoted_compose_sha256'],'Compose changed since accepted baseline'
model=json.loads(raw)
env_patch={'ENERGY_CONSUMER_DRAFTS_ENABLED':'1','ENERGY_CONSUMER_OPERATOR_MODE':'legacy_shared'}
assert isinstance(model['services']['backend'].get('environment',{}),dict)
assert not any(k in model['services']['backend'].get('environment',{}) for k in env_patch)
manifest={'release':'consumer-constraints-20261202','compose_file':str(ROOT/'infra/docker-compose.yml'),
    'compose_sha256':digest(raw),'environment_patch':env_patch,'services':{},
    'disabled_flags':parent['disabled_flags'],'previous_backend_sources':parent['backend_sources'],
    'backend_sources':dict(parent['backend_sources']),'unrelated_containers':{},
    'development_manifest_sha256':digest((DEV/'payload-manifest.json').read_bytes())}
assert json.loads((DEV/'checks-runtime-final/result.json').read_text())['tests']==85
assert json.loads((DEV/'checks-frontend/result.json').read_text())['tests']==616
for service in ('backend','frontend'):
    info=parent['services'][service];current=inspect(info['container'])
    assert current['Image']==info['candidate_image_id'] and current['State']['Health']['Status']=='healthy'
    assert model['services'][service]['image']==current['Image']
    env=dict(x.split('=',1) for x in current['Config'].get('Env',[]) if '=' in x)
    if service=='backend':assert not any(k in env for k in (*env_patch,'ENERGY_CONSUMER_PUBLIC_ORIGIN'))
    image=inspect(current['Image']);directory=KIT/f'image-{service}';directory.mkdir()
    if service=='backend':
        runtime=directory/'runtime';runtime.mkdir()
        for source in sorted((KIT/'payload/backend').glob('*.py')):
            ast.parse(source.read_text());shutil.copyfile(source,runtime/source.name)
            manifest['backend_sources'][source.name]=digest(source.read_bytes())
        copy='COPY runtime/ /app/\n'
    else:
        shutil.copytree(DEV/'checks-frontend/dist',directory/'dist');copy='COPY dist/ /usr/share/nginx/html/\n'
        manifest['frontend_index_sha256']=digest((directory/'dist/index.html').read_bytes())
        manifest['frontend_files']={str(p.relative_to(directory/'dist')):digest(p.read_bytes()) for p in (directory/'dist').rglob('*') if p.is_file()}
    (directory/'Dockerfile').write_text('FROM '+current['Image']+'\n'+copy)
    tag='homecontrol-'+service+':consumer-constraints-20261202'
    with (KIT/f'build-{service}.log').open('wb') as log:
        subprocess.run(['docker','build','--pull=false','--network','none','-t',tag,str(directory)],
            stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120,env={**os.environ,'DOCKER_BUILDKIT':'0'})
    candidate=inspect(tag)
    assert candidate['Config']==image['Config']
    assert candidate['RootFS']['Layers'][:len(image['RootFS']['Layers'])]==image['RootFS']['Layers']
    manifest['services'][service]={'container':info['container'],'role':service,'baseline_container_id':current['Id'],
        'previous_ref':current['Image'],'previous_image_id':current['Image'],'candidate_image_id':candidate['Id']}
    model['services'][service]['image']=candidate['Id']
model['services']['backend'].setdefault('environment',{}).update(env_patch)
promoted=(json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode()
manifest['promoted_compose_sha256']=digest(promoted)
for name in parent['unrelated_containers']:
    item=inspect(name);value={k:item[k] for k in ('Id','Image','RestartCount')};value['StartedAt']=item['State']['StartedAt']
    manifest['unrelated_containers'][name]=value
ingest=inspect('homecontrol-ingest');manifest.update(ingest_container_id=ingest['Id'],ingest_image_id=ingest['Image'])
expected=manifest['backend_sources']
code='''import json,hashlib,ast;from pathlib import Path
expected=EXPECTED
for name,digest in expected.items():
 p=Path('/app',name);assert hashlib.sha256(p.read_bytes()).hexdigest()==digest,name
 if p.suffix=='.py':ast.parse(p.read_text())
print(json.dumps({'ok':True,'backend_sources_verified':len(expected)}))
'''.replace('EXPECTED',repr(expected))
report=json.loads(command(['docker','run','--rm','--pull','never','--network','none','--read-only',
    '--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',
    manifest['services']['backend']['candidate_image_id'],'-B','-c',code]))
manifest['immutable_function_sha256']=digest((KIT/'payload/db/consumer_constraint_drafts.sql').read_text().split('$$')[1].encode())
manifest['previous_frontend_index_sha256']=parent['frontend_index_sha256']
for name,digest_value in json.loads((DEV/'payload-manifest.json').read_text()).items():
    assert digest((KIT/'payload'/name).read_bytes())==digest_value,name
(KIT/'release-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
(KIT/'build-result.json').write_text(json.dumps({**report,'production_changed':False,
    'images':{name:value['candidate_image_id'] for name,value in manifest['services'].items()}},indent=2)+'\n')
print(json.dumps({**report,'production_changed':False}))
