"""Read-only inventory and six-hour power evidence; does not define or save tasks."""
import json,os,urllib.request
from datetime import datetime,timezone
from db_runtime import DatabaseRuntime
from psycopg.rows import dict_row

def get(path):
 with urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=15) as response:return json.load(response)
inventory=get('/api/power-wall/consumer-profiles')
selected=[p for p in inventory['profiles'] if p['entity_id'] in (7,8,123,140,867)]
with DatabaseRuntime(os.environ['DATABASE_URL']).conn(dict_row) as conn:
 conn.execute('set transaction isolation level repeatable read read only')
 conn.execute("set local statement_timeout='3s'")
 rows=conn.execute("""select entity_id,key,count(*) as rows,min(ts) as first_at,max(ts) as last_at,
 count(*) filter(where meta->>'retained'='false' and coalesce(meta->>'topic_base','')<>'' and v_num between 0 and 1000000) as usable_rows,
 min(v_num) filter(where meta->>'retained'='false' and coalesce(meta->>'topic_base','')<>'' and v_num between 0 and 1000000) as min_w,
 max(v_num) filter(where meta->>'retained'='false' and coalesce(meta->>'topic_base','')<>'' and v_num between 0 and 1000000) as max_w
 from hc.measurement where entity_id=any(%s) and key in ('power_w','power') and ts>=now()-interval '6 hours' and ts<=now() group by entity_id,key""",([p['entity_id'] for p in selected],)).fetchall()
profiles=[]
for p in selected:
 data=get('/api/energy-workbench/consumers/'+str(p['entity_id']))
 profiles.append(dict(entity_id=p['entity_id'],name=p['name'],location=p['location'],existing_automation=p['existing_automation'],draft=data.get('draft'),is_on=data.get('context',{}).get('observation',{}).get('is_on')))
print(json.dumps(dict(checked_at=datetime.now(timezone.utc).isoformat(),profiles=profiles,power_six_hours=rows,production_changed=False,task_written=False,energy_commands_issued=False,limitation='Observed power range is not a task power estimate; device contents, duration and time window require operator input.'),default=str,ensure_ascii=False,indent=2))
