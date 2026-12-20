"""Restore the isolated, hash-verified payload into a new directory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
target=p.parse_args().output.resolve()
manifest=json.loads((KIT/'payload-manifest.json').read_text())
for name,expected in manifest.items():
    assert hashlib.sha256((KIT/'payload'/name).read_bytes()).hexdigest()==expected,name
target.mkdir(parents=True,exist_ok=False)
for name,expected in manifest.items():
    dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(KIT/'payload'/name,dest)
    assert hashlib.sha256(dest.read_bytes()).hexdigest()==expected,name
print(json.dumps(dict(ok=True,restored_files=len(manifest))))
