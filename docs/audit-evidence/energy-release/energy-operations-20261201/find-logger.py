import json,subprocess,urllib.request,datetime
code='''import json,requests,sys
sys.path.insert(0,"/app");import ha_growatt_poller as p
s=requests.Session();s.headers.update({"Authorization":"Bearer "+p.HA_TOKEN})
r=s.get(p.HA_BASE_URL+"/api/config/config_entries/entry",timeout=15);r.raise_for_status();out=[]
for entry in r.json():
 if entry.get("domain")!="growatt_server":continue
 r=s.get(p.HA_BASE_URL+"/api/diagnostics/config_entry/"+entry["entry_id"],timeout=20);r.raise_for_status();body=r.json();data=body.get("data",body)
 for x in data.get("devices",[]):
  raw=x.get("data",{}) or {}
  if str(raw.get("serialNum","")).lower()=="pyl0chj016" and raw.get("dataLogSn"):out.append(raw["dataLogSn"])
print(json.dumps(out))
'''
serials=json.loads(subprocess.check_output(['docker','exec','homecontrol-ha-growatt-poller','python','-B','-c',code],stderr=subprocess.PIPE,timeout=40))
with urllib.request.urlopen('http://127.0.0.1:5000/api/debug/network',timeout=15) as response:data=json.load(response)
terms=[s.lower() for s in serials if isinstance(s,str) and len(s)>5]+['growatt','shinewifi']
matches=[]
def visit(value):
 if isinstance(value,dict):
  if any(isinstance(v,str) and any(t in v.lower() for t in terms) for v in value.values()):
   matches.append({k:v for k,v in value.items() if isinstance(v,(str,int,bool)) and k.lower() in ['hostname','name','ip','ipaddr','ip_address','mac','macaddr','device_name','vendor','host_name','lease_time']})
  for v in value.values():visit(v)
 elif isinstance(value,list):
  for v in value:visit(v)
for target in data.get('devices',[]):
 for query in target.get('queries',[]):
  if query.get('id') in ['dhcp_leases','extender_leases','mesh_clients']:visit(query.get('data'))
print(json.dumps({'checked_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'logger_serial_available_for_matching':bool(serials),'matching_client_rows':matches,'source':'existing_hc_router_dhcp_and_mesh_snapshot','direct_device_scan_performed':False,'logger_serial_exported':False}))
