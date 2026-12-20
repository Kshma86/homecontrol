import argparse
import hashlib
import json
from pathlib import Path
import shutil

kit = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--destination', required=True, type=Path)
parser.add_argument('--project-root', type=Path, default=Path('/srv/docker/homecontrol'))
args = parser.parse_args()
destination = args.destination.resolve()
if not destination.is_relative_to(Path('/tmp')) or destination.exists():
    parser.error('destination must be a new directory under /tmp')
manifest = json.loads((kit / 'source-manifest.json').read_text())
base = args.project_root / manifest['parent']
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
for name, expected in manifest['parent_files'].items():
    assert digest(base / name) == expected, name
shutil.copytree(base, destination)
for name in manifest['changed_files']:
    source = kit / 'payload/frontend' / name
    assert digest(source) == manifest['candidate_files'][name], name
    target = destination / name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
for name, expected in manifest['candidate_files'].items():
    assert digest(destination / name) == expected, name
print(json.dumps({'ok': True, 'source_files': len(manifest['candidate_files']),
                  'changed_files': len(manifest['changed_files']), 'destination': str(destination)}))
