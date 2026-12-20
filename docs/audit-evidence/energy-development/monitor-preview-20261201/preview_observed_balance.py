"""Read-only feasibility preview. Does not publish an API or certify physical time."""
import os,sys,json,math
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
sys.path.insert(0,'/app')
import psycopg
from psycopg.rows import dict_row
from p1_provenance_contract import usable_utility_row,row_context
from energy_site_service import intersect_intervals
now=datetime.now(timezone.utc);start=now.astimezone(ZoneInfo('Europe/Budapest')).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=4) as conn:
 conn.set_read_only(True)
 with conn.cursor() as cur:
  cur.execute('SET LOCAL statement_timeout=7000')
  cur.execute("select p.*,field_values->>'meter_serial_number' meter_serial_number from hc.utility_p1_sample_with_provenance p where source_id='esp-p1-1' and received_at>=%s and received_at<=%s order by received_at,sample_id limit 100001",(start-timedelta(seconds=360),now));p1=cur.fetchall()
  cur.execute("select m.ts,m.v_num,m.meta from hc.measurement m join hc.entity e on e.id=m.entity_id join hc.device d on d.id=e.device_id where e.id=220 and d.platform='growatt' and e.topic_base='homecontrol/tele/growatt/cloud' and m.key='lifetime_energy_kwh' and m.ts>=%s and m.ts<=%s order by m.ts limit 100001",(start-timedelta(hours=2),now));pv=cur.fetchall()
if max(len(p1),len(pv))>100000:raise ValueError('Preview sample cap exceeded')
edges={r:[] for r in ['production','grid_import','grid_export']};previous={}
def counter(role,stamp,value,context,limit):
 old=previous.get(role);previous[role]=(stamp,value,context,limit)
 if old:
  a,b,c,gap=old;seconds=(stamp-a).total_seconds()
  if c==context and 0<seconds<=max(limit,gap) and value>=b:
   left,right=max(start,a),min(stamp,now)
   if left<right:edges[role].append((left.timestamp(),right.timestamp(),(value-b)/Decimal(str(seconds))))
for row in p1:
 if not usable_utility_row(row) or row.get('origin')!='measured':
  previous.pop('grid_import',None);previous.pop('grid_export',None);continue
 if row.get('continuity_break'):
  previous.pop('grid_import',None);previous.pop('grid_export',None)
 for role,key in [('grid_import','active_import_energy_total'),('grid_export','active_export_energy_total')]:
  if key not in row['field_values']:continue
  try:
   value=Decimal(str(row['field_values'][key]));valid=value.is_finite() and value>=0 and key not in (row.get('invalid_fields') or [])
  except Exception:valid=False
  if not valid:previous.pop(role,None);continue
  counter(role,row['received_at'],value,row_context(row)+(row.get('meter_serial_number'),),360 if row.get('recording_mode') in ('thinned','checkpoint') else 60)
for row in pv:
 try:value=Decimal(str(row['v_num']));valid=value.is_finite() and value>=0 and (row.get('meta') or {}).get('retained') is not True
 except Exception:valid=False
 if not valid:previous.pop('production',None);continue
 counter('production',row['ts'],value,'growatt-lifetime-ac-counter-unknown-origin',7200)
runs=[]
for left,right,values in intersect_intervals(edges):
 if not runs or runs[-1]['end']!=left:runs.append({'start':left,'end':right,'values':dict(values)})
 else:
  runs[-1]['end']=right
  for role,value in values.items():runs[-1]['values'][role]+=value
result={'preview_only':True,'estimated':True,'physical_balance_verified':False,'time_basis':'common_receipt_observation_intervals','raw_samples_exported':False,'database_written':False,'p1_samples':len(p1),'pv_samples':len(pv),'common_runs':len(runs),'available':bool(runs)}
if runs:
 run=runs[-1];v=run['values'];house=v['production']+v['grid_import']-v['grid_export']
 result.update(period_start=datetime.fromtimestamp(run['start'],timezone.utc).isoformat(),period_end=datetime.fromtimestamp(run['end'],timezone.utc).isoformat(),covered_seconds=run['end']-run['start'],channels_kwh={k:round(float(x),6) for k,x in v.items()},house_kwh=round(float(house),6) if house>=0 else None)
print(json.dumps(result))
