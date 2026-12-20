import argparse,hashlib,json,subprocess
from pathlib import Path
import run_selected as lab
HERE=Path(__file__).resolve().parent
INPUT='/tmp/hc-p1-tests-20261130'
MODULES=['test_ada_p1_service','test_ada_p1_history','test_ada_p1_mqtt','test_electricity_saldo','test_energy_history_service','test_energy_sample_contract','test_energy_adapters','test_energy_provenance_storage','test_p1_provenance_pipeline','test_p1_thinning','test_p1_recording','test_p1_sources','test_p1_phase_service','test_p1_reader_units','test_health_routes','test_startup_service']

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();args.output.mkdir();report={}
    files=json.loads((HERE/'runtime-files.json').read_text())
    def invoke(role,code,db=None,env=None):
        args=lab.client_args(role,db)+['--env','PYTHONPATH=/app:/src/infra/backend:/src/support','--volume',INPUT+':/src:ro']
        for k,v in (env or {}).items():args+=['--env',k+'='+v]
        p=subprocess.run(args+[lab.image(role),'python','-B','-c',code],capture_output=True,text=True,timeout=180)
        return p
    for role in ('backend','ingest'):
        code='import hashlib,json,importlib.util;from pathlib import Path;files='+repr(files[role]['source'])+';assert all(hashlib.sha256(Path("/app",n).read_bytes()).hexdigest()==h for n,h in files.items());assert all(importlib.util.find_spec(n[:-3]).origin=="/app/"+n for n in files);print(json.dumps(dict(ok=True,files=len(files))))'
        p=invoke(role,code);assert p.returncode==0,p.stderr;report[role+'_runtime_sources']=json.loads(p.stdout)
    code='''import json,unittest
mods=MODULES
suite=unittest.defaultTestLoader.loadTestsFromNames(['tests.'+m for m in mods])
def flatten(s):
 for t in s:
  if isinstance(t,unittest.TestSuite):yield from flatten(t)
  else:yield t
tests={t.id():t for t in flatten(suite)};assert tests
r=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests.values()))
print(json.dumps(dict(ok=r.wasSuccessful() and not r.skipped,tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),test_ids=list(tests))))
raise SystemExit(0 if r.wasSuccessful() and not r.skipped else 1)
'''.replace('mods=MODULES','mods='+repr(MODULES))
    p=invoke('backend',code);(args.output/'unit.log').write_text(p.stderr+p.stdout)
    rows=[json.loads(s) for s in p.stdout.splitlines() if s.startswith('{')];report['unit']=rows[-1] if rows else dict(ok=False)
    for module in ('test_energy_provenance_postgres','test_p1_source_postgres'):
        role,prefix,dbname=lab.MODULES[module]
        with lab.database(dbname) as (db,isolation):
            dsn='postgresql://postgres@127.0.0.1:5432/'+dbname
            env={'P1_SOURCE_TEST_DSN':dsn} if role=='ingest' else {prefix+'_TEST_POSTGRES':'1',prefix+'_TEST_DATABASE_URL':dsn}
            pgcode=code.replace('mods='+repr(MODULES),'mods='+repr([module]))
            p=invoke(role,pgcode,db,env);(args.output/(module+'.log')).write_text(p.stderr+p.stdout)
            rows=[json.loads(s) for s in p.stdout.splitlines() if s.startswith('{')];report[module]=rows[-1] if rows else dict(ok=False)
    report['ok']=all(v['ok'] for v in report.values());report['production_changed']=False
    (args.output/'summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:{a:b for a,b in v.items() if a!='test_ids'} if isinstance(v,dict) else v for k,v in report.items()}))
    return 0 if report['ok'] else 1
if __name__=='__main__':raise SystemExit(main())
