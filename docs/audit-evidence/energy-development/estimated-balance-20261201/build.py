import json,os,subprocess,sys
from pathlib import Path
lab=Path('/tmp/hc-energy-monitor-work-20261201');role=sys.argv[1]
env=dict(os.environ,DOCKER_BUILDKIT='0')
p=subprocess.run(['docker','build','--network','none','--pull=false','-q',str(lab/(role+'-context'))],capture_output=True,env=env,timeout=180)
(lab/(role+'-build.log')).write_bytes(p.stdout+p.stderr)
if p.returncode:print(json.dumps({'ok':False,'role':role,'exit_code':p.returncode}));raise SystemExit(p.returncode)
image=next(s for s in reversed(p.stdout.decode().splitlines()) if s.startswith('sha256:'))
(lab/(role+'-image.id')).write_text(image+'\n');print(json.dumps({'ok':True,'role':role,'image':image}))
