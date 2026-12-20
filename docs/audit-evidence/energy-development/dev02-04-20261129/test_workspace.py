"""Boundary checks for the source restorer; all inputs are synthetic."""
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
import uuid

from create_workspace import create, save_archive


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='hc-energy-restore-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        (self.source / 'code.py').write_bytes(b'# synthetic public source\n')
        (self.source / '.env').write_text('SECRET=synthetic-not-selected')
        data = (self.source / 'code.py').read_bytes()
        self.selection = {'files': {'code.py': {'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}}}
        self.output = Path('/tmp/hc-energy-restored-test-' + uuid.uuid4().hex)
        self.addCleanup(lambda: __import__('shutil').rmtree(self.output, ignore_errors=True))

    def test_source_and_archive_roundtrip_copy_only_verified_regular_inputs(self):
        create(self.output, source=self.source, selection=self.selection)
        self.assertFalse((self.output / '.env').exists())
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o700)
        original = (self.output / 'code.py').read_bytes()
        archive = self.root / 'source.tar.gz'
        save_archive(self.source, archive, self.selection)
        __import__('shutil').rmtree(self.output)
        create(self.output, archive=archive, selection=self.selection)
        self.assertEqual((self.output / 'code.py').read_bytes(), original)

    def test_changed_source_never_looks_like_original_input(self):
        (self.source / 'code.py').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'Source changed'):
            create(self.output, source=self.source, selection=self.selection)
        self.assertFalse(self.output.exists())

    def test_symlink_source_and_output_are_rejected(self):
        (self.source / 'code.py').unlink()
        (self.source / 'code.py').symlink_to(self.source / '.env')
        with self.assertRaisesRegex(ValueError, 'Symlink'):
            create(self.output, source=self.source, selection=self.selection)
        self.output.symlink_to(self.source, target_is_directory=True)
        try:
            with self.assertRaises(ValueError):
                create(self.output, source=self.source, selection=self.selection)
        finally:
            self.output.unlink()

    def test_archive_links_extra_or_missing_members_and_traversal_are_rejected(self):
        for kind in ('link', 'extra', 'missing', 'traversal'):
            archive = self.root / (kind + '.tar.gz')
            with tarfile.open(archive, 'w:gz') as bundle:
                if kind != 'missing':
                    member = tarfile.TarInfo('../escape' if kind == 'traversal' else 'code.py')
                    if kind == 'link':
                        member.type = tarfile.SYMTYPE
                        member.linkname = '/etc/passwd'
                        bundle.addfile(member)
                    else:
                        data = (self.source / 'code.py').read_bytes()
                        member.size = len(data)
                        bundle.addfile(member, io.BytesIO(data))
                if kind == 'extra':
                    member = tarfile.TarInfo('unexpected.py')
                    bundle.addfile(member, io.BytesIO(b''))
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                create(self.output, archive=archive, selection=self.selection)
            self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)
