#!/usr/bin/env python3
"""Seal compiled ESP artifacts, verified rollback and the completed offline test evidence."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil

from prepare_esp_mqtt import ROOT, VERSION, digest


def seal(package, evidence):
    package = Path(package).resolve()
    evidence = Path(evidence).resolve()
    if package.parent != (ROOT/'backups/mqtt-access').resolve():
        raise ValueError('Unexpected private package path')
    manifest_path = package/'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    if manifest.get('build_verified'):
        raise ValueError('Refusing to reseal a release')
    for name, expected in manifest['files'].items():
        if digest(package/name) != expected:
            raise ValueError('Prepared package changed')
    if digest(ROOT/'firmware/irrigation/esp/esp.ino') != manifest['firmware_source_sha256']:
        raise ValueError('Canonical sketch changed after preparation')
    lab = json.loads((evidence/'broker-lab/broker.json').read_text())
    if not lab.get('ok') or lab.get('checks') != 24 or lab.get('image') != manifest['image'] or not lab.get('synthetic_credentials'):
        raise ValueError('Expected completed offline migration broker evidence')
    host = (evidence/'host-tests.log').read_text()
    unit = (evidence/'migration-tests.log').read_text()
    build = (evidence/'esp-build.log').read_text()
    if 'FAIL' in host or len(re.findall(r'^PASS ', host, re.M)) < 154 or not re.search(r'Ran 32 tests.*\n\nOK', unit, re.S):
        raise ValueError('Expected completed host and migration tests')
    flash = re.search(r'Sketch uses (\d+) bytes.*Maximum is (\d+)', build)
    ram = re.search(r'Global variables use (\d+) bytes.*Maximum is (\d+)', build)
    if not flash or not ram or int(flash[1]) > int(flash[2]) or int(ram[1]) > int(ram[2]):
        raise ValueError('Expected successful target build within memory limits')
    binary = package/'compiled/esp.ino.bin'
    password = (package/'esp.password').read_text().strip()
    if VERSION.encode() not in binary.read_bytes() or password.encode() not in binary.read_bytes():
        raise ValueError('Compiled application does not match provisioned identity')
    options = json.loads((package/'compiled/build.options.json').read_text())
    if options.get('fqbn') != 'esp32:esp32:esp32' or Path(options.get('sketchLocation', '')).resolve() != package/'esp':
        raise ValueError('Wrong target/sketch build')
    firmware = package/'firmware'
    firmware.mkdir(mode=0o700)
    for item in (package/'compiled').glob('esp.ino*.bin'):
        shutil.copyfile(item, firmware/item.name)
        (firmware/item.name).chmod(0o600)
    rollback = package/'rollback'
    (rollback/'esp').mkdir(parents=True, mode=0o700)
    (rollback/'firmware').mkdir(mode=0o700)
    old = ROOT/'firmware/irrigation/releases/s13a-uart-20261115'
    old_manifest = json.loads((old/'manifest.json').read_text())
    for source, target in (('source/esp/esp.ino', rollback/'esp/esp.ino'),
                           ('compiled/esp.ino.bin', rollback/'firmware/esp.ino.bin')):
        if digest(old/source) != old_manifest['files'][source]:
            raise ValueError('Historical rollback artifact changed')
        shutil.copyfile(old/source, target); target.chmod(0o600)
    # Intermediates contain credentials as well; keep only the sealed upload artifacts.
    shutil.rmtree(package/'compiled')
    manifest.update(build_verified=True, lab_verified=True,
                    flash_bytes=int(flash[1]), static_ram_bytes=int(ram[1]),
                    target=options['fqbn'], host_checks=154, python_tests=32, broker_checks=24,
                    evidence={p.relative_to(evidence).as_posix(): digest(p)
                              for p in sorted(evidence.rglob('*')) if p.is_file()})
    manifest['files'] = {p.relative_to(package).as_posix(): digest(p)
                         for p in sorted(package.rglob('*')) if p.is_file() and p != manifest_path}
    manifest_path.write_text(json.dumps(manifest, indent=2)+'\n')
    manifest_path.chmod(0o600)
    print(json.dumps(dict(package=str(package), firmware=VERSION, build_verified=True,
                          lab_verified=True, rollback_verified=True, production_changed=False)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    seal(args.package, args.evidence)

