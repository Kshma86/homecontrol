"""Independent read-only verification; an explicit NEW output path is mandatory."""
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import time

HERE=Path(__file__).resolve().parent
RELEASE=HERE.with_name('estimated-balance-20261201')

def verify():
    spec=importlib.util.spec_from_file_location('estimated_balance_release',RELEASE/'release.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    m=mod.engine.manifest();e=mod.engine.guard.Engine();g=mod.engine.guard
    g.require(g.digest(Path(m['compose_file']).read_bytes())==m['promoted_compose_sha256'],'compose_not_promoted')
    runtime={}
    for role,info in m['services'].items():
        c=e.inspect(info['container'])
        g.require(c['Image']==info['candidate_image_id'],'wrong_runtime_image')
        g.require(c['State'].get('Health',{}).get('Status')=='healthy','unhealthy_runtime')
        env=dict(v.split('=',1) for v in c['Config'].get('Env',[]) if '=' in v)
        g.require(not any(env.get(k,'').lower() in ('true','1','yes','on') for k in m['disabled_flags']),'physical_site_enabled')
        runtime[role]={k:c[k] for k in ('Id','Image','RestartCount')}
    ingest=e.inspect('homecontrol-ingest')
    g.require(ingest['Id']==m['ingest_container_id'] and ingest['Image']==m['ingest_image_id'],'ingest_changed')
    e.sources('homecontrol-backend',m['backend_sources']);e.probes('homecontrol-backend')
    e.frontend('homecontrol-frontend',m['frontend_index_sha256'])
    raw=g.command(['docker','exec','homecontrol-frontend','tar','-C','/usr/share/nginx/html','-cf','-','.'],timeout=30)
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
        files={i.name.removeprefix('./'):hashlib.sha256(archive.extractfile(i).read()).hexdigest() for i in archive.getmembers() if i.isfile()}
    g.require(files==json.loads((RELEASE/'frontend-dist-sha256.json').read_text()),'frontend_assets_changed')
    utility=mod.probe(e)
    database=e.sql("""select json_build_object('site_revisions',(select count(*) from hc.energy_site_revision),
      'site_samples',(select count(*) from hc.energy_site_sample),'site_hours',(select count(*) from hc.energy_site_hour_rollup))""")
    g.require(database is not None and all(v==0 for v in database.values()),'physical_site_tables_changed')
    return dict(ok=True,checked_at=time.time(),release=m['release'],read_only=True,runtime=runtime,
                ingest_unchanged=True,backend_files_verified=len(m['backend_sources']),frontend_files_verified=len(files),
                physical_site_disabled=True,database=database,utility=utility,
                phase='independent_initial_acceptance_passed',longer_observation_complete=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    if args.output.exists() or args.output.is_symlink():
        print(json.dumps(dict(ok=False,error='refusing_to_overwrite_existing_evidence')));return 2
    try:result=verify()
    except Exception as exc:
        result=dict(ok=False,read_only=True,error=type(exc).__name__)
    with args.output.open('x') as out:out.write(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result));return 0 if result['ok'] else 2
if __name__=='__main__':raise SystemExit(main())
