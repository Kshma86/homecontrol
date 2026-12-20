"""Rebuild the full candidate from the sealed previous frontend and this overlay."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
target=a.output.resolve()
if target.exists() or not target.is_relative_to(Path('/tmp')):p.error('Use a new directory under /tmp')
m=json.loads((KIT/'frontend-manifest.json').read_text())
subprocess.run([sys.executable,'-B',str(KIT.parent/'consumer-integration-20261202/restore_frontend.py'),
                '--output',str(target)],check=True)
for name,digest in m['parent_files'].items():assert hashlib.sha256((target/name).read_bytes()).hexdigest()==digest,name
for name in m['changed_files']:
    dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(KIT/'payload/frontend'/name,dest)
actual={str(p.relative_to(target)):hashlib.sha256(p.read_bytes()).hexdigest() for p in target.rglob('*') if p.is_file()}
assert actual==m['candidate_files']
print(json.dumps({'ok':True,'frontend_files':len(actual),'production_changed':False}))
