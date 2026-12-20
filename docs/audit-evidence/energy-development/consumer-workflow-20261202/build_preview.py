import argparse
import json
from pathlib import Path
import subprocess
import hashlib

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();source=a.source.resolve();output=a.output.resolve();output.mkdir(parents=True,exist_ok=False)
m=json.loads((KIT/'frontend-manifest.json').read_text())
for name,digest in m['candidate_files'].items(): assert hashlib.sha256((source/name).read_bytes()).hexdigest()==digest,name
script='''cp -R /source /tmp/frontend && cp -R /cache /tmp/npm-cache && cd /tmp/frontend &&
npm ci --offline --ignore-scripts --no-audit --no-fund --cache /tmp/npm-cache &&
node -e 'require("esbuild").buildSync({entryPoints:["/lab/lab_entry.jsx"],bundle:true,outfile:"/output/app.js",jsx:"automatic",nodePaths:["/tmp/frontend/node_modules"]})'
'''
args=['docker','run','--rm','--pull','never','--network','none','--read-only','--user','1000:1000',
    '--memory','1g','--pids-limit','128','--cap-drop','ALL','--security-opt','no-new-privileges',
    '--tmpfs','/tmp:rw,exec,nosuid,nodev,size=512m']
for path,target,readonly in ((source,'/source',True),(KIT,'/lab',True),
    (Path('/srv/docker/homecontrol/maintenance/utility-p1-fields-20261116/frontend/source/.npm-cache'),'/cache',True),
    (output,'/output',False)):
    args+=['--mount',f'type=bind,src={path},dst={target}'+(',readonly' if readonly else '')]
with (output/'build.log').open('wb') as log:
    subprocess.run(args+[m['node_image'],'sh','-c',script],stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
(output/'index.html').write_text('<!doctype html><html lang="hu" data-theme="dark"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="stylesheet" href="/app.css"><title>HC korlátlabor</title><div id="root"></div><script src="/app.js"></script></html>')
(output/'manifest.json').write_text(json.dumps({name:hashlib.sha256((output/name).read_bytes()).hexdigest() for name in ('app.js','app.css','index.html')},indent=2)+'\n')
print(json.dumps({'ok':True,'lab_shell':True,'production_changed':False}))
