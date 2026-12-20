"""Restore the reviewed source snapshot into a new directory; never overwrite."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent


def restore(destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('destination_already_exists')
    manifests = {}
    for tree in ('backend', 'frontend'):
        files = json.loads((HERE / (tree + '-source-manifest.json')).read_text())['files']
        for name, expected in files.items():
            path = HERE / 'source' / tree / name
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError('source_hash_mismatch: ' + tree + '/' + name)
        manifests[tree] = files
    destination.mkdir(parents=True)
    for tree, files in manifests.items():
        for name, expected in files.items():
            target = destination / tree / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / 'source' / tree / name, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                raise ValueError('restored_hash_mismatch')
    return {'ok': True, 'backend_files': len(manifests['backend']),
            'frontend_files': len(manifests['frontend']), 'production_changed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination')
    print(json.dumps(restore(parser.parse_args().destination)))
