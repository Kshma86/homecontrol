import tempfile
import threading
import types
import unittest
from pathlib import Path
from jobs import Jobs

class RefreshedAdmission(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        for name in ('jobs','runs'):(self.base/name).mkdir()
        self.release=threading.Event();self.started=threading.Event();self.calls=0
        def execute():
            self.calls+=1;self.started.set();self.release.wait(3);return dict(verified=True)
        self.manager=Jobs(self.base,types.SimpleNamespace(BASE=self.base),execute=execute,
                          refreshed=types.SimpleNamespace(public_catalog=lambda:dict(fixed_snapshot=True)))
        def cleanup():
            self.release.set()
            for _ in range(100):
                if not self.manager.active:break
                __import__('time').sleep(.01)
        self.addCleanup(cleanup)
        self.request=dict(scenario='refreshed',request_id='a'*32)
    def test_refreshed_snapshot_duplicate_is_one_job(self):
        self.assertFalse(self.manager.submit(self.request)['duplicate']);self.assertTrue(self.started.wait(1))
        self.assertTrue(self.manager.submit(self.request)['duplicate']);self.assertEqual(self.calls,1)
    def test_snapshot_cannot_select_other_archive_or_time_or_path(self):
        for extras in (dict(start=1,end=2),dict(archive='other'),dict(path='/etc/shadow')):
            with self.subTest(extras=extras),self.assertRaises(ValueError):self.manager.submit(dict(self.request,**extras))
        self.assertEqual(self.calls,0)
    def test_refreshed_requires_verified_controller(self):
        self.manager.refreshed=None
        with self.assertRaises(ValueError):self.manager.submit(self.request)
        self.assertEqual(self.calls,0)

if __name__=='__main__':unittest.main()
