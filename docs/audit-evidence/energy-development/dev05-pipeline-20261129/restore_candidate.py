"""Restore the cumulative candidate into a new /tmp workspace, with hash checks."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'dev02-04-20261129'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((HERE / 'candidate-manifest.json').read_text())
    for path, expected in (
            (BASE / 'input-source.tar.gz', manifest['input_archive_sha256']),
            (BASE / 'source-selection.json', manifest['selection_sha256']),
            (BASE / 'create_workspace.py', manifest['workspace_helper_sha256']),
            (HERE / 'changes.patch', manifest['patch_sha256'])):
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Evidence hash mismatch: ' + path.name)
    spec = importlib.util.spec_from_file_location('energy_workspace', BASE / 'create_workspace.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    output = module.create(args.output, archive=BASE / 'input-source.tar.gz',
                           selection=json.loads((BASE / 'source-selection.json').read_text()))
    subprocess.run(['patch', '--batch', '--forward', '--directory', str(output),
                    '-p1', '-i', str(HERE / 'changes.patch')], check=True)
    for name, expected in manifest['source_sha256'].items():
        data = module.checked_path(output, name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('Restored candidate hash mismatch: ' + name)
    print(output)


if __name__ == '__main__':
    main()
