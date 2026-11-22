from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import json,subprocess,uuid
OUT=Path('/srv/docker/homecontrol/docs/audit-evidence/hc41-esp-s14-20261121/final-live-20261121T193632')
IMAGE=subprocess.check_output(['docker','inspect','--format','{{.Image}}','homecontrol-backend'],text=True).strip()
CODE=r'''
import json,socket,sys
checks=json.load(sys.stdin);results=[]
for address,port,expected in checks:
 try:
  with socket.create_connection((address,port),timeout=2):reachable=True
  error=None
 except OSError as e:reachable=False;error=type(e).__name__
 results.append(dict(address=address,port=port,tcp_reachable=reachable,expected_reachable=expected,passed=reachable==expected,error_type=error))
print(json.dumps(results))
'''
def probe(row):
 network,checks=row;name='hc41-network-probe-'+uuid.uuid4().hex[:10]
 try:
  r=subprocess.run(['docker','run','--rm','--pull','never','-i','--name',name,'--network',network,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',IMAGE,'-B','-c',CODE],input=json.dumps(checks),capture_output=True,text=True,timeout=25)
  if r.returncode:raise RuntimeError('Network probe failed')
  return dict(network=network,checks=json.loads(r.stdout))
 finally:subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=15)
rows=[('homecontrol_default',[('172.19.0.9',1883,False),('172.19.0.9',1884,True),('192.168.1.133',1883,False)]),('host',[('127.0.0.1',1883,False),('192.168.1.133',1883,False),('::1',1883,False),('127.0.0.1',1884,True)])]
with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(probe,rows))
r=dict(observed_at=datetime.now(timezone.utc).isoformat(),results=results,passed=all(c['passed'] for row in results for c in row['checks']),checks=sum(len(row['checks']) for row in results),external_lan_probe=False,root_firewall_dump=False,mqtt_published=False)
(OUT/'network.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
