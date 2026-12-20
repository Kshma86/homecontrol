"""Local immutable overlays from the actual accepted runtime; no deployment."""
import ast,hashlib,json,os,shutil,subprocess
from pathlib import Path
KIT=Path(__file__).resolve().parent;ROOT=KIT.parents[3]
DEV=ROOT/'docs/audit-evidence/energy-development/tariff-archive-ui-20261202'
digest=lambda raw:hashlib.sha256(raw).hexdigest()
def command(args):return subprocess.check_output(list(map(str,args)),stderr=subprocess.PIPE)
def inspect(name):return json.loads(command(['docker','inspect',name]))[0]
for line in (DEV/'SHA256SUMS').read_text().splitlines():
 expected,name=line.split('  ',1);assert digest((DEV/name).read_bytes())==expected,name
assert json.loads((DEV/'checks-frontend-final/result.json').read_text())['tests']==661
assert json.loads((DEV/'browser-first/result.json').read_text())['ok']
raw=(ROOT/'infra/docker-compose.yml').read_bytes();model=json.loads(raw)
patch={'ENERGY_TARIFF_EDITOR_ENABLED':'1','ENERGY_TARIFF_OPERATOR_MODE':'legacy_shared'}
assert isinstance(model['services']['backend'].get('environment',{}),dict)
assert not any(k in model['services']['backend']['environment'] for k in (*patch,'ENERGY_TARIFF_PUBLIC_ORIGIN'))
m=dict(release='tariff-costs-20261202',compose_file=str(ROOT/'infra/docker-compose.yml'),compose_sha256=digest(raw),environment_patch=patch,
 services={},disabled_flags=['ENERGY_SITE_ENABLED','ENERGY_SITE_POWER_ENABLED','ENERGY_SITE_AGGREGATION_ENABLED','ENERGY_SITE_STORAGE_ENABLED'],unrelated_containers={},
 development_manifest_sha256=digest((DEV/'payload-manifest.json').read_bytes()))
code="import json,hashlib;from pathlib import Path;print(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app').iterdir() if p.is_file() and p.suffix in ('.py','.json')}))"
m['previous_backend_sources']=json.loads(command(['docker','exec','--user','1000:1000','homecontrol-backend','python','-B','-c',code]));m['backend_sources']=dict(m['previous_backend_sources'])
base=json.loads((DEV/'app-base.json').read_text());assert m['previous_backend_sources']['app.py']==base['sha256']
for service in ('backend','frontend'):
 current=inspect('homecontrol-'+service);assert current['State']['Health']['Status']=='healthy'
 assert current['Image']==model['services'][service]['image']
 if service=='backend':assert current['Image']==base['image']
 image=inspect(current['Image']);directory=KIT/f'image-{service}';directory.mkdir()
 if service=='backend':
  runtime=directory/'runtime';runtime.mkdir()
  for p in sorted((KIT/'payload/backend').glob('*.py')):
   ast.parse(p.read_text());shutil.copyfile(p,runtime/p.name);m['backend_sources'][p.name]=digest(p.read_bytes())
  copy='COPY runtime/ /app/\n'
 else:
  shutil.copytree(DEV/'checks-frontend-final/dist',directory/'dist');copy='COPY dist/ /usr/share/nginx/html/\n'
  m['frontend_index_sha256']=digest((directory/'dist/index.html').read_bytes())
  m['frontend_files']={str(p.relative_to(directory/'dist')):digest(p.read_bytes()) for p in (directory/'dist').rglob('*') if p.is_file()}
  m['previous_frontend_index_sha256']=digest(command(['docker','exec',current['Name'],'cat','/usr/share/nginx/html/index.html']))
 (directory/'Dockerfile').write_text('FROM '+current['Image']+'\n'+copy)
 tag='homecontrol-'+service+':tariff-costs-20261202'
 with (KIT/f'build-{service}.log').open('wb') as log:
  subprocess.run(['docker','build','--pull=false','--network','none','-t',tag,str(directory)],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120,env={**os.environ,'DOCKER_BUILDKIT':'0'})
 candidate=inspect(tag);assert candidate['Config']==image['Config']
 assert candidate['RootFS']['Layers'][:len(image['RootFS']['Layers'])]==image['RootFS']['Layers']
 m['services'][service]=dict(container='homecontrol-'+service,role=service,baseline_container_id=current['Id'],previous_ref=current['Image'],previous_image_id=current['Image'],candidate_image_id=candidate['Id'])
 model['services'][service]['image']=candidate['Id']
model['services']['backend']['environment'].update(patch)
m['promoted_compose_sha256']=digest((json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode())
names=command(['docker','ps','-a','--filter','label=com.docker.compose.project=homecontrol','--format','{{.Names}}']).decode().splitlines()
for name in names:
 if name in ('homecontrol-backend','homecontrol-frontend'):continue
 item=inspect(name);value={k:item[k] for k in ('Id','Image','RestartCount')};value['StartedAt']=item['State']['StartedAt'];m['unrelated_containers'][name]=value
ingest=inspect('homecontrol-ingest');m.update(ingest_container_id=ingest['Id'],ingest_image_id=ingest['Image'])
m['schema_sql_sha256']={p.name:digest(p.read_bytes()) for p in (KIT/'payload/db').glob('*.sql')}
(KIT/'release-manifest.json').write_text(json.dumps(m,indent=2)+'\n')
report=dict(ok=True,production_changed=False,backend_sources=len(m['backend_sources']),frontend_files=len(m['frontend_files']),unrelated_containers=len(m['unrelated_containers']),images={n:v['candidate_image_id'] for n,v in m['services'].items()})
(KIT/'build-result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
