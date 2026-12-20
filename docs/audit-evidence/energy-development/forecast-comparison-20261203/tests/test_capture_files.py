import json,tempfile,unittest
from pathlib import Path
from run import atomic_json
class CaptureFilesTests(unittest.TestCase):
 def test_written_document_is_complete(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'capture.json';atomic_json(p,{'forecast':list(range(100))});self.assertEqual(json.loads(p.read_text()),{'forecast':list(range(100))});self.assertEqual(len(list(Path(d).iterdir())),1)
 def test_old_capture_cannot_be_overwritten(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'capture.json';atomic_json(p,{'original':True});before=p.read_bytes()
   with self.assertRaises(FileExistsError):atomic_json(p,{'original':False})
   self.assertEqual(p.read_bytes(),before);self.assertEqual(len(list(Path(d).iterdir())),1)
 def test_nonfinite_capture_never_creates_file(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'capture.json'
   with self.assertRaises(ValueError):atomic_json(p,{'forecast':float('nan')})
   self.assertEqual(list(Path(d).iterdir()),[])
