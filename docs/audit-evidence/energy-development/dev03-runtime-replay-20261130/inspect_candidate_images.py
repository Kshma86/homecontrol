"""Bind every baked source hash and runtime dependency report to new image IDs."""
import hashlib,json,subprocess
from pathlib import Path
import run_selected as lab
HERE=Path(__file__).resolve().parent
lab.LABEL='energy-runtime-replay-inspection-20261130'
expected=json.loads((HERE/'source-reference.json').read_text())['source_sha256'];expected_sha=hashlib.sha256(json.dumps(expected,sort_keys=True,separators=(',',':')).encode()).hexdigest()
report={'production_changed':False,'source_manifest_sha256':expected_sha,'images':{}}
for role in ('backend','ingest'):
    code='''import hashlib,importlib.metadata as md,json,sys
from pathlib import Path
m=json.loads(Path('/src/.hc-test-source.json').read_text())['source_sha256']
assert hashlib.sha256(json.dumps(m,sort_keys=True,separators=(',',':')).encode()).hexdigest()==EXPECTED
assert all(hashlib.sha256(Path('/src',n).read_bytes()).hexdigest()==h for n,h in m.items())
assert not Path('/app').exists()
import energy_site_aggregation,energy_site_storage
prefix='/src/infra/backend/' if ROLE=='backend' else '/src/apps/hc_ingest/'
assert energy_site_aggregation.__file__==prefix+'energy_site_aggregation.py'
assert energy_site_storage.__file__==prefix+'energy_site_storage.py'
path=Path(prefix,'requirements.lock');locked={line.split('==')[0]:line.split('==')[1] for line in path.read_text().splitlines() if '==' in line}
actual={n:md.version(n) for n in locked};diff={n:{'expected':locked[n],'actual':actual[n]} for n in locked if actual[n]!=locked[n]}
assert not (set(diff)-{'pip'}),diff
print(json.dumps(dict(source_files_verified=len(m),legacy_app_absent=True,python=sys.version,requirements=actual,dependency_differences=diff,module_paths={'aggregation':energy_site_aggregation.__file__,'storage':energy_site_storage.__file__},baked_sources=True)))
'''.replace('EXPECTED',repr(expected_sha)).replace('ROLE',repr(role))
    p=subprocess.run(lab.client_args(role)+[lab.image(role),'python','-B','-c',code],capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stderr
    result=json.loads(p.stdout)
    detail=json.loads(lab.call(['docker','image','inspect','--format','{"id":{{json .Id}},"cmd":{{json .Config.Cmd}},"working_dir":{{json .Config.WorkingDir}},"user":{{json .Config.User}}}',lab.image(role)]).stdout)
    assert detail['id']==lab.image(role);result.update(detail);report['images'][role]=result
(HERE/'candidate-image-verification.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'ok':True,'images':{r:{'id':v['id'],'sources':v['source_files_verified'],'dependency_differences':v['dependency_differences']} for r,v in report['images'].items()}}))
