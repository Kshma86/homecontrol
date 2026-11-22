from pathlib import Path
from datetime import datetime,timezone
from concurrent.futures import ThreadPoolExecutor
import json,subprocess,uuid
OUT=Path('/srv/docker/homecontrol/docs/audit-evidence/hc41-esp-s14-20261121/final-live-20261121T193632')
IMAGE=subprocess.check_output(['docker','inspect','--format','{{.Image}}','homecontrol-backend'],text=True).strip()
CODE=r'''
import json,socket,struct,sys,uuid
results=[]
for address,port,expected in json.load(sys.stdin):
 tcp=False;code=None;error=None
 try:
  with socket.create_connection((address,port),timeout=2) as s:
   tcp=True;s.settimeout(2)
   client=('hc41-net-'+uuid.uuid4().hex[:8]).encode()
   b=bytes([0,4])+b'MQTT'+bytes([4,2,0,10])+struct.pack('!H',len(client))+client
   s.sendall(bytes([16,len(b)])+b);r=b''
   while len(r)<4:
    v=s.recv(4-len(r))
    if not v:raise EOFError('No broker reply')
    r+=v
   if r[:3]!=bytes([32,2,0]):raise ValueError('Not CONNACK')
   code=r[3]
   if code==0:s.sendall(bytes([224,0]))
 except (OSError,EOFError,ValueError) as e:error=type(e).__name__
 results.append(dict(address=address,port=port,tcp_connected=tcp,connack_code=code,error_type=error,expected_connack=expected,passed=code==expected))
print(json.dumps(results))
'''
def probe(row):
 network,checks=row;name='hc41-net-mqtt-'+uuid.uuid4().hex[:10]
 try:
  r=subprocess.run(['docker','run','--rm','--pull','never','-i','--name',name,'--network',network,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',IMAGE,'-B','-c',CODE],input=json.dumps(checks),capture_output=True,text=True,timeout=30)
  if r.returncode:raise RuntimeError('Network MQTT probe failed')
  return dict(network=network,checks=json.loads(r.stdout))
 finally:subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=15)
rows=[('homecontrol_default',[('172.19.0.9',1883,None),('172.19.0.9',1884,5),('192.168.1.133',1883,None)]),('host',[('127.0.0.1',1883,None),('192.168.1.133',1883,None),('::1',1883,None),('127.0.0.1',1884,5)])]
with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(probe,rows))
r=dict(observed_at=datetime.now(timezone.utc).isoformat(),results=results,passed=all(c['passed'] for row in results for c in row['checks']),checks=sum(len(row['checks']) for row in results),external_lan_probe=False,root_firewall_dump=False,mqtt_published=False,interpretation='MQTT CONNACK proves broker reachability; TCP-only acceptance may be a Docker userland proxy')
(OUT/'network-mqtt.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
