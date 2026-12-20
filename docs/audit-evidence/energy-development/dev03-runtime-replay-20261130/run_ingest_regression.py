"""Replay the shared Energy ingest tests in the pinned offline test image."""
import argparse,json,subprocess
from pathlib import Path
from run_selected import client_args,image

CODE="""import json,unittest
from pathlib import Path
from hc_test_suite import flatten
mods=sorted('tests.'+p.stem for p in Path('/src/infra/backend/tests').glob('test_energy_*.py') if not p.stem.endswith('_postgres'))+['tests.test_p1_provenance_pipeline','tests.test_health_routes','tests.test_startup_service']
mods=[m for m in mods if m not in ('tests.test_energy_site_api','tests.test_energy_history_service','tests.test_p1_provenance_pipeline','tests.test_health_routes','tests.test_startup_service')]
suite=unittest.defaultTestLoader.loadTestsFromNames(mods);tests={t.id():t for t in flatten(suite)}
assert tests
r=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests.values()))
print(json.dumps(dict(ok=r.wasSuccessful() and not r.skipped,tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),modules=mods,test_ids=list(tests))))
raise SystemExit(0 if r.wasSuccessful() and not r.skipped else 1)
"""

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    args.output.mkdir()
    p=subprocess.run(client_args('ingest')+[image('ingest'),'python','-B','-c',CODE],text=True,capture_output=True,timeout=180)
    (args.output/'ingest-unit.log').write_text(p.stderr+p.stdout)
    rows=[json.loads(s) for s in p.stdout.splitlines() if s.startswith('{')]
    report=rows[-1] if rows else dict(ok=False)
    report.update(returncode=p.returncode,image_id=image('ingest'),production_changed=False)
    (args.output/'ingest-unit-summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ('test_ids','modules')}))
    return p.returncode

if __name__=='__main__':raise SystemExit(main())
