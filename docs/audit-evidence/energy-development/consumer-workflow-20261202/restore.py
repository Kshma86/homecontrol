"""Restore only the candidate payload into a new directory, verifying every hash."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

KIT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
target = parser.parse_args().output.resolve()
manifest = json.loads((KIT / 'payload-manifest.json').read_text())
for name, expected in manifest.items():
    source = KIT / 'payload' / name
    assert hashlib.sha256(source.read_bytes()).hexdigest() == expected, name
target.mkdir(parents=True, exist_ok=False)
for name, expected in manifest.items():
    destination = target / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(KIT / 'payload' / name, destination)
    assert hashlib.sha256(destination.read_bytes()).hexdigest() == expected, name
print(json.dumps({'ok': True, 'restored_files': len(manifest)}))
