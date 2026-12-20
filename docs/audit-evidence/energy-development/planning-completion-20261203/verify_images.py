import json,hashlib,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
release=HERE.parents[1]/'energy-release/planning-completion-20261203'
m=json.loads((release/'release-manifest.json').read_text())
def command(args,data=None):return subprocess.check_output(args,input=data,timeout=60)
for name,info in m['services'].items():
 old,new=[json.loads(command(['docker','image','inspect',info[key]]))[0] for key in ('previous_image_id','candidate_image_id')]
 assert old['Config']==new['Config'],name
 assert new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]==old['RootFS']['Layers'],name
program="import hashlib,json;expected="+repr(m['backend_sources'])+";assert all(hashlib.sha256(open('/app/'+name,'rb').read()).hexdigest()==sha for name,sha in expected.items());print(json.dumps({'ok':True,'backend_sources':len(expected)}))"
report=json.loads(command(['docker','run','--rm','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',m['services']['backend']['candidate_image_id'],'-B','-c',program]))
import shlex
script='set -eu\ncd /usr/share/nginx/html\nsha256sum '+shlex.join(m['frontend_files'])+'\n'
actual=command(['docker','run','--rm','-i','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','sh',m['services']['frontend']['candidate_image_id'],'-s'],script.encode()).decode()
assert {line.split('  ',1)[1]:line.split('  ',1)[0] for line in actual.splitlines()}==m['frontend_files']
report.update(frontend_dist_files=len(m['frontend_files']),image_configs_and_parent_layers_unchanged=True,production_changed=False)
(release/'image-verification.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
