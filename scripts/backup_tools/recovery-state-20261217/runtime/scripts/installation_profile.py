"""Versioned, credential-free installation bindings. No commands or DB writes."""
import copy,hashlib,json,math,os
from functools import lru_cache
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
SCHEMA='hc.installation.profile.v1'
ROLES=('combustion_extractor','combustion_indicator','combustion_co_sensor','combustion_smoke_sensor','irrigation_soil_moisture','marten_power_socket','marten_motion_sensor','climate_extra_fan_socket','climate_power_meter','ai_node_power_plug','hc_server_power_meter')
DEFAULT_PATH=Path(__file__).with_name('installation-profile.json')
class ProfileError(ValueError):pass

def require(value,code):
 if not value:raise ProfileError(code)
def fields(value,expected,code):require(type(value) is dict and set(value)==set(expected.split()),code)
def text(value,code,*,topic=False):
 require(type(value) is str and 0<len(value)<=240 and value==value.strip() and all(ord(c)>=32 for c in value),code)
 if topic:require(not any(c in value for c in ('#','+','\x00')) and not value.endswith('/'),code)
 return value

def empty():return dict(schema=SCHEMA,installation_id=None,timezone='UTC',grid_meter=None,production=None,power_scales=[],process_bindings={k:None for k in ROLES})

def _validate_v1(value):
 fields(value,'schema installation_id timezone grid_meter production power_scales process_bindings','profile_fields')
 require(value['schema']==SCHEMA,'profile_schema')
 identity=value['installation_id']
 if identity is not None:
  require(type(identity) is str,'installation_id')
  try:require(str(UUID(identity))==identity,'installation_id')
  except (ValueError,TypeError,AttributeError):raise ProfileError('installation_id') from None
 text(value['timezone'],'timezone')
 try:ZoneInfo(value['timezone'])
 except (ZoneInfoNotFoundError,ValueError):raise ProfileError('timezone') from None
 grid=value['grid_meter']
 if grid is not None:
  fields(grid,'adapter_key source_id','grid_meter_fields');text(grid['adapter_key'],'grid_adapter_key')
  if grid['source_id'] is not None:text(grid['source_id'],'grid_source_id')
 pv=value['production']
 if pv is not None:
  fields(pv,'platform topic_base label','production_fields');require(pv['platform']=='growatt','unsupported_production_adapter')
  text(pv['topic_base'],'production_topic',topic=True);text(pv['label'],'production_label')
 scales=value['power_scales'];require(type(scales) is list and len(scales)<=100,'power_scales')
 seen=set()
 for scale in scales:
  fields(scale,'topic_base divisor','power_scale_fields');topic=text(scale['topic_base'],'power_scale_topic',topic=True)
  divisor=scale['divisor'];require(type(divisor) in (int,float) and math.isfinite(divisor) and .000001<=divisor<=1000000,'power_divisor')
  require(topic not in seen,'duplicate_power_scale');seen.add(topic)
 fields(value['process_bindings'],' '.join(ROLES),'process_bindings_fields')
 for role,selector in value['process_bindings'].items():
  if selector is not None:fields(selector,'topic_base','process_selector_fields');text(selector['topic_base'],'process_selector_topic',topic=True)
 if identity is None:require(value==empty(),'unidentified_configured_installation')
 return copy.deepcopy(value)

def no_duplicates(pairs):
 out={}
 for key,value in pairs:
  require(key not in out,'duplicate_json_key');out[key]=value
 return out

def _read(path,explicit):
 path=Path(path)
 try:
  with path.open('rb') as f:raw=f.read(65537)
 except FileNotFoundError:
  if not explicit:return empty()
  raise ProfileError('installation_profile_missing') from None
 except OSError:raise ProfileError('installation_profile_unreadable') from None
 require(len(raw)<=65536,'installation_profile_too_large')
 try:return validate(json.loads(raw,object_pairs_hook=no_duplicates))
 except (UnicodeError,json.JSONDecodeError):raise ProfileError('installation_profile_invalid_json') from None

@lru_cache(maxsize=16)
def _default_profile(path,explicit):
 return _read(path,explicit)

def load(path=None):
 # A running worker uses one immutable snapshot. Host edits require a restart,
 # so history, phase and financial readers cannot silently switch at different times.
 if path is not None:return _read(path,True)
 configured='HC_INSTALLATION_PROFILE' in os.environ
 path=os.environ.get('HC_INSTALLATION_PROFILE',DEFAULT_PATH)
 return copy.deepcopy(_default_profile(str(path),configured))

def fingerprint(profile):return hashlib.sha256(json.dumps(validate(profile),sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def resolve(profile,inventory):
 """Preview exact topic matches; never auto-select a similar device or name."""
 profile=validate(profile);require(type(inventory) is list and len(inventory)<=10000,'inventory_size')
 def match(topic,required=(),platform=None):
  rows=[r for r in inventory if r.get('topic_base')==topic]
  if len(rows)!=1:return dict(state='missing' if not rows else 'ambiguous',topic_base=topic)
  row=rows[0];metrics=set(row.get('metrics') or [])
  if platform is not None and row.get('platform')!=platform:return dict(state='incompatible',topic_base=topic)
  if required and not metrics.intersection(required):return dict(state='incompatible',topic_base=topic)
  return dict(state='matched',topic_base=topic)
 result=dict(schema='hc.installation.preview.v1',profile_sha256=fingerprint(profile),configured=profile['installation_id'] is not None,timezone=profile['timezone'],process_bindings={},production=None,power_scales=[],grid_meter=copy.deepcopy(profile['grid_meter']),can_issue_commands=False,read_only=True)
 # The domain service still validates actuator capabilities and stored overrides.
 for role,selector in profile['process_bindings'].items():result['process_bindings'][role]=match(selector['topic_base']) if selector else dict(state='unassigned')
 if profile['production']:result['production']=match(profile['production']['topic_base'],('output_power_w','plant_output_power_w','plant_energy_today_kwh','energy_today_kwh','solar_energy_today_kwh'),profile['production']['platform'])
 for scale in profile['power_scales']:result['power_scales'].append(dict(match(scale['topic_base'],('power','power_w')),divisor=scale['divisor']))
 result['unfiltered_grid_source']=profile['grid_meter'] is not None and profile['grid_meter']['source_id'] is None
 return result


SCHEMA_V2='hc.installation.profile.v2'

def _validate_v2(value):
 if type(value) is not dict or value.get('schema')!=SCHEMA_V2:return _validate_v1(value)
 fields(value,'schema installation_id timezone grid_meter production power_scales process_bindings transports','profile_fields')
 base={k:v for k,v in value.items() if k!='transports'};base['schema']=SCHEMA
 _validate_v1(base)
 transport=value['transports'];fields(transport,'p1 growatt','transport_fields')
 p1=transport['p1'];pv=transport['growatt']
 if p1 is not None:
  fields(p1,'adapter_key sources','p1_transport_fields');text(p1['adapter_key'],'p1_adapter_key');require(p1['adapter_key']=='ada-1','p1_adapter_requires_schema_migration')
  require(base['grid_meter'] is not None and base['grid_meter']['adapter_key']==p1['adapter_key'],'p1_grid_adapter_mismatch')
  require(type(p1['sources']) is dict and 1<=len(p1['sources'])<=2,'p1_sources')
  topics=set();kinds=set()
  for identity,source in p1['sources'].items():
   text(identity,'p1_source_id');fields(source,'kind label topic device_id diagnostics_topic availability_topic','p1_source_fields')
   require(source['kind'] in ('ada','hc_reader') and source['kind'] not in kinds,'p1_source_kind');kinds.add(source['kind'])
   require(identity==('ada-1' if source['kind']=='ada' else 'esp-p1-1'),'p1_logical_source_requires_schema_migration')
   text(source['label'],'p1_label')
   for key in ('topic','diagnostics_topic','availability_topic'):
    value2=source[key]
    if value2 is None:
     require(key!='topic' and source['kind']=='ada','p1_required_topic');continue
    text(value2,'p1_topic',topic=True);require(value2 not in topics,'duplicate_p1_topic');topics.add(value2)
   if source['kind']=='hc_reader':text(source['device_id'],'p1_device_id')
   else:require(source['device_id'] is None,'ada_device_id_not_supported')
  selected=base['grid_meter']['source_id'];require(selected is None or selected in p1['sources'],'grid_source_not_in_catalog')
 if pv is not None:
  fields(pv,'base_topic entity_map','growatt_transport_fields');text(pv['base_topic'],'growatt_base_topic',topic=True)
  require(base['production'] is not None and base['production']['topic_base']==pv['base_topic'],'growatt_production_topic_mismatch')
  require(type(pv['entity_map']) is dict and 1<=len(pv['entity_map'])<=100,'growatt_entity_map')
  import re
  for key,entity in pv['entity_map'].items():
   require(type(key) is str and re.fullmatch('[a-z][a-z0-9_]{0,79}',key) is not None,'growatt_metric_key')
   require(type(entity) is str and re.fullmatch('sensor[.][a-z0-9_]{1,180}',entity) is not None,'growatt_entity_id')
  require(len(set(pv['entity_map'].values()))==len(pv['entity_map']),'duplicate_growatt_entity')
 return copy.deepcopy(value)

def transport_catalog(profile=None):
 profile=load() if profile is None else validate(profile)
 return copy.deepcopy(profile.get('transports',{'p1':None,'growatt':None}))


SCHEMA_V3='hc.installation.profile.v3'
def validate(value):
 if type(value) is not dict or value.get('schema')!=SCHEMA_V3:return _validate_v2(value)
 fields(value,'schema installation_id timezone grid_meter production power_scales process_bindings transports energy','profile_fields')
 base={k:v for k,v in value.items() if k!='energy'};base['schema']=SCHEMA_V2;_validate_v2(base)
 energy=value['energy'];fields(energy,'monitor physical_site','energy_fields')
 monitor,physical=energy['monitor'],energy['physical_site']
 import re
 def identifier(v):
  require(type(v) is str and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,159}',v) is not None and v not in ('unknown','unconfigured'),'energy_identifier')
 if monitor is not None:
  fields(monitor,'revision boundary_id topology estimate_accepted p1_source_id pv_counter_key','monitor_fields')
  identifier(monitor['revision']);identifier(monitor['boundary_id'])
  require(monitor['topology']=='grid_pv_no_storage' and monitor['estimate_accepted'] is True,'monitor_estimate_opt_in')
  catalog=base['transports'];require(catalog['p1'] is not None and type(monitor['p1_source_id']) is str and monitor['p1_source_id'] in catalog['p1']['sources'],'monitor_p1_source')
  require(catalog['growatt'] is not None and type(monitor['pv_counter_key']) is str and monitor['pv_counter_key'] in ('lifetime_energy_kwh','lifetime_solar_energy_kwh','plant_lifetime_energy_kwh') and monitor['pv_counter_key'] in catalog['growatt']['entity_map'],'monitor_pv_counter')
 if physical is not None:
  fields(physical,'boundary_id topology','physical_site_fields');identifier(physical['boundary_id'])
  require(physical['topology'] in ('grid_pv_no_storage','storage'),'physical_site_topology')
  require(base['transports']['p1'] is not None and base['transports']['growatt'] is not None,'physical_site_transports')
  if monitor is not None:require(all(physical[k]==monitor[k] for k in ('boundary_id','topology')),'monitor_physical_boundary_mismatch')
 if value['installation_id'] is None:require(monitor is None and physical is None,'unidentified_energy_bindings')
 return copy.deepcopy(value)
