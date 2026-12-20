import importlib.util,json,hashlib,time,io,tarfile
from pathlib import Path
r=Path('/srv/docker/homecontrol');rel=r/'docs/audit-evidence/energy-release/utility-clock-ui-20261201';out=rel.with_name(rel.name+'-execution')
s=importlib.util.spec_from_file_location('repair',rel/'release.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);engine=m.engine;manifest=engine.manifest();e=engine.guard.Engine()
assert engine.guard.digest(Path(manifest['compose_file']).read_bytes())==manifest['promoted_compose_sha256']
runtime={}
for role,name in [('backend','homecontrol-backend'),('frontend','homecontrol-frontend'),('ingest','homecontrol-ingest')]:
 c=e.inspect(name);assert c['State']['Health']['Status']=='healthy' and c['RestartCount']==0
 assert not c['State'].get('OOMKilled',False)
 if role=='backend':assert c['Id']==manifest['services']['backend']['baseline_container_id']
 if role=='ingest':assert c['Id']==manifest['ingest_container_id'] and c['Image']==manifest['ingest_image_id']
 else:assert c['Image']==manifest['services'][role]['candidate_image_id']
 runtime[role]={'id':c['Id'],'image':c['Image'],'healthy':True,'restarts':0}
e.sources('homecontrol-backend',manifest['backend_sources']);e.probes('homecontrol-backend');e.frontend('homecontrol-frontend',manifest['frontend_index_sha256'])
expected=json.loads((rel/'frontend-dist-sha256.json').read_text())
raw=engine.guard.command(['docker','exec','homecontrol-frontend','tar','-C','/usr/share/nginx/html','-cf','-','.'])
with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
 actual={item.name.removeprefix('./'):hashlib.sha256(archive.extractfile(item).read()).hexdigest() for item in archive.getmembers() if item.isfile()}
assert actual==expected
semantic=m.probe(e)
code="""import json,urllib.request
get=lambda p:json.load(urllib.request.urlopen('http://127.0.0.1:5000'+p,timeout=20))
s=get('/api/utility/saldo?refresh=1');p=get('/api/utility/p1/phases?period=day&refresh=1');h=get('/api/power-wall/energy-history?window=day&refresh=1')
print(json.dumps(dict(live_received_at=get('/api/utility/p1')['received_at'],generated_at=s['generated_at'],last_sample_at=s['last_sample_at'],daily_balance_kwh=s['daily']['balance_kwh'],annual_balance_kwh=s['annual']['balance_kwh'],annual_reason=s['annual'].get('reason'),phase_covered_seconds=p['covered_seconds'],phase_valid_samples=p['valid_samples'],grid_known_buckets=[sum(v is not None for v in x['values_kwh']) for x in h['series'] if x['role'] in ['grid_import','grid_export']],site_states=[get('/api/power-wall/'+v)['state'] for v in ['energy-readiness','energy-power','energy-balance']],saldo_daily_quality=s['data_quality'].get('daily_samples'),phase_quality=p['data_quality'],physical_house_balance=h['balance'])))
"""
def read():return json.loads(engine.guard.command(['docker','exec','homecontrol-backend','python','-B','-c',code],timeout=100))
a=read();assert a['daily_balance_kwh'] is not None and a['annual_balance_kwh'] is not None
assert a['phase_covered_seconds']>0 and a['phase_valid_samples']>0 and all(a['grid_known_buckets']) and a['site_states']==['disabled']*3
time.sleep(12);b=read();assert b['live_received_at']>a['live_received_at']
result={'ok':True,'runtime':runtime,'compose_matches':True,'backend_sources_match':True,'frontend_index_matches':True,'frontend_dist_files_verified':len(actual),'backend_not_restarted':True,'semantic_acceptance':semantic,'ingest_not_restarted':True,'checks_changed_production':False,'initial':a,'after_12_seconds':b,'longer_observation_complete':False}
(out/'post-deploy-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps(result))
