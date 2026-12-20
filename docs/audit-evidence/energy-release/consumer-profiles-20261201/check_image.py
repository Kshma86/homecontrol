"""Run API/regression tests against modules inside the actual candidate image."""
import json
from pathlib import Path
import subprocess

KIT=Path(__file__).resolve().parent;ROOT=KIT.parents[3]
manifest=json.loads((KIT/'release-manifest.json').read_text())
code='''import sys,unittest,json
sys.path[:0]=['/newtests','/parenttests','/regressions','/app']
suite=unittest.TestLoader().loadTestsFromNames(['test_energy_consumer_profiles','test_meter_history',
 'test_power_wall_service','test_energy_history_service','test_api_route_modules'])
r=unittest.TextTestRunner(verbosity=2).run(suite)
print(json.dumps({'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'skips':len(r.skipped)}))
sys.exit(not(r.wasSuccessful() and r.testsRun==62 and not r.skipped))
'''
args=['docker','run','--rm','--pull','never','--network','none','--read-only',
      '--memory','512m','--cpus','1','--pids-limit','128','--cap-drop','ALL',
      '--security-opt','no-new-privileges','--tmpfs','/tmp:rw,nosuid,nodev,size=64m']
for source,target in ((ROOT/'docs/audit-evidence/energy-development/consumer-profiles-20261201/payload/backend/tests','/newtests'),
                       (ROOT/'maintenance/boiler-play-chart-20261201/tests','/parenttests'),
                       (ROOT/'infra/backend/tests','/regressions')):
    args+=['--mount',f'type=bind,src={source},dst={target},readonly']
args+=['--entrypoint','python',manifest['services']['backend']['candidate_image_id'],'-B','-c',code]
result=subprocess.run(args,capture_output=True,timeout=60)
(KIT/'backend-image-tests.log').write_bytes(result.stdout+result.stderr)
if result.returncode:raise SystemExit('Candidate backend image tests failed')
report=json.loads(result.stdout.decode().splitlines()[-1]);report['candidate_image_tested']=True
(KIT/'backend-image-tests.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
