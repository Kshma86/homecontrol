"""Extract facts only; never import/execute upstream runtime or config."""
import ast,hashlib,json
from pathlib import Path
work=Path('/tmp/hc-grott-shadow-20261201');up=work/'upstream'
full=json.loads((up/'T06NNNNXMOD.json').read_text())
module=ast.parse((up/'grottconf.py').read_text())
for node in ast.walk(module):
 if isinstance(node,ast.Assign) and any(isinstance(t,ast.Attribute) and t.attr=='recorddict9' for t in node.targets):
  full.update(ast.literal_eval(node.value))
keys=['datalogserial','pvserial','date','pvstatus','pvpowerout','pvenergytoday','pvenergytotal']
layouts={name:{k:spec[k] for k in keys} for name,spec in full.items() if name in ['T06NNNNXMOD','T06NNNNXTL3']}
result=dict(upstream_commit='fb52e2d4ff3065f60db45a7c2c82f2ad7e9f8463',upstream='https://github.com/johanmeijer/grott',physical_compatibility_verified=False,layouts=layouts)
(work/'source/layouts.json').write_text(json.dumps(result,indent=2)+'\n')
lock=dict(repository='https://github.com/johanmeijer/grott',commit=result['upstream_commit'],files={n:hashlib.sha256((up/n).read_bytes()).hexdigest() for n in ['grottdata.py','grottconf.py','grottproxy.py','grottsniffer.py','T06NNNNXMOD.json','README.md']},normalization='UTF-8 LF, trailing newline; plugin text representation',derived_layouts_sha256=hashlib.sha256((work/'source/layouts.json').read_bytes()).hexdigest(),vendored_runtime_executed=False)
(work/'upstream-lock.json').write_text(json.dumps(lock,indent=2)+'\n')
print(json.dumps(result))
