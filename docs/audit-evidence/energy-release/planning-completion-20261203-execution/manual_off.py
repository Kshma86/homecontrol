"""One explicitly authorized Play OFF, bound to the second pilot socket867."""
import json,urllib.request,os,time
from datetime import datetime,timezone
from db_runtime import DatabaseRuntime
from psycopg.rows import dict_row
base='http://127.0.0.1:5000'
def get(path):
 with urllib.request.urlopen(base+path,timeout=20) as r:return json.load(r)
before=get('/api/play')['channels'];second=next(c for c in before if c['slot']=='second')
assert second['entity_id']==867 and second['enabled'] is False,'pilot_binding_or_schedule_changed'
pc=get('/api/energy-workbench/consumers/123');assert pc['context']['observation']['is_on'] is True
sent=datetime.now(timezone.utc)
request=urllib.request.Request(base+'/api/play/second/command',data=b'{"value":false}',headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:3000'},method='POST')
with urllib.request.urlopen(request,timeout=30) as response:
 result=json.load(response);assert response.status==200 and result['ok'] is True
rows=[];db=DatabaseRuntime(os.environ['DATABASE_URL'])
for attempt in range(12):
 with db.conn(dict_row) as c:
  c.execute('set transaction read only');c.execute("set local statement_timeout='3s'")
  row=c.execute("select s.ts,s.v_bool,s.meta,c.enabled,c.manual_value,pr.status='online' as online from hc.entity_state s join hc.play_light_channel c on c.entity_id=s.entity_id and c.slot='second' join hc.entity_presence pr on pr.entity_id=s.entity_id where s.entity_id=867 and s.key='switch_state'").fetchone()
 if row and row['v_bool'] is False and row['ts']>=sent and row['meta'].get('retained') is False and row['manual_value'] is False and row['enabled'] is False and row['online'] is True:break
 time.sleep(2)
else:raise RuntimeError('fresh_off_not_confirmed_no_blind_retry')
after=get('/api/play')['channels'];assert next(c for c in before if c['slot']=='outdoor')==next(c for c in after if c['slot']=='outdoor')
afterPC=get('/api/energy-workbench/consumers/123');assert pc['draft']==afterPC['draft'] and pc['history']==afterPC['history'];assert afterPC['context']['observation']['is_on'] is True
print(json.dumps(dict(ok=True,action='authorized_play_manual_off',entity_id=867,commands_sent=1,sent_at=sent.isoformat(),confirmed_at=row['ts'].isoformat(),is_on=False,manual_value=False,enabled=False,nonretained=True,pc_on=True,pc_draft_and_history_unchanged=True,first_light_unchanged=True,production_changed=True)))
