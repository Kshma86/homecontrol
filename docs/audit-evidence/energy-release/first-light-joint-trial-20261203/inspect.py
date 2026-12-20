import json,os,urllib.request
from datetime import datetime,timezone
from db_runtime import DatabaseRuntime
from psycopg.rows import dict_row
with DatabaseRuntime(os.environ['DATABASE_URL']).conn(dict_row) as c:
 c.execute('set transaction isolation level repeatable read read only')
 c.execute("set local statement_timeout='3s'")
 channel=c.execute("select * from hc.play_light_channel where slot='outdoor'").fetchone()
 assert channel['entity_id']==4
 policy=c.execute('select * from hc.power_wall_policy where entity_id=4').fetchone()
 samples=c.execute("select ts,key,v_num,meta from hc.measurement where entity_id=4 and key in ('power','power_w') and ts>=now()-interval '24 hours' and ts<=now() order by ts limit 4001").fetchall()
 assert len(samples)<=4000
 role=c.execute('select current_user').fetchone()
print(json.dumps(dict(checked_at=datetime.now(timezone.utc).isoformat(),channel=channel,policy=policy,role=role,samples=samples,production_changed=False),default=str,ensure_ascii=False,indent=2))
