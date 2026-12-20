import json,requests,os,sys,datetime
sys.path.insert(0,"/app")
import ha_growatt_poller as p
s=requests.Session();s.headers.update({"Authorization":"Bearer "+p.HA_TOKEN})
r=s.get(p.HA_BASE_URL+"/api/config",timeout=15);r.raise_for_status();config=r.json()
mapping=p.load_entity_map();states=p.ha_get_states(s,mapping.values());now=datetime.datetime.now(datetime.timezone.utc)
rows=[]
for key,entity in mapping.items():
 x=states.get(entity,{});attrs=x.get("attributes",{});v=p.coerce_state(x.get("state"))
 rows.append(dict(metric_key=key,present=bool(x),numeric=isinstance(v,(int,float)),value=v if key in ("system_power_w","output_power_w","energy_today_kwh","lifetime_energy_kwh") else None,unit=attrs.get("unit_of_measurement"),last_updated=x.get("last_updated"),last_reported=x.get("last_reported"),ha_state_age_seconds=p.ha_state_age(x.get("last_updated"),now),attribute_names=sorted(attrs)))
print(json.dumps(dict(checked_at=now.isoformat(),ha_version=config.get("version"),growatt_components=sorted(x for x in config.get("components",[]) if "growatt" in x),poll_seconds=p.POLL_SECONDS,mapped_count=len(mapping),rows=rows,requests_read_only=True,published=False)))
