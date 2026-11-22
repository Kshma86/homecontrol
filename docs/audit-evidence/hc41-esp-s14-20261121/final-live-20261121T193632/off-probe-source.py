from pathlib import Path
from datetime import datetime,timezone
import json,subprocess,uuid
OUT=Path('/srv/docker/homecontrol/docs/audit-evidence/hc41-esp-s14-20261121/final-live-20261121T193632')
IMAGE=subprocess.check_output(['docker','inspect','--format','{{.Image}}','homecontrol-backend'],text=True).strip()
CODE=r'''
import json,sys,time,uuid,urllib.request
import paho.mqtt.client as mqtt
secret=json.load(sys.stdin)['password']
def context():
 return json.load(urllib.request.urlopen('http://127.0.0.1:5000/api/context/irrigation',timeout=12))
p=context();live=p['live'];topics=live['topics'];now=time.time()
for key in ('esp_diag','esp_nano_status'):
 item=topics[key]
 assert item['retain'] is False and item['connection_generation']==live['connection_generation'] and 0<=now-item['timestamp']<=40
n=topics['esp_nano_status']['json'];d=topics['esp_diag']['json']
assert live['mqtt_connected'] and d['firmware_version']=='2.9.2-S14' and d['mqtt_auth']=='username_password'
assert n['gateway_boot_id']==d['boot_id'] and all(n[k] is True for k in ('online','serial_healthy','state_valid','request_session_ready'))
assert n['pump']==0 and n['protection']['valve_drive']==0 and n['control']['selected_mode']=='manual' and n['season']['profile']=='winter'
identity=(d['boot_id'],n['nano_boot_id'],n['request_session'])
connected=[];subscribed=[];messages=[]
client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION1,client_id='hc41-off-proof-'+uuid.uuid4().hex[:10],protocol=mqtt.MQTTv311)
client.username_pw_set('hc_backend',secret)
client.on_connect=lambda c,u,f,rc:connected.append(rc)
client.on_subscribe=lambda c,u,mid,q:subscribed.append(list(q))
def receive(c,u,msg):
 try:data=json.loads(msg.payload)
 except Exception:return
 messages.append(dict(topic=msg.topic,retain=msg.retain,received_at=time.time(),data=data))
client.on_message=receive
client.connect('mqtt',1884,keepalive=15)
def until(predicate,seconds):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  client.loop(timeout=.1)
  if predicate():return True
 return False
assert until(lambda:bool(connected),4) and connected==[0]
ack_topic='homecontrol/stat/irrigation/esp-irrigation-1/cmd_ack'
status_topic='homecontrol/tele/irrigation/esp-irrigation-1/nano_status'
client.subscribe([(ack_topic,0),(status_topic,0)])
assert until(lambda:bool(subscribed),4) and all(q<128 for q in subscribed[0])
request=uuid.uuid4().hex;started=time.time()
command={'cmd':'set','value':'off','request_id':request}
info=client.publish('homecontrol/cmd/irrigation/esp-irrigation-1/pump',json.dumps(command),qos=1,retain=False)
assert info.rc==0
accepted=None;feedback=None
end=time.monotonic()+20
try:
 while time.monotonic()<end:
  client.loop(timeout=.1)
  for item in messages:
   q=item['data']
   if item['retain'] or item['received_at']<started:continue
   if (q.get('gateway_boot_id'),q.get('nano_boot_id'),q.get('request_session'))!=identity:continue
   if item['topic']==ack_topic and q.get('client_request_id')==request and q.get('stage')=='accepted' and q.get('accepted') is True and q.get('command')=='PUMP' and q.get('argument')=='OFF' and q.get('request_protocol')==3:
    accepted=item
   if accepted and item['topic']==status_topic and item['received_at']>=accepted['received_at'] and q.get('state_valid') is True and q.get('pump')==0 and q.get('sample_request_session')==identity[2] and q.get('sample_request_id',0)>=accepted['data']['request_id']:
    feedback=item
  if accepted and feedback:break
 if not accepted or not feedback:raise RuntimeError('Correlated OFF acknowledgement/readback missing')
 result=dict(ok=True,started_at=started,client_request_id=request,command=command,identity=dict(esp_boot=identity[0],nano_boot=identity[1],request_session=identity[2]),accepted=accepted,feedback=feedback,pump_was_already_off=True,physical_stop_verified=False,positive_publishes=1,actuator_start_sent=False)
 print(json.dumps(result))
finally:client.disconnect();client.loop(timeout=.1)
'''
if __name__ != '__main__':
 raise RuntimeError('Evidence source; do not import')
import argparse
parser=argparse.ArgumentParser(description='Replay only on an explicitly supervised idle bench')
parser.add_argument('--apply',action='store_true')
args=parser.parse_args()
if not args.apply:parser.error('--apply is required for this single OFF command')
if (OUT/'off-ack-readback.json').exists():raise RuntimeError('Evidence exists; choose a new evidence directory before replay')

name='hc41-off-proof-'+uuid.uuid4().hex[:10]
password=subprocess.check_output(['docker','exec','homecontrol-backend','python','-B','-c',"import os;from pathlib import Path;print(Path(os.environ['MQTT_PASSWORD_FILE']).read_text().strip())"],text=True).strip()
try:
 result=subprocess.run(['docker','run','--rm','--pull','never','-i','--name',name,'--network','container:homecontrol-backend','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--entrypoint','python',IMAGE,'-B','-c',CODE],input=json.dumps({'password':password}),capture_output=True,text=True,timeout=45)
 if result.returncode:raise RuntimeError('OFF acceptance/readback proof failed; no secret output emitted')
 evidence=json.loads(result.stdout);evidence['observed_at']=datetime.now(timezone.utc).isoformat()
 (OUT/'off-ack-readback.json').write_text(json.dumps(evidence,indent=2)+'\n')
 print(json.dumps(dict(ok=evidence['ok'],client_request_id=evidence['client_request_id'],request_id=evidence['accepted']['data']['request_id'],identity=evidence['identity'],pump=evidence['feedback']['data']['pump'],state_valid=evidence['feedback']['data']['state_valid'],physical_stop_verified=False,positive_publishes=1)))
finally:subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=15)
