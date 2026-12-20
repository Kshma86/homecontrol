import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
r=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(KIT),'-p','test_release.py','-v'],capture_output=True,timeout=30)
logs=r.stdout+r.stderr;(out/'tests.log').write_bytes(logs)
assert r.returncode==0 and logs.rstrip().endswith(b'OK') and b'skipped=' not in logs
tests=int(re.search(rb'Ran (\d+) tests?',logs).group(1))
report=dict(ok=True,tests=tests,skips=0,production_changed=False)
(out/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
