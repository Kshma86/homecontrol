"""Restore the sealed parent source, then the two reviewed fixes into a NEW destination."""
import hashlib,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
parent=HERE.with_name('energy-workbench-20261202')
for row in (parent/'SHA256SUMS').read_text().splitlines():
 expected,name=row.split('  ',1)
 if hashlib.sha256((parent/name).read_bytes()).hexdigest()!=expected:raise ValueError('parent_changed')
subprocess.run([sys.executable,'-B',str(parent/'restore.py'),sys.argv[1]],check=True)
target=Path(sys.argv[1])/'backend'
for source in (HERE/'payload/backend').glob('*.py'):(target/source.name).write_bytes(source.read_bytes())
manifest=json.loads((HERE/'backend-source-manifest.json').read_text())['files']
for name,expected in manifest.items():
 if hashlib.sha256((target/name).read_bytes()).hexdigest()!=expected:raise ValueError('restored_source_hash_mismatch')
print(json.dumps(dict(ok=True,backend_files=len(manifest),production_changed=False)))
