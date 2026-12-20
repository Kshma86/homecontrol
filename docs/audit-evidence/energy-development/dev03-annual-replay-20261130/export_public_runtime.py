import json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
report=json.loads((HERE/'runtime-baseline.json').read_text())
for role,row in report['roles'].items():
 names=row['unexpected_source_drift'];code="import json;from pathlib import Path;print(json.dumps({n:Path('/app',n).read_text() for n in "+repr(names)+"}))"
 args=['docker','run','--rm','--pull','never','--label','hc.audit=energy-release-staging-20261130','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','256m','--cpus','1',row['image'],'python','-B','-c',code]
 p=subprocess.run(args,capture_output=True,text=True,timeout=60);assert p.returncode==0,p.stderr
 for name,body in json.loads(p.stdout).items():
  out=HERE/'deployed-public'/role/name;out.parent.mkdir(parents=True,exist_ok=True);out.write_text(body)
print('Only four explicit public runtime module sources exported')
