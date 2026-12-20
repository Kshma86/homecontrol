"""Read-only acceptance after the user executes the authorized recovery deploy."""
import importlib.util
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PACKAGE=HERE.with_name('consumer-profiles-recovery-20261201')
spec=importlib.util.spec_from_file_location('consumer_recovery',PACKAGE/'release.py')
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
m=release.manifest();engine=release.Engine()
runtime={}
for role,info in m['services'].items():
    current=engine.inspect(info['container'])
    release.require(current['Image']==info['candidate_image_id'],'candidate_not_running: '+role)
    release.require(current['State'].get('Health',{}).get('Status')=='healthy','unhealthy_candidate: '+role)
    runtime[role]={k:current[k] for k in ('Id','Image','RestartCount')}
release.verify_unrelated(m,engine)
engine.sources('homecontrol-backend',m['backend_sources'])
engine.probes('homecontrol-backend')
engine.site_disabled('homecontrol-backend')
engine.frontend('homecontrol-frontend',m['frontend_index_sha256'])
utility=release.semantic_probe(engine)
report={'ok':True,'checks_changed_production':False,'runtime':runtime,'utility':utility,
        'unrelated_containers_unchanged':len(m['unrelated_containers']),
        'backend_source_hashes_verified':len(m['backend_sources'])}
(HERE/'postcheck.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
