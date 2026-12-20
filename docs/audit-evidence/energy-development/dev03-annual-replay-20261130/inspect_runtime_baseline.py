"""Read only public baked runtime source hashes from the two fixed current images."""
import hashlib,json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
SOURCE=Path('/tmp/hc-energy-annual-replay-20261130')
checks=json.loads((HERE/'source-checksums.json').read_text());original=json.loads(Path('/srv/docker/homecontrol/docs/audit-evidence/energy-development/dev02-04-20261129/source-selection.json').read_text())['files']
images={'backend':('sha256:0aa2819277b5ddffd98144c8ace4d66194aec9ea3df49b246bf4f92045db8c86','infra/backend/'),'ingest':('sha256:017310dbdf5792f1c14df26ef078605e6104510418fdae810ebd4001700c3d89','apps/hc_ingest/')}
report={'production_changed':False,'roles':{}}
for role,(iid,prefix) in images.items():
 files={n[len(prefix):]:h for n,h in checks.items() if n.startswith(prefix) and (('/' not in n[len(prefix):] and n.endswith('.py')) or n.startswith(prefix+'static/'))}
 code="import hashlib,json;from pathlib import Path;names="+repr(list(files))+";print(json.dumps({n:hashlib.sha256(Path('/app',n).read_bytes()).hexdigest() for n in names if Path('/app',n).is_file()}))"
 args=['docker','run','--rm','--pull','never','--label','hc.audit=energy-release-staging-20261130','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','256m','--cpus','1',iid,'python','-B','-c',code]
 p=subprocess.run(args,capture_output=True,text=True,timeout=60);assert p.returncode==0,p.stderr;actual=json.loads(p.stdout)
 drift=[];changed=[];added=[]
 for n,h in files.items():
  base=original.get(prefix+n,{}).get('sha256');observed=actual.get(n)
  if observed is not None and observed!=h and observed!=base:drift.append(n)
  if observed!=h:changed.append(n)
  if observed is None:added.append(n)
 report['roles'][role]={'image':iid,'candidate_files':files,'baseline_runtime_files':actual,'changed_or_added':changed,'added':added,'unexpected_source_drift':drift}
(HERE/'runtime-baseline.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({r:{k:v[k] for k in ('changed_or_added','added','unexpected_source_drift')} for r,v in report['roles'].items()}))
