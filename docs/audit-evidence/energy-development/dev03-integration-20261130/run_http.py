import datetime,json,subprocess
from pathlib import Path
from run_selected import client_args,image
root=Path(__file__).resolve().parent;out=root/'http-results';out.mkdir()
code="import json,unittest;from hc_test_suite import flatten;s=unittest.defaultTestLoader.loadTestsFromName('tests.test_energy_site_api');ids=[t.id() for t in flatten(s)];r=unittest.TextTestRunner(verbosity=2).run(s);print(json.dumps(dict(tests=r.testsRun,failures=len(r.failures),errors=len(r.errors),skipped=len(r.skipped),test_ids=ids)));raise SystemExit(0 if r.wasSuccessful() and not r.skipped else 1)"
args=client_args('backend')+[image('backend'),'python','-B','-c',code]
p=subprocess.run(args,capture_output=True,text=True,timeout=120);(out/'http.log').write_text(p.stderr+p.stdout)
rows=[json.loads(line) for line in p.stdout.splitlines() if line.startswith('{')];report=rows[-1] if rows else {}
report.update(returncode=p.returncode,image_id=image('backend'),scope='real Flask test client, synthetic services, no app workers or database connection',production_changed=False,invocation=args)
report['ok']=p.returncode==0 and report.get('tests')==7 and not any(report.get(n,1) for n in ('failures','errors','skipped'))
(out/'http-summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k not in ('test_ids','invocation')}));raise SystemExit(not report['ok'])
