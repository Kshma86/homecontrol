#!/usr/bin/env python3
"""Encrypt and read back the sealed ESP provisioning package without logging secrets."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

from prepare_esp_mqtt import ROOT, digest, private_write


def backup(package):
    package = Path(package).resolve()
    if package.parent != (ROOT/'backups/mqtt-access').resolve() or package.stat().st_mode & 0o077:
        raise ValueError('Expected private MQTT package')
    manifest_file = package/'manifest.json'
    manifest = json.loads(manifest_file.read_text())
    if not manifest.get('build_verified') or not manifest.get('lab_verified'):
        raise ValueError('Seal build and lab results first')
    files = dict(manifest['files'])
    files['manifest.json'] = digest(manifest_file)
    for name, expected in files.items():
        path = package/name
        if path.is_symlink() or not path.resolve().is_relative_to(package) or digest(path) != expected:
            raise ValueError('Package integrity check failed')
    archive = package.parent/(package.name+'.tar.gz.age')
    if archive.exists() or (package/'backup-verified.json').exists():
        raise ValueError('Refusing to overwrite provisioning backup')
    recipient_file = ROOT/'secrets/age-recipient.txt'
    recipient = next(line.strip() for line in recipient_file.read_text().splitlines()
                     if line.strip() and not line.startswith('#'))
    key = ROOT/'infra/ssh/homecontrol-secrets-age-key.txt'
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix='hc41-private-backup-') as folder:
        source = Path(folder)/'provisioning.tar.gz'
        restored = Path(folder)/'readback.tar.gz'
        with tarfile.open(source, 'w:gz') as tar:
            for name in files:
                tar.add(package/name, arcname=name, recursive=False)
        for command in (
                ['age', '-r', recipient, '-o', str(archive), str(source)],
                ['age', '-d', '-i', str(key), '-o', str(restored), str(archive)]):
            result = subprocess.run(command, capture_output=True, timeout=60)
            if result.returncode:
                raise RuntimeError('Encrypted provisioning backup/readback failed')
        with tarfile.open(restored, 'r:gz') as tar:
            entries = tar.getmembers()
            if len(entries) != len(files) or {m.name for m in entries} != set(files):
                raise ValueError('Archive member mismatch')
            for member in entries:
                if not member.isfile():
                    raise ValueError('Unexpected archive entry')
                with tar.extractfile(member) as stream:
                    if hashlib.sha256(stream.read()).hexdigest() != files[member.name]:
                        raise ValueError('Encrypted provisioning readback mismatch')
    archive.chmod(0o600)
    proof = dict(verified_at=datetime.now(timezone.utc).isoformat(), encrypted=True,
                 decrypted_readback_verified=True, files_verified=len(files),
                 manifest_sha256=digest(manifest_file), archive=str(archive),
                 archive_sha256=digest(archive), production_changed=False)
    private_write(package/'backup-verified.json', json.dumps(proof, indent=2)+'\n')
    print(json.dumps(dict(encrypted_backup=str(archive), readback_verified=True, files=len(files))))
    return proof


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True, type=Path)
    args = parser.parse_args()
    backup(args.package)

