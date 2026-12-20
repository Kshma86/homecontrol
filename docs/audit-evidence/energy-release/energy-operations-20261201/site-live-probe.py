"""One read-only MQTT snapshot per source; normalize in memory, never store raw packets."""
import json,os,sys,threading,time
from datetime import datetime,timezone
sys.path.insert(0,'/app')
import paho.mqtt.client as mqtt
from mqtt_credentials import configure_mqtt_auth
from energy_site_contract import SiteConfiguration
from energy_adapters import Reception
from energy_readiness_service import inspect_readiness,selections
from energy_sample_contract import utc
config=SiteConfiguration.parse(json.load(sys.stdin))
topics={source['topic'] for source in config.document['sources']}
received={};errors=[];done=threading.Event();guard=threading.Lock()
def connected(client,userdata,flags,reason,properties):
    if reason.is_failure:errors.append('mqtt_connection_refused');done.set();return
    client.subscribe([(topic,0) for topic in sorted(topics)])
def message(client,userdata,msg):
    if msg.retain or msg.topic not in topics or len(msg.payload)>65536:return
    now=datetime.now(timezone.utc)
    try:
        samples=config.adapt(msg.payload,Reception(msg.topic,now,'readiness-observer-unverified-publisher'))
        with guard:
            if msg.topic not in received:received[msg.topic]=samples
            if len(received)==len(topics):done.set()
    except (ValueError,TypeError,OverflowError):errors.append('invalid_source_packet');done.set()
client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,client_id='hc-energy-readiness-observer-20261201',clean_session=True)
configure_mqtt_auth(client);client.on_connect=connected;client.on_message=message
try:
    client.connect(os.getenv('MQTT_HOST','homecontrol-mqtt'),int(os.getenv('MQTT_PORT','1883')),keepalive=30)
    client.loop_start();done.wait(70)
finally:
    client.disconnect();client.loop_stop()
now=datetime.now(timezone.utc);selected=selections(config)
rows=[]
for (role,kind),binding in selected.items():
    found=next((sample for group in received.values() for sample in group if sample.source_id==binding['source_id'] and sample.metric==binding['metric']),None)
    rows.append(dict(role=role,kind=kind,sample=found.as_dict() if found else None))
report=inspect_readiness(config,rows,now)
report.update(inspection_source='fresh_mqtt_packets_normalized_in_memory',runtime_features_changed=False,database_written=False,raw_packets_saved=False,mqtt_published=False,source_packet_errors=errors,received_source_count=len(received),configuration_applied=False,features_scope='diagnostic_configuration_only_not_runtime',physical_boundary_verified=False)
print(json.dumps(report,allow_nan=False))
