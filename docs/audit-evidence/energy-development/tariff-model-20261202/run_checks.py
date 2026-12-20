"""Run real calculation/reference tests from a restored payload, without services."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--payload',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();source=a.payload.resolve();out=a.output.resolve()
manifest=json.loads((KIT/'payload-manifest.json').read_text())
for name,expected in manifest.items():
    assert hashlib.sha256((source/name).read_bytes()).hexdigest()==expected,name
out.mkdir(parents=True,exist_ok=False)
script='''import json,sys,time,unittest
from pathlib import Path
started=time.monotonic()
suite=unittest.defaultTestLoader.discover(sys.argv[1])
result=unittest.TextTestRunner(verbosity=2).run(suite)
data=dict(ok=result.wasSuccessful(),tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),seconds=time.monotonic()-started)
Path(sys.argv[2]).write_text(json.dumps(data,indent=2)+'\\n')
sys.exit(0 if data['ok'] else 1)
'''
env=dict(os.environ,PYTHONPATH=str(source/'backend'),PYTHONDONTWRITEBYTECODE='1')
r=subprocess.run([sys.executable,'-B','-c',script,str(source/'backend/tests'),str(out/'result.json')],env=env,capture_output=True,timeout=60)
(out/'tests.log').write_bytes(r.stdout+r.stderr)
if (out/'result.json').is_file():print((out/'result.json').read_text())
else:print(r.stderr.decode(errors='replace'))
sys.exit(r.returncode)
