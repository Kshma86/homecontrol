"""Restore the isolated 884-file isolated lifecycle candidate from a verified 880-file parent."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parent', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    package = Path(__file__).resolve().parent
    manifest = json.loads((package / 'source-manifest.json').read_text())
    destination = args.destination.absolute()
    if not destination.is_relative_to(Path('/tmp')) or destination.exists():
        raise SystemExit('destination must be a new directory below /tmp')
    parent_manifest_path = package / 'parent-source-manifest.json'
    if sha(parent_manifest_path) != manifest['baseline_manifest_sha256']:
        raise SystemExit('parent manifest hash mismatch')
    parent_manifest = json.loads(parent_manifest_path.read_text())
    for name, digest in parent_manifest['source_sha256'].items():
        source = args.parent / name
        if source.is_symlink() or not source.is_file() or sha(source) != digest:
            raise SystemExit('parent source mismatch: ' + name)
    payload_names = set(manifest['added_sha256']) | set(manifest['changed_sha256'])
    sources = {}
    for name, digest in manifest['source_sha256'].items():
        source = (package / 'payload' if name in payload_names else args.parent) / name
        if source.is_symlink() or not source.is_file() or sha(source) != digest:
            raise SystemExit('source verification failed: ' + name)
        sources[name] = source
    destination.mkdir(parents=True)
    for name, source in sources.items():
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        assert sha(target) == manifest['source_sha256'][name]
        assert target.stat().st_ino != source.stat().st_ino or target.stat().st_dev != source.stat().st_dev
    print(json.dumps(dict(ok=True, verified_files=len(sources), shared_source_inodes=False,
                          destination=str(destination), production_changed=False)))


if __name__ == '__main__':
    main()
