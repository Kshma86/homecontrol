"""RA-01: actual shell entry point and shared journal/rollback, synthetic data only."""
import errno
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE/'scripts'))
sys.path.insert(0, str(BASE/'infra/backend'))
import backup_restore
from restore_archive import secrets, recover_secrets

ENV_PATH = 'srv/docker/homecontrol/infra/.env'


class SecretRestoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root/'bin'; self.bin.mkdir()
        age = self.bin/'age'
        age.write_text('#!/bin/sh\ncat "$FIXTURE_TAR"\nexit "${FIXTURE_AGE_EXIT:-0}"\n')
        age.chmod(0o755)
        self.identity = self.root/'identity'; self.identity.write_text('synthetic')
        self.bundle = self.root/'bundle.age'; self.bundle.write_text('synthetic')
        self.stage = self.root/'stage'

    def archive(self, extra=()):
        path = self.root/'fixture.tar.gz'
        with tarfile.open(path, 'w:gz') as output:
            for name, kind, data in [('SECRETS_BUNDLE_CONTENTS.txt', 'file', b'fixture'),
                                     (ENV_PATH, 'file', b'AFTER=synthetic\n')]+list(extra):
                member = tarfile.TarInfo(name); member.mode = 0o777
                if kind == 'file':
                    member.size = len(data); output.addfile(member, io.BytesIO(data))
                else:
                    member.type = {'dir': tarfile.DIRTYPE, 'symlink': tarfile.SYMTYPE,
                                   'hardlink': tarfile.LNKTYPE, 'fifo': tarfile.FIFOTYPE}[kind]
                    member.linkname = str(data); output.addfile(member)
        return path

    def shell(self, archive, args=(), env=None):
        environment = {**os.environ, 'BASE': str(self.root),
                       'PATH': str(self.bin)+':'+os.environ['PATH'],
                       'AGE_IDENTITY_FILE': str(self.identity), 'FIXTURE_TAR': str(archive),
                       'HC_RESTORE_STAGING_DIR': str(self.stage), 'TMPDIR': str(self.root),
                       **(env or {})}
        return subprocess.run(['bash', str(BASE/'scripts/restore_secrets_bundle.sh'),
                               *args, str(self.bundle)], env=environment, text=True, capture_output=True)

    def result(self, output):
        return next(json.loads(line) for line in output.splitlines() if line.startswith('{'))

    def test_shell_rejects_entire_invalid_bundle_before_secret_writes(self):
        for name, kind, data in [('outside-component/probe.txt', 'file', b'outside'),
                                 ('../escape.txt', 'file', b'escape'),
                                 ('/etc/probe', 'file', b'absolute'),
                                 ('etc/homecontrol/link', 'symlink', '/tmp'),
                                 ('etc/homecontrol/hard', 'hardlink', ENV_PATH),
                                 ('etc/homecontrol/fifo', 'fifo', ''),
                                 (ENV_PATH, 'file', b'duplicate'),
                                 (ENV_PATH+'/child', 'file', b'collision')]:
            with self.subTest(name=name):
                result = self.shell(self.archive([(name, kind, data)]))
                self.assertNotEqual(result.returncode, 0, result.stdout+result.stderr)
                self.assertFalse(list(self.stage.rglob('.env')))
                self.assertFalse(list(self.stage.rglob('probe.txt')))
                self.assertFalse(list(self.root.glob('tmp.*')))

    def test_shell_private_modes_journal_and_unique_staging(self):
        destinations = []
        for _ in range(2):
            result = self.shell(self.archive())
            self.assertEqual(result.returncode, 0, result.stderr)
            report = self.result(result.stdout)
            self.assertEqual(report['state'], 'completed')
            target = Path(report['secret_target']); destinations.append(target)
            for path in (target/ENV_PATH, Path(report['journal'])):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE((target/'srv').stat().st_mode), 0o700)
        self.assertNotEqual(*destinations)

    def test_decryption_failure_with_output_never_reaches_target(self):
        result = self.shell(self.archive(), env={'FIXTURE_AGE_EXIT': '1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.stage.exists())
        self.assertFalse(list(self.root.glob('tmp.*')))

    def test_apply_requires_confirmation_before_decryption(self):
        result = self.shell(self.archive(), ['--apply'])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--apply --confirm', result.stderr)
        self.assertFalse(self.stage.exists())

    def test_explicit_root_guards_and_recovery_overlap(self):
        archive = self.archive()
        for root in ('/', '//', '/tmp/..'):
            with self.subTest(root=root), self.assertRaises(ValueError):
                secrets(archive, root)
        with self.assertRaises(ValueError): secrets(archive, self.root/'custom', apply=True)
        target = self.root/'target'
        with self.assertRaises(ValueError): secrets(archive, target, recovery_root=target/'srv')
        self.assertFalse(target.exists())

    def test_destination_collisions_are_preflighted_and_existing_modes_preserved(self):
        target = self.root/'destination'; (target/'etc/homecontrol').mkdir(parents=True)
        directory = target/'etc'; directory.chmod(0o755)
        link = target/'etc/homecontrol/late'
        link.symlink_to(self.root/'outside')
        archive = self.archive([('etc', 'dir', ''), ('etc/homecontrol/late', 'file', b'new')])
        with self.assertRaises(ValueError): secrets(archive, target)
        self.assertFalse((target/ENV_PATH).exists())
        link.unlink(); link.mkdir()
        with self.assertRaises(ValueError): secrets(archive, target)
        self.assertFalse((target/ENV_PATH).exists())
        link.rmdir()
        old = target/ENV_PATH; old.parent.mkdir(parents=True); old.write_text('BEFORE')
        self.assertTrue(secrets(archive, target)['ok'])
        self.assertEqual(old.read_bytes(), b'AFTER=synthetic\n')
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o755)

    def test_shell_write_failure_is_nonzero_with_journal_and_rollback(self):
        # Inject a disk failure in the child Python process while keeping the
        # actual shell decrypt/validate/apply/error-handling path intact.
        wrapper = self.bin/'python3'
        wrapper.write_text('''#!'''+sys.executable+'''
import errno, runpy, sys
sys.path.insert(0, '''+repr(str(BASE/'infra/backend'))+''')
import backup_restore
original = backup_restore._install
def fail(entry, stage, created):
    if entry['path'].endswith('/.env'):
        raise OSError(errno.ENOSPC, 'synthetic disk full')
    return original(entry, stage, created)
backup_restore._install = fail
script = sys.argv.pop(1)
runpy.run_path(script, run_name='__main__')
''')
        wrapper.chmod(0o755)
        result = self.shell(self.archive())
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn('restore kesz', result.stdout)
        report = self.result(result.stdout)
        self.assertTrue(report['recovery_required'])
        self.assertTrue(Path(report['journal']).is_file())
        recovered = recover_secrets(report['run_id'], report['secret_target'], self.stage/'secret-recovery')
        self.assertTrue(recovered['ok'])
        self.assertFalse((Path(report['secret_target'])/'SECRETS_BUNDLE_CONTENTS.txt').exists())

    def test_partial_overwrite_can_restore_preimage_and_reject_later_edits(self):
        target = self.root/'target'; old = target/ENV_PATH
        old.parent.mkdir(parents=True); old.write_text('BEFORE'); old.chmod(0o640)
        archive = self.archive([('etc/homecontrol/zz-last', 'file', b'last')])
        original = backup_restore._install
        # Names sort by depth first: fail on .env after zz-last was installed.
        def fail_env(entry, stage, created):
            result = original(entry, stage, created)
            if entry['path'] == ENV_PATH: raise OSError(errno.ENOSPC, 'synthetic post-replace failure')
            return result
        with patch.object(backup_restore, '_install', side_effect=fail_env):
            report = secrets(archive, target)
        self.assertFalse(report['ok']); self.assertEqual(old.read_bytes(), b'AFTER=synthetic\n')
        old.write_text('LATER EDIT')
        with self.assertRaises(ValueError): recover_secrets(report['run_id'], target, target.parent/'secret-recovery')
        old.write_bytes(b'AFTER=synthetic\n')
        recovered = recover_secrets(report['run_id'], target, target.parent/'secret-recovery')
        self.assertTrue(recovered['ok'])
        self.assertEqual(old.read_text(), 'BEFORE')
        self.assertEqual(stat.S_IMODE(old.stat().st_mode), 0o640)

    def test_new_secret_directory_is_private_even_when_apply_fails(self):
        target = self.root/'target'
        archive = self.archive([('etc/homecontrol/new', 'dir', '')])
        original = backup_restore._install
        def fail_file(entry, stage, created):
            if entry['type'] == 'file': raise OSError(errno.ENOSPC, 'synthetic disk full')
            return original(entry, stage, created)
        with patch.object(backup_restore, '_install', side_effect=fail_file):
            result = secrets(archive, target)
        self.assertFalse(result['ok'])
        self.assertEqual((target/'etc/homecontrol/new').stat().st_mode & 0o777, 0o700)

    def test_real_age_roundtrip_and_bad_identity(self):
        key = self.root/'real-key'
        subprocess.run(['age-keygen', '-o', str(key)], check=True, capture_output=True)
        recipient = subprocess.check_output(['age-keygen', '-y', str(key)], text=True).strip()
        self.bundle.unlink()
        subprocess.run(['age', '-r', recipient, '-o', str(self.bundle), str(self.archive())], check=True)
        result = self.shell(self.root/'unused', env={'PATH': os.environ['PATH'], 'AGE_IDENTITY_FILE': str(key)})
        self.assertEqual(result.returncode, 0, result.stderr)
        before = set(self.stage.iterdir())
        result = self.shell(self.root/'unused', env={'PATH': os.environ['PATH']})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(set(self.stage.iterdir()), before)


if __name__ == '__main__': unittest.main()
