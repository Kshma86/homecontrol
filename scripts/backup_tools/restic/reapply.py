#!/usr/bin/env python3
"""Reapply the pinned HC Restic selection after restoring the scripts tree."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path('/srv/docker/homecontrol')
TOOLS = ROOT / 'scripts/backup_tools/restic'
PREFIX = TOOLS / '0.20.0'
SHA = 'c109579d3a1a4d26094bef5400ac5645fceb1043414c05f51b8fb48272001c72'
UNITS = ('homecontrol-backup.service', 'homecontrol-ai-weekly-backup.service',
         'homecontrol-restic-check.service', 'homecontrol-full-ai-backup-request.service',
         'homecontrol-hostops.service')
PATH_VALUE = str(PREFIX) + ':/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
CONTENT = '[Service]\nEnvironment="PATH=' + PATH_VALUE + '"\n'
NAME = 'hc-restic-020.conf'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('action', choices=('check', 'apply', 'rollback'))
args = parser.parse_args()
if args.action != 'rollback':
    assert hashlib.sha256((PREFIX / 'restic').read_bytes()).hexdigest() == SHA


def systemctl(*values):
    return subprocess.check_output(['/usr/bin/systemctl', *values], text=True).strip()


def atomic(path, content=CONTENT):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    fd, temporary = tempfile.mkstemp(prefix='.hc-restic-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            os.fchmod(stream.fileno(), 0o644)
            stream.write(content); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


if args.action == 'check':
    for unit in UNITS:
        assert (Path('/etc/systemd/system') / (unit + '.d') / NAME).read_text() == CONTENT
        assert 'PATH=' + PATH_VALUE in systemctl('show', unit, '-p', 'Environment', '--value')
    print(json.dumps({'ok': True, 'version': '0.20.0', 'units': list(UNITS)}))
else:
    if os.geteuid() != 0:
        raise SystemExit('Run this recovery action as root')
    handles = []
    for name in ('ai-backup.lock', 'homecontrol-backup.lock'):
        handle = (ROOT / 'backups' / name).open('rb')
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        handles.append(handle)
    for path in Path('/var/lib/homecontrol-hostops/jobs').glob('*.json'):
        assert json.loads(path.read_text()).get('state') not in ('queued', 'running'), 'Host operation active'
    previous = {}
    for unit in UNITS:
        state = systemctl('show', unit, '-p', 'ActiveState', '--value')
        assert state == ('active' if unit == 'homecontrol-hostops.service' else 'inactive'), unit + ' is not idle'
        path = Path('/etc/systemd/system') / (unit + '.d') / NAME
        assert not path.is_symlink()
        if path.exists():
            assert path.read_text() == CONTENT, 'Refusing to replace a modified drop-in'
        previous[path] = path.read_text() if path.exists() else None
    try:
        for path in previous:
            if args.action == 'apply':
                atomic(path)
            else:
                path.unlink(missing_ok=True)
        systemctl('daemon-reload')
        systemctl('restart', 'homecontrol-hostops.service')
        assert systemctl('is-active', 'homecontrol-hostops.service') == 'active'
    except BaseException:
        for path, content in previous.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, content)
        systemctl('daemon-reload')
        systemctl('restart', 'homecontrol-hostops.service')
        raise
    print(json.dumps({'ok': True, 'action': args.action, 'repository_migrated': False}))
