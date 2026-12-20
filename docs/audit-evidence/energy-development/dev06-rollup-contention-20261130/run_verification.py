"""Verify only explicit source in read-only mounts and disposable DB namespaces."""
import argparse,hashlib,json,subprocess
from pathlib import Path
import run_selected as lab

HERE=Path(__file__).resolve().parent
SOURCE=Path('/tmp/hc-energy-rollup-contention-20261130')
UNIT=['test_energy_adapters','test_energy_balance','test_energy_history_service','test_energy_power','test_energy_provenance_storage','test_energy_readiness','test_energy_sample_contract','test_energy_site','test_energy_site_aggregation','test_energy_site_api','test_energy_storage']
INGEST_UNIT=[m for m in UNIT if m not in ('test_energy_site_api','test_energy_history_service')]

def invoke(role,modules,namespace=None,env=None):
    paths='/src/apps/hc_ingest:/src/infra/backend' if role=='ingest' else '/src/infra/backend:/src/apps/hc_ingest'
    args=lab.client_args(role,namespace)+['--env','PYTHONPATH='+paths,'--volume',str(SOURCE)+':/src:ro','--volume',str(HERE)+':/checks:ro']
    for k,v in (env or {}).items():args+=['--env',k+'='+v]
    code='''import hashlib,importlib,json,sys,unittest
from pathlib import Path
checks=json.loads(Path('/checks/source-checksums.json').read_text())
assert all(hashlib.sha256(Path('/src',n).read_bytes()).hexdigest()==h for n,h in checks.items())
import energy_site_storage,energy_site_aggregation
expected='/src/apps/hc_ingest/' if ROLE=='ingest' else '/src/infra/backend/'
assert energy_site_storage.__file__==expected+'energy_site_storage.py'
assert energy_site_aggregation.__file__==expected+'energy_site_aggregation.py'
suite=unittest.defaultTestLoader.loadTestsFromNames(['tests.'+n for n in MODULES])
r=unittest.TextTestRunner(verbosity=2).run(suite)
result=dict(ok=r.wasSuccessful() and not r.skipped,tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),source_files_verified=len(checks),role=ROLE,python=sys.version,modules=MODULES)
print(json.dumps(result));raise SystemExit(0 if result['ok'] else 1)
'''.replace('ROLE',repr(role)).replace('MODULES',repr(modules))
    p=subprocess.run(args+[lab.image(role),'python','-B','-c',code],capture_output=True,text=True,timeout=180)
    rows=[json.loads(line) for line in p.stdout.splitlines() if line.startswith('{')]
    result=rows[-1] if rows else dict(ok=False,tests=0,errors=1,returncode=p.returncode)
    return p,result

def main():
    global SOURCE
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--source',type=Path,required=True);parser.add_argument('--profile',action='append',choices=['backend-unit','ingest-unit',*[m for m in lab.MODULES if m!='test_p1_source_postgres']]);args=parser.parse_args()
    SOURCE=args.source.resolve();assert SOURCE.parent==Path('/tmp') and not args.source.is_symlink();args.output.mkdir();report={'ok':False,'production_changed':False,'profiles':{}}
    profiles=args.profile or ['backend-unit','ingest-unit','test_energy_site_aggregate_postgres','test_energy_site_postgres','test_energy_provenance_postgres']
    for profile in profiles:
        if profile in ('backend-unit','ingest-unit'):
            role=profile.split('-')[0];p,result=invoke(role,UNIT if role=='backend' else INGEST_UNIT)
        else:
            role,prefix,dbname=lab.MODULES[profile]
            with lab.database(dbname) as (name,isolation):
                env={prefix+'_TEST_POSTGRES':'1',prefix+'_TEST_DATABASE_URL':'postgresql://postgres@127.0.0.1:5432/'+dbname}
                p,result=invoke(role,[profile],name,env);result['isolation']=isolation
        (args.output/(profile+'.log')).write_text(p.stderr+p.stdout)
        report['profiles'][profile]=result
        (args.output/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({'profile':profile,'ok':result['ok'],'tests':result['tests'],'errors':result.get('errors')}),flush=True)
    report['ok']=all(v['ok'] for v in report['profiles'].values());(args.output/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    return 0 if report['ok'] else 1

if __name__=='__main__':raise SystemExit(main())
