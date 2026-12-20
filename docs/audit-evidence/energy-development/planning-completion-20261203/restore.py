"""Restore sealed parent sources plus this release's overlays, to a new directory."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
parent=HERE.with_name('joint-planning-20261203')
for row in (parent/'SHA256SUMS').read_text().splitlines():
 expected,name=row.split('  ',1)
 if hashlib.sha256((parent/name).read_bytes()).hexdigest()!=expected:raise ValueError('parent_changed')
target=Path(sys.argv[1])
if target.exists():raise ValueError('new_destination_required')
subprocess.run([sys.executable,'-B',str(parent/'restore.py'),str(target)],check=True)
for tree in ('backend','frontend'):
 for source in (HERE/'payload'/tree).rglob('*'):
  if source.is_file() and (tree=='frontend' or source.suffix=='.py' and source.parent.name=='backend'):
   dest=target/tree/source.relative_to(HERE/'payload'/tree);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(source.read_bytes())
 manifest=json.loads((HERE/(tree+'-source-manifest.json')).read_text())['files']
 for name,expected in manifest.items():
  if hashlib.sha256((target/tree/name).read_bytes()).hexdigest()!=expected:raise ValueError('restored_source_hash_mismatch:'+name)
print(json.dumps(dict(ok=True,production_changed=False)))
