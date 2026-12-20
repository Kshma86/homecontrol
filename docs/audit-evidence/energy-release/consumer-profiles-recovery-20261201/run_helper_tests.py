import json
from pathlib import Path
import subprocess
import sys

kit=Path(__file__).resolve().parent
result=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(kit),'-p','test_release.py','-v'],capture_output=True,timeout=30)
(kit/'helper-tests.log').write_bytes(result.stdout+result.stderr)
text=(result.stdout+result.stderr).decode()
assert result.returncode==0 and 'Ran 19 tests' in text and text.rstrip().endswith('OK')
report={'ok':True,'tests':19,'failures':0,'skips':0,'production_changed':False}
(kit/'helper-tests.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
