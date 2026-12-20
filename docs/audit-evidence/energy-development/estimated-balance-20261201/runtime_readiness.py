import importlib.util,json,hashlib,time
from pathlib import Path
repo=Path('/srv/docker/homecontrol');rel=repo/'docs/audit-evidence/energy-release/estimated-balance-20261201';work=Path('/tmp/hc-energy-monitor-work-20261201')
spec=importlib.util.spec_from_file_location('release_module',rel/'release.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);m=json.loads((rel/'release-manifest.json').read_text());g=mod.engine.guard;e=g.Engine();g.promotion(Path(m['compose_file']).read_bytes(),m)
services={}
for role,info in m['services'].items():
 c=e.inspect(info['container']);assert c['Id']==info['baseline_container_id'] and c['Image']==info['previous_image_id'];assert c['State']['Health']['Status']=='healthy'
 env=dict(v.split('=',1) for v in c['Config']['Env'] if '=' in v);assert all(env.get(k,'').lower() not in ('1','true','yes','on') for k in m['disabled_flags'])
 services[role]=dict(image=c['Image'],healthy=True,restart_count=c['RestartCount'],baseline_matches=True,physical_site_flags_disabled=True)
i=e.inspect('homecontrol-ingest');assert i['Id']==m['ingest_container_id'] and i['Image']==m['ingest_image_id'];assert i['State']['Health']['Status']=='healthy'
e.sources('homecontrol-backend',m['previous_backend_sources']);e.probes('homecontrol-backend');e.site_disabled('homecontrol-backend')
quiet=e.quiet()
result=dict(ok=True,checked_at=time.time(),scope='runtime_and_artifact_readiness_only',release_ready=False,protected_environment_resolution_pending=True,services=services,quiet=quiet,ingest_unchanged=True,production_changed=False,physical_site_disabled=True)
(work/'runtime-readiness.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
