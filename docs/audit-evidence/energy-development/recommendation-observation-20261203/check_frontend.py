import json
from pathlib import Path
import shlex
import subprocess

HERE=Path(__file__).resolve().parent
OUT=HERE/'frontend-final';OUT.mkdir(exist_ok=False)
(OUT/'preview').mkdir()
(OUT/'preview/index.html').write_bytes((HERE/'preview/index.html').read_bytes())
script="import{build}from'esbuild';await build({stdin:{contents:`import React from 'react';import{createRoot}from'react-dom/client';import EnergyWorkbench from './src/features/utility/EnergyWorkbench.jsx';import './src/styles.css';createRoot(document.getElementById('root')).render(<main><EnergyWorkbench/></main>);`,resolveDir:'/tmp/frontend',loader:'jsx'},bundle:true,format:'esm',outfile:'/output/preview/app.js',jsx:'automatic'});"
cmd='cp -R /source /tmp/frontend && cp -R /cache /tmp/npm-cache && cd /tmp/frontend && npm ci --offline --ignore-scripts --no-audit --no-fund --cache /tmp/npm-cache && node --test --test-concurrency=1 --test-reporter=tap tests/*.test.mjs && npm run build && cp -R dist /output/dist && node --input-type=module -e '+shlex.quote(script)
args=['docker','run','--rm','--network','none','--read-only','--user','1000:1000','--memory','1536m','--cpus','2','--pids-limit','256','--cap-drop','ALL','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=768m',
      '--mount','type=bind,src=/tmp/hc-recommendation-observation-source-20261203/frontend,dst=/source,readonly',
      '--mount','type=bind,src=/srv/docker/homecontrol/maintenance/utility-p1-fields-20261116/frontend/source/.npm-cache,dst=/cache,readonly',
      '--mount','type=bind,src='+str(OUT)+',dst=/output','sha256:8a32c8cf649a49915a66e81e7a609223c708d0adabf288ee3f4077d765542f85','sh','-c',cmd]
with (OUT/'tests-build.log').open('wb') as log:result=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=240)
assert result.returncode==0,'Check frontend-final/tests-build.log'
text=(OUT/'tests-build.log').read_text();assert '# tests 704\n' in text and '# fail 0\n' in text and '# skipped 0\n' in text
report=dict(ok=True,tests=704,new_tests=6,parent_tests=698,build=True,preview=True,production_changed=False)
(OUT/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
