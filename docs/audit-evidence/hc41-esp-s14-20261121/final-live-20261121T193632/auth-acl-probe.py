from pathlib import Path
from datetime import datetime,timezone
import json,subprocess,uuid

PACKAGE=Path('/srv/docker/homecontrol/backups/mqtt-access/hc41-esp-s14-20261121')
OUT=Path('/srv/docker/homecontrol/docs/audit-evidence/hc41-esp-s14-20261121/final-live-20261121T193632')
IMAGE=subprocess.check_output(['docker','inspect','--format','{{.Image}}','homecontrol-backend'],text=True).strip()
PROGRAM=r'''
import json,socket,struct,sys,uuid
secrets=json.load(sys.stdin)
def field(s):
 b=s.encode();return struct.pack('!H',len(b))+b
def variable(n):
 b=bytearray()
 while True:
  v=n%128;n//=128;b.append(v|(128 if n else 0))
  if not n:return bytes(b)
def read(s,n):
 b=b''
 while len(b)<n:
  v=s.recv(n-len(b))
  if not v:raise RuntimeError('Early EOF')
  b+=v
 return b
def packet(s):
 h=read(s,1)[0];n=0;factor=1
 for _ in range(4):
  v=read(s,1)[0];n+=(v&127)*factor
  if not v&128:return h,read(s,n)
  factor*=128
 raise RuntimeError('Malformed MQTT length')
def connect(port,user=None,password=None):
 payload=field('hc41-final-probe-'+uuid.uuid4().hex[:10]);flags=2
 if user is not None:flags|=192;payload+=field(user)+field(password)
 body=field('MQTT')+bytes([5,flags])+struct.pack('!H',10)+bytes([0])+payload
 s=socket.create_connection(('127.0.0.1',port),timeout=4)
 s.sendall(bytes([16])+variable(len(body))+body)
 h,b=packet(s)
 if h!=32 or len(b)<3:raise RuntimeError('Missing CONNACK')
 return s,b[1]
def disconnect(s):
 try:s.sendall(bytes([224,0]))
 finally:s.close()
checks={}
for name,port,user,password,expected in [
 ('esp_valid',1883,'hc_esp_irrigation',secrets['esp'],0),
 ('esp_anonymous_denied',1883,None,None,135),
 ('esp_wrong_password_denied',1883,'hc_esp_irrigation','invalid-final-probe',135),
 ('hc_backend_valid',1884,'hc_backend',secrets['backend'],0),
 ('hc_anonymous_denied',1884,None,None,135),
 ('esp_cannot_use_internal_listener',1884,'hc_esp_irrigation',secrets['esp'],135)]:
 s,rc=connect(port,user,password);disconnect(s)
 checks[name]={'reason_code':rc,'passed':rc==expected}
 if rc!=expected:raise RuntimeError('Unexpected CONNACK: '+name)
for name,topic in [
 ('esp_command_publish_denied','homecontrol/cmd/irrigation/esp-irrigation-1/hc41-denied-probe-'+uuid.uuid4().hex[:8]),
 ('esp_other_device_publish_denied','homecontrol/tele/irrigation/hc41-denied-probe-'+uuid.uuid4().hex[:8]+'/diag'),
 ('esp_zigbee_publish_denied','zigbee/hc41-denied-probe-'+uuid.uuid4().hex[:8]+'/set')]:
 s,rc=connect(1883,'hc_esp_irrigation',secrets['esp'])
 if rc:raise RuntimeError('ESP probe could not connect')
 body=field(topic)+bytes([0,1,0])+b'hc41-permission-probe'
 s.sendall(bytes([50])+variable(len(body))+body);h,b=packet(s);disconnect(s)
 if h!=64 or len(b)<2 or b[:2]!=bytes([0,1]):raise RuntimeError('Missing PUBACK')
 reason=b[2] if len(b)>2 else 0
 checks[name]={'reason_code':reason,'passed':reason==135}
 if reason!=135:raise RuntimeError('Unauthorized probe was not denied: '+name)
s,rc=connect(1884,'hc_backend',secrets['backend'])
topic='homecontrol/stat/irrigation/esp-irrigation-1/availability'
body=bytes([0,1,0])+field(topic)+bytes([0]);s.sendall(bytes([130])+variable(len(body))+body)
seen=None
for _ in range(3):
 h,b=packet(s)
 if h>>4==3:
  n=struct.unpack('!H',b[:2])[0];offset=2+n
  if (h>>1)&3:offset+=2
  if b[offset]!=0:raise RuntimeError('Unexpected retained message properties')
  seen=dict(retained=bool(h&1),payload=b[offset+1:].decode())
  break
disconnect(s)
checks['backend_retained_online']={'passed':seen=={'retained':True,'payload':'online'},'message':seen}
if not checks['backend_retained_online']['passed']:raise RuntimeError('Expected retained online')
print(json.dumps(dict(ok=True,checks=checks,positive_publishes=0,denied_publish_probes=3,physical_commands_sent=False)))
'''

def main():
 name='hc41-final-probes-'+uuid.uuid4().hex[:10]
 payload={'esp':(PACKAGE/'esp.password').read_text().strip(),'backend':subprocess.check_output(['docker','exec','homecontrol-backend','python','-B','-c',"import os;from pathlib import Path;print(Path(os.environ['MQTT_PASSWORD_FILE']).read_text().strip())"],text=True).strip()}
 try:
  result=subprocess.run(['docker','run','--rm','--pull','never','-i','--name',name,'--network','container:homecontrol-mqtt','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',IMAGE,'-B','-c',PROGRAM],input=json.dumps(payload),capture_output=True,text=True,timeout=45)
  if result.returncode:raise RuntimeError('Live auth/ACL probes failed; no secret output emitted')
  evidence=json.loads(result.stdout);evidence['observed_at']=datetime.now(timezone.utc).isoformat()
  (OUT/'auth-acl-retained.json').write_text(json.dumps(evidence,indent=2)+'\n');print(json.dumps(evidence))
 finally:subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=15)
if __name__=='__main__':main()
