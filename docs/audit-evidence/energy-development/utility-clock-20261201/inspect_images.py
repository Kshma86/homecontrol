import importlib.util,json,hashlib,copy
from pathlib import Path
r=Path('/srv/docker/homecontrol');lab=Path('/tmp/hc-utility-clock-fix-20261201');out=r/'docs/audit-evidence/energy-release/utility-clock-20261201'
s=importlib.util.spec_from_file_location('release',r/'docs/audit-evidence/energy-release/site-foundation-20261130/release.py');mod=importlib.util.module_from_spec(s);s.loader.exec_module(mod);e=mod.Engine();parent=json.loads((mod.HERE/'release-manifest.json').read_text())
m={'release':'utility-clock-20261201','compose_file':parent['compose_file'],'compose_sha256':parent['promoted_compose_sha256'],'services':{},'disabled_flags':['ENERGY_SITE_ENABLED','ENERGY_SITE_POWER_ENABLED','ENERGY_SITE_AGGREGATION_ENABLED','ENERGY_SITE_STORAGE_ENABLED'],'planned_backend_interruption_seconds':120,'database_migration':False,'site_activation':False}
for role in ['backend','frontend']:
 info=parent['services'][role];current=e.inspect(info['container']);candidate=(lab/(role+'-image.id')).read_text().strip();old=e.image(current['Image']);new=e.image(candidate)
 assert current['Image']==info['candidate_image_id'] and old['Config']==new['Config']
 assert new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]==old['RootFS']['Layers']
 m['services'][role]={'role':role,'container':info['container'],'baseline_container_id':current['Id'],'previous_ref':current['Image'],'previous_image_id':current['Image'],'candidate_image_id':candidate}
raw=(r/'infra/docker-compose.yml').read_bytes();assert mod.digest(raw)==m['compose_sha256'];updated=raw
for info in m['services'].values():updated=updated.replace(('"image": "'+info['previous_ref']+'"').encode(),('"image": "'+info['candidate_image_id']+'"').encode())
m['promoted_compose_sha256']=mod.digest(updated);mod.promotion(raw,m)
ingest=e.inspect('homecontrol-ingest');m.update(ingest_container_id=ingest['Id'],ingest_image_id=ingest['Image'])
names=['p1_provenance_contract.py','energy_history_service.py','p1_phase_service.py','electricity_saldo_service.py'];source=Path('/tmp/hc-utility-clock-candidate-20261201/infra/backend')
m['previous_backend_sources']={n:parent['runtime_files']['backend']['source'][n] for n in names};m['backend_sources']={n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in names}
dist=lab/'frontend-output/dist';m['frontend_index_sha256']=hashlib.sha256((dist/'index.html').read_bytes()).hexdigest();files={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(dist.rglob('*')) if p.is_file()}
(out/'release-manifest.json').write_text(json.dumps(m,indent=2)+'\n');(out/'frontend-dist-sha256.json').write_text(json.dumps(files,indent=2)+'\n')
print(json.dumps({'ok':True,'image_configurations_preserved':True,'base_layers_preserved':True,'services':{k:v['candidate_image_id'] for k,v in m['services'].items()},'frontend_files':len(files),'ingest_unchanged':True}))
