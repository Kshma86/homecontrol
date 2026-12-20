import fcntl
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest
from jobs import Jobs, Busy

class Reset(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        for name in ('jobs','runs'):(self.base/name).mkdir()
        self.lab=types.SimpleNamespace(BASE=self.base)
        self.job=dict(request_id='a'*32,state='failed',started_at=1)
        self.path=self.base/'jobs'/('a'*32+'.json');self.path.write_text(json.dumps(self.job))
        self.original=self.path.read_bytes()
        self.manager=Jobs(self.base,self.lab,execute=lambda:None)
        self.request=dict(action='reset',request_id='b'*32)
    def test_reset_preserves_evidence_and_survives_reload(self):
        receipt=self.manager.reset(self.request)
        self.assertTrue(receipt['evidence_preserved'])
        self.assertEqual(self.path.read_bytes(),self.original)
        self.assertIsNone(self.manager.status()['latest'])
        restored=Jobs(self.base,self.lab,execute=lambda:None)
        self.assertIsNone(restored.status()['latest'])
        self.assertEqual(restored.status()['preserved_jobs'],1)
        self.assertTrue(restored.reset(self.request)['duplicate'])
        self.assertEqual(restored.session['generation'],receipt['generation'])
    def test_old_reset_does_not_replace_new_session(self):
        self.manager.reset(self.request)
        new=self.manager.reset(dict(action='reset',request_id='c'*32))
        self.manager.reset(self.request)
        self.assertEqual(self.manager.session['generation'],new['generation'])
    def test_active_job_and_controller_block_reset(self):
        self.manager.active='d'*32
        with self.assertRaises(Busy):self.manager.reset(self.request)
        self.manager.active=None
        with (self.base/'controller.lock').open('w') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with self.assertRaises(Busy):self.manager.reset(self.request)
        self.assertFalse((self.base/'session.json').exists())
    def test_unexpected_reset_fields_rejected(self):
        for request in ({},dict(self.request,host='source'),dict(self.request,action='drop_database')):
            with self.assertRaises(ValueError):self.manager.reset(request)

if __name__=='__main__':unittest.main()
