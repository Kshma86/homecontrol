"""Explicit container-only apply acceptance: canonical targets must be disposable tmpfs."""
import os
import fcntl
from pathlib import Path
import stat
import subprocess
import sys
import unittest

from test_secret_restore import SecretRestoreTest, BASE, ENV_PATH


class SecretApplyLab(SecretRestoreTest):
    def setUp(self):
        mounts = Path('/proc/self/mountinfo').read_text().splitlines()
        if os.environ.get('HC_SECRET_APPLY_LAB') != '1' or not all(
                any(line.split()[4] == target and ' - tmpfs ' in line for line in mounts)
                for target in ('/srv/docker/homecontrol', '/etc/homecontrol')):
            raise RuntimeError('Apply acceptance requires disposable container tmpfs targets')
        super().setUp()
        self.live = Path('/')/ENV_PATH
        self.live.parent.mkdir(parents=True, exist_ok=True)
        self.live.write_text('BEFORE=synthetic\n'); self.live.chmod(0o640)

    def test_apply_shell_overwrite_and_cli_rollback(self):
        before_mode = self.live.parent.stat().st_mode & 0o777
        result = self.shell(self.archive([('srv', 'dir', ''), ('srv/docker/homecontrol/infra', 'dir', '')]),
                            ['--apply', '--confirm'])
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.result(result.stdout)
        self.assertEqual(self.live.read_bytes(), b'AFTER=synthetic\n')
        self.assertEqual(stat.S_IMODE(self.live.stat().st_mode), 0o600)
        self.assertEqual(self.live.parent.stat().st_mode & 0o777, before_mode)
        rollback = subprocess.run([sys.executable, str(BASE/'scripts/restore_archive.py'),
                                   'secrets-recover', report['run_id'], '/', '--apply',
                                   '--recovery-root', str(self.stage/'secret-recovery'),
                                   '--confirm', 'ROLLBACK'], capture_output=True, text=True)
        self.assertEqual(rollback.returncode, 0, rollback.stderr)
        self.assertEqual(self.live.read_text(), 'BEFORE=synthetic\n')
        self.assertEqual(self.live.stat().st_mode & 0o777, 0o640)

    def test_apply_shell_late_invalid_member_keeps_existing_secret(self):
        for name, kind, data in [('outside/probe', 'file', b'bad'), ('../escape', 'file', b'bad'),
                                 ('etc/homecontrol/link', 'symlink', '/tmp')]:
            with self.subTest(name=name):
                result = self.shell(self.archive([(name, kind, data)]), ['--apply', '--confirm'])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.live.read_text(), 'BEFORE=synthetic\n')

    def test_apply_respects_common_backup_lock(self):
        lock = Path('/srv/docker/homecontrol/backups/homecontrol-backup.lock')
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open('a+b') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.shell(self.archive(), ['--apply', '--confirm'])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('busy', result.stderr)
        self.assertEqual(self.live.read_text(), 'BEFORE=synthetic\n')

    def test_apply_shell_io_failure_reports_partial_and_cli_recovers(self):
        wrapper = self.bin/'python3'
        wrapper.write_text('#!'+sys.executable+'\n'+'''
import errno, runpy, sys
sys.path.insert(0, '''+repr(str(BASE/'infra/backend'))+''')
import backup_restore
original = backup_restore._install
def fail(entry, stage, created):
    original(entry, stage, created)
    if entry['path'].endswith('/.env'):
        raise OSError(errno.ENOSPC, 'synthetic post-replace disk failure')
backup_restore._install = fail
script = sys.argv.pop(1)
runpy.run_path(script, run_name='__main__')
'''); wrapper.chmod(0o755)
        result = self.shell(self.archive(), ['--apply', '--confirm'])
        self.assertEqual(result.returncode, 2, result.stderr)
        report = self.result(result.stdout)
        self.assertEqual(report['state'], 'partial')
        self.assertEqual(self.live.read_bytes(), b'AFTER=synthetic\n')
        rollback = subprocess.run([sys.executable, str(BASE/'scripts/restore_archive.py'),
                                   'secrets-recover', report['run_id'], '/', '--apply',
                                   '--recovery-root', str(self.stage/'secret-recovery'),
                                   '--confirm', 'ROLLBACK'], capture_output=True, text=True)
        self.assertEqual(rollback.returncode, 0, rollback.stderr)
        self.assertEqual(self.live.read_text(), 'BEFORE=synthetic\n')


if __name__ == '__main__': unittest.main()
