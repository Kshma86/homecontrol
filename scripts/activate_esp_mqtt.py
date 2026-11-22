#!/usr/bin/env python3
"""Supervised stage/final/rollback for a sealed private ESP MQTT package."""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from prepare_esp_mqtt import EXTRA, ROOT, USER, VERSION, digest, run


def verify_package(package):
    package = Path(package).resolve()
    if package.parent != (ROOT/'backups/mqtt-access').resolve() or package.stat().st_mode & 0o077:
        raise ValueError('Expected a private MQTT package')
    manifest = json.loads((package/'manifest.json').read_text())
    for name, expected in manifest['files'].items():
        path = package/name
        if path.is_symlink() or not path.resolve().is_relative_to(package) or digest(path) != expected:
            raise ValueError('Package integrity check failed')
    if not manifest.get('build_verified') or not manifest.get('lab_verified'):
        raise ValueError('Firmware build and migration lab must be sealed before deployment')
    return manifest


def validate_live(payload, broker_log, now):
    live = payload.get('live') or {}
    if not live.get('mqtt_connected'):
        raise ValueError('HC broker connection is down')
    values = {}
    for key in ('esp_diag', 'esp_nano_status'):
        item = (live.get('topics') or {}).get(key) or {}
        age = now - item.get('timestamp', 0)
        if (not 0 <= age <= 40 or item.get('retain') is not False or
                item.get('connection_generation') != live.get('connection_generation')):
            raise ValueError('Fresh non-retained ESP/Nano samples required')
        values[key] = item.get('json') or {}
    diag, nano = values['esp_diag'], values['esp_nano_status']
    if diag.get('firmware_version') != VERSION or diag.get('mqtt_auth') != 'username_password' or diag.get('mqtt_port') != 1883:
        raise ValueError('Authenticated firmware identity missing')
    if not diag.get('boot_id') or nano.get('gateway_boot_id') != diag['boot_id']:
        raise ValueError('ESP/Nano samples belong to different boots')
    if not all(nano.get(key) is True for key in ('online', 'serial_healthy', 'state_valid')):
        raise ValueError('Fresh healthy Nano feedback required')
    if (nano.get('pump') != 0 or (nano.get('protection') or {}).get('valve_drive') != 0 or
            (nano.get('control') or {}).get('selected_mode') != 'manual' or
            (nano.get('season') or {}).get('profile') != 'winter'):
        raise ValueError('Supervised idle Manual/Winter handover required')
    if not re.search(r"New client connected .* as esp-irrigation-1-[0-9a-fA-F]+ .*u'"+USER+r"'", broker_log):
        raise ValueError('Recent broker-side authenticated ESP CONNECT evidence required')
    return dict(firmware=VERSION, boot_id=diag['boot_id'], nano_boot_id=nano.get('nano_boot_id'),
                fresh_authenticated_idle=True, physical_stop_verified=False)


def observe(container):
    code = ("import json,urllib.request; "
            "print(json.dumps(json.load(urllib.request.urlopen("
            "'http://127.0.0.1:5000/api/context/irrigation',timeout=12))))")
    payload = json.loads(run(['docker', 'exec', 'homecontrol-backend', 'python', '-B', '-c', code], text=True))
    # Docker may send broker logs to stderr. Capture both without exposing raw output.
    result = subprocess.run(['docker', 'logs', '--since', '10m', container],
                            capture_output=True, text=True, timeout=20, check=True)
    return validate_live(payload, result.stdout+result.stderr, time.time())


def current_hashes(folder):
    entries = {}
    for item in folder.iterdir():
        if item.is_symlink() or not item.is_file():
            raise ValueError('Unexpected broker directory entry')
        entries[item.name] = digest(item)
    return entries


def expected_hashes(package, phase):
    return current_hashes(package/phase)


def previous_phase(package, phase, before):
    permitted = {'stage': ('original',), 'final': ('stage',), 'rollback': ('stage', 'final')}
    for candidate in permitted[phase]:
        if before == expected_hashes(package, candidate):
            return candidate
    if phase == 'rollback':
        # Recover an interrupted stage/final write without overwriting unrelated
        # broker edits. Only our three exact files may be partially installed.
        original = expected_hashes(package, 'original')
        stable = {k: v for k, v in original.items() if k != 'mosquitto.conf'}
        actual = {k: v for k, v in before.items() if k not in EXTRA and k != 'mosquitto.conf'}
        known_configs = {digest(package/p/'mosquitto.conf') for p in ('original', 'stage', 'final')}
        extras_match = all(before[k] == digest(package/'stage'/k) for k in EXTRA if k in before)
        if actual == stable and before.get('mosquitto.conf') in known_configs and extras_match:
            return 'interrupted_known_transition'
    raise ValueError('Live broker drift or wrong phase; no files changed')


def atomic_install(target, data, owner):
    fd, name = tempfile.mkstemp(prefix='.hc41-', dir=target.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        os.chown(name, owner.st_uid, owner.st_gid)
        os.chmod(name, 0o600)
        os.replace(name, target)
        directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        if os.path.exists(name): os.unlink(name)


def install_phase(package, target, chosen, owner):
    if chosen != 'original':
        for name in EXTRA:
            atomic_install(target/name, (package/chosen/name).read_bytes(), owner)
    atomic_install(target/'mosquitto.conf', (package/chosen/'mosquitto.conf').read_bytes(), owner)
    if chosen == 'original':
        for name in EXTRA: (target/name).unlink(missing_ok=True)


def apply(package, phase):
    package = Path(package).resolve()
    manifest = verify_package(package)
    target = Path(manifest['broker_source'])
    allowed_root = ROOT/'infra/ssh'
    if target.is_symlink() or not target.resolve().is_relative_to(allowed_root.resolve()):
        raise ValueError('Unexpected live broker configuration path')
    record = json.loads(run(['docker', 'inspect', '--format',
        '{"image":{{json .Image}},"mounts":{{json .Mounts}},"ports":{{json .HostConfig.PortBindings}}}',
        manifest['container']], text=True))
    mounts = [m for m in record['mounts'] if m['Destination'] == '/mosquitto/config']
    if record['image'] != manifest['image'] or record['ports'] != manifest['ports'] or len(mounts) != 1 or mounts[0]['Source'] != str(target):
        raise ValueError('Live broker image/mount/ports changed; prepare a new package')
    before = current_hashes(target)
    matched = previous_phase(package, phase, before)
    proof = observe(manifest['container']) if phase == 'final' else {}
    # The canonical bundle must include the active broker directory AND the new
    # ESP provisioning material before an authenticated firmware is installed.
    if phase != 'rollback':
        secret_lines = [line.strip() for line in (ROOT/'secrets/manifest.txt').read_text().splitlines()]
        if not any(line in (str(package), str(package.relative_to(ROOT))) for line in secret_lines):
            raise ValueError('Add the private package to secrets/manifest.txt and create its encrypted backup first')
    if phase != 'rollback' and not (package/'backup-verified.json').is_file():
        raise ValueError('Verified encrypted provisioning backup required; see runbook')
    if phase != 'rollback':
        backup = json.loads((package/'backup-verified.json').read_text())
        if (backup.get('decrypted_readback_verified') is not True or
                backup.get('manifest_sha256') != digest(package/'manifest.json') or
                digest(backup['archive']) != backup.get('archive_sha256')):
            raise ValueError('Provisioning backup proof changed or is incomplete')
    owner = (target/'mosquitto.conf').stat()
    chosen = 'original' if phase == 'rollback' else phase
    # A write-ahead receipt preserves the precise recovery direction even if the
    # process is interrupted after installing the configuration but before restart.
    receipt = package/('activation-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json')
    status = dict(phase=phase, previous=matched, state='installing', proof=proof,
                  started_at=datetime.now(timezone.utc).isoformat(), physical_stop_verified=False)
    receipt.write_text(json.dumps(status, indent=2)+'\n'); receipt.chmod(0o600)
    try:
        install_phase(package, target, chosen, owner)
        run(['docker', 'restart', '--time', '20', manifest['container']], text=True)
        status['state'] = 'restarted_pending_live_acceptance'
    except Exception:
        status['state'] = 'failed_requires_recovery'
        try:
            previous = matched if matched in ('original', 'stage', 'final') else 'original'
            install_phase(package, target, previous, owner)
            run(['docker', 'restart', '--time', '20', manifest['container']], text=True)
            status['state'] = 'failed_previous_configuration_restored'
        except Exception:
            pass  # Preserve the recovery receipt even if the daemon is unavailable.
        raise
    finally:
        receipt.write_text(json.dumps(status, indent=2)+'\n')
    print(json.dumps(dict(phase=phase, state=status['state'], receipt=str(receipt), audit_closed=False)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True, type=Path)
    parser.add_argument('--phase', choices=('stage', 'final', 'rollback', 'check'), required=True)
    parser.add_argument('--output', type=Path, help='New, secret-free acceptance evidence file for --phase check')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--supervised', action='store_true', help='Confirmed supervised maintenance window with local physical stop')
    args = parser.parse_args()
    if args.phase == 'check':
        manifest = verify_package(args.package)
        actual = current_hashes(Path(manifest['broker_source']))
        if actual != expected_hashes(args.package, 'final'):
            raise SystemExit('Final authenticated broker configuration is not installed')
        proof = dict(observe(manifest['container']),
                     observed_at=datetime.now(timezone.utc).isoformat(),
                     authenticated_config_verified=True, audit_closed=False)
        if args.output:
            with args.output.open('x') as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(json.dumps(proof, indent=2)+'\n')
        print(json.dumps(proof))
        raise SystemExit(0)
    if not args.apply or not args.supervised or os.geteuid() != 0:
        parser.error('sudo, --apply and --supervised are required; this restarts the shared MQTT broker')
    os.umask(0o077)
    with open('/run/lock/hc41-esp-mqtt.lock', 'a') as lock, open(ROOT/'backups/homecontrol-backup.lock', 'a') as backup_lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(backup_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        apply(args.package, args.phase)
