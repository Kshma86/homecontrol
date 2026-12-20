import json,sys,requests,datetime
sys.path.insert(0,'/app');import ha_growatt_poller as p
s=requests.Session();s.headers.update({'Authorization':'Bearer '+p.HA_TOKEN})
r=s.get(p.HA_BASE_URL+'/api/config/config_entries/entry',timeout=15);r.raise_for_status()
entries=[x for x in r.json() if x.get('domain')=='growatt_server'];out=[]
for entry in entries:
 r=s.get(p.HA_BASE_URL+'/api/diagnostics/config_entry/'+entry['entry_id'],timeout=20);r.raise_for_status();body=r.json()
 data=body.get('data',body)
 for device in data.get('devices',[]):
  raw=device.get('data',{}) or {}
  times={k:raw.get(k) for k in ['calendar','time','utcTime','timezone','sysTime','sysTimeText','lastUpdateTimeText','pac','eacToday','eacTotal','fwVersion'] if k in raw}
  out.append({'device_type':device.get('device_type'),'raw_field_names':sorted(raw),'matches_configured_inverter':str(raw.get('serialNum','')).lower()=='pyl0chj016','timestamp_candidates':times})
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'matching_integration_count':len(entries),'devices':out,'config_entry_data_exported':False,'raw_packet_exported':False,'read_only':True}))
