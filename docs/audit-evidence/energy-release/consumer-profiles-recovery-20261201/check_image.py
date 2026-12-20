import json
import hashlib
from pathlib import Path
import subprocess

KIT=Path(__file__).resolve().parent;ROOT=KIT.parents[3]
m=json.loads((KIT/'release-manifest.json').read_text())
support=Path('/tmp/hc-utility-periods-restored-20261201')
recorded=json.loads((ROOT/'docs/audit-evidence/energy-development/utility-period-boundaries-20261201/source-manifest.json').read_text())['source_sha256']
checked={}
for name,digest in recorded.items():
    if name.startswith(('infra/backend/tests/','apps/hc_ingest/')):
        assert hashlib.sha256((support/name).read_bytes()).hexdigest()==digest,name
        checked[name]=digest
(KIT/'test-support-manifest.json').write_text(json.dumps(checked,indent=2)+'\n')
names=['test_energy_consumer_profiles','test_meter_history','test_power_wall_service',
 'test_energy_history_service','test_api_route_modules','test_electricity_saldo',
 'test_utility_clock_skew','test_saldo_receipt_context']
code='''import json,sys,unittest,hashlib,importlib
sys.path[:0]=['/recovery-tests','/profiles-tests','/parent-tests','/src/infra/backend/tests','/src/infra/backend','/app','/src/apps/hc_ingest']
for name,digest in EXPECTED.items():
 module=importlib.import_module(name.removesuffix('.py'))
 assert module.__file__=='/app/'+name,module.__file__
 assert hashlib.sha256(open(module.__file__,'rb').read()).hexdigest()==digest,name
suite=unittest.defaultTestLoader.loadTestsFromNames(NAMES)
r=unittest.TextTestRunner(verbosity=2).run(suite)
report={'ok':r.wasSuccessful() and not r.skipped,'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors),'skips':len(r.skipped),'candidate_image_tested':True}
print(json.dumps(report));sys.exit(not report['ok'])
'''.replace('NAMES',repr(names)).replace('EXPECTED',repr({n:m['backend_sources'][n] for n in ('energy_consumer_profiles.py','api_route_modules.py','power_wall_service.py','electricity_saldo_service.py')}))
args=['docker','run','--rm','--pull','never','--network','none','--read-only','--memory','512m',
      '--cpus','1','--pids-limit','128','--cap-drop','ALL','--security-opt','no-new-privileges',
      '--tmpfs','/tmp:rw,nosuid,nodev,size=64m']
for source,target in ((KIT,'/recovery-tests'),
    (ROOT/'docs/audit-evidence/energy-development/consumer-profiles-20261201/payload/backend/tests','/profiles-tests'),
    (ROOT/'maintenance/boiler-play-chart-20261201/tests','/parent-tests'),
    (Path('/tmp/hc-utility-periods-restored-20261201/infra/backend/tests'),'/src/infra/backend/tests'),
    (Path('/tmp/hc-utility-periods-restored-20261201/apps/hc_ingest'),'/src/apps/hc_ingest')):
    args+=['--mount',f'type=bind,src={source},dst={target},readonly']
args+=['--entrypoint','python',m['services']['backend']['candidate_image_id'],'-B','-c',code]
r=subprocess.run(args,capture_output=True,timeout=60)
(KIT/'backend-image-tests.log').write_bytes(r.stdout+r.stderr)
if r.returncode:raise SystemExit('Recovery image checks failed; see backend-image-tests.log')
report=json.loads(r.stdout.decode().splitlines()[-1]);(KIT/'backend-image-tests.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
