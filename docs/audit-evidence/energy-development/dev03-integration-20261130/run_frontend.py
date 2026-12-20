import datetime,json,re,subprocess
from pathlib import Path
root=Path(__file__).resolve().parent;inputs=json.loads((root/'frontend-input.json').read_text());out=root/'frontend-results'
cmd=['docker','run','--rm','--pull','never','--label','hc.audit=energy-integration-20261130','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','1000:1000','--pids-limit','128','--memory','1536m','--cpus','1','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=768m','--mount','type=bind,src='+inputs['source']+',dst=/source,readonly','--mount','type=bind,src='+inputs['cache']+',dst=/cache,readonly','--mount','type=bind,src='+str(out)+',dst=/output','--env','NO_COLOR=1',inputs['node_image_id'],'sh','-c','cp -R /source /tmp/frontend && cp -R /cache /tmp/npm-cache && cd /tmp/frontend && npm ci --offline --ignore-scripts --no-audit --no-fund --cache /tmp/npm-cache && node --test --test-concurrency=1 --test-reporter=tap tests/*.test.mjs && npm run build && cp -R dist /output/dist']
started=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (out/'frontend.log').open('w') as log:p=subprocess.run(cmd,stdout=log,stderr=log,timeout=600)
text=(out/'frontend.log').read_text();counts={k:int(v) for k,v in re.findall(r'^# (tests|pass|fail|cancelled|skipped)\s+(\d+)\s*$',text,re.M)}
report=dict(started_at=started,finished_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),returncode=p.returncode,counts=counts,build_output_present=(out/'dist/index.html').is_file(),invocation=cmd,network='none',production_changed=False)
report['ok']=p.returncode==0 and counts.get('tests',0)>0 and not any(counts.get(n,1) for n in ('fail','cancelled','skipped')) and report['build_output_present']
(out/'frontend-summary.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='invocation'}));raise SystemExit(not report['ok'])
