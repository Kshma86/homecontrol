import os,json,psycopg
from psycopg.rows import dict_row
from system_status_service import SystemStatusService
out={}
for key in ('DATABASE_URL','SQL_LAB_DATABASE_URL'):
 dsn=os.environ.get(key)
 if not dsn:out[key]={'configured':False};continue
 with psycopg.connect(dsn,row_factory=dict_row,connect_timeout=4) as c:
  c.read_only=True
  c.execute("set local statement_timeout='4s'")
  c.execute("set local lock_timeout='1s'")
  out[key]={'role':c.execute('select current_user,session_user').fetchone()}
  out[key]['privileges']=c.execute('select rolname,rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls from pg_roles where rolname=current_user').fetchone()
  if key=='DATABASE_URL':
   out['invalid_indexes']=c.execute("select n.nspname,c.relname from pg_index i join pg_class c on c.oid=i.indexrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname='hc' and (not i.indisvalid or not i.indisready)").fetchall()
   out['database']=c.execute("select current_setting('server_version') as version,current_setting('data_checksums') as checksums,pg_database_size(current_database()) as bytes").fetchone()
   out['schema_relations']=c.execute("select c.relkind,count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='hc' group by c.relkind").fetchall()
   out['irrigation_sessions']=c.execute('select status,count(*) from hc.irrigation_manual_session group by status').fetchall()
   s=object.__new__(SystemStatusService);s.fetch_one=lambda q,p=():c.execute(q,p).fetchone();s.fetch_all=lambda q,p=():c.execute(q,p).fetchall()
   inventory=s.about_inventory_stats();out['inventory']={k:v for k,v in inventory.items() if k in ('devices','entities')}
   expected=c.execute("select d.platform,coalesce(nullif(d.model,''),nullif(d.manufacturer,''),d.platform::text,'unknown') as type,count(distinct d.id) as devices,count(distinct e.id) as entities from hc.device d left join hc.entity e on e.device_id=d.id where d.is_active=true group by 1,2").fetchall()
   actual={(r['platform'],r['type']):(r['device_count'],r['entity_count']) for r in inventory['sensor_types']}
   out['inventory_counts_match']=all(actual.get((r['platform'],r['type']))==(r['devices'],r['entities']) for r in expected)
   out['inventory_type_groups']=len(expected)
  else:
   from sql_lab_database import READER_CHECK
   out[key]['reader_check']=c.execute(READER_CHECK).fetchone()
print(json.dumps(out,default=str))
