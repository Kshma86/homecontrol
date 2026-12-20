import datetime,json,subprocess,sys
from pathlib import Path
work=Path('/tmp/hc-identity-plan-20261201')
code='import sys,json,unittest;sys.path.insert(0,'+repr(str(work))+');r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName("test_inventory"));print(json.dumps(dict(tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped))));raise SystemExit(not(r.wasSuccessful() and r.testsRun==12 and not r.skipped))'
p=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,timeout=20);(work/'inventory-tests.log').write_bytes(p.stdout+p.stderr);assert p.returncode==0,p.stderr.decode()[-1500:]
test_summary=json.loads(p.stdout)
args=['docker','run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','128m','--pids-limit','32','--mount',f'type=bind,src={work},dst=/input,readonly','--entrypoint','python','sha256:5ab83e44d943e8a55c86cb3a0623cc85b52c2bfbd18d0cf1ea4573c70efb73ca','-B','/input/check_flask_map.py']
p=subprocess.run(args,capture_output=True,timeout=30)
if p.returncode:print(p.stderr.decode()[-1500:]);raise SystemExit(p.returncode)
r=json.loads(p.stdout);(work/'flask-map-check.json').write_text(json.dumps(r,indent=2)+'\n')
r.update(checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),inventory_tests=test_summary['tests'],inventory_test_failures=test_summary['failures'],inventory_test_errors=test_summary['errors'],inventory_test_skipped=test_summary['skipped']);(work/'validation.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
