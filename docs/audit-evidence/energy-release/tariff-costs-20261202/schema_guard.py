"""Read-only structural/privilege fingerprint for the three additive tables."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
TABLES=['energy_tariff_snapshot','energy_tariff_p1_day','energy_tariff_cost_result']
SQL="""select json_build_object('version',current_setting('server_version_num')::int/10000,
 'tables',(select json_agg(json_build_object(
 'name',n.name,'present',c.oid is not null,'owner_not_runtime',c.relowner<>(select oid from pg_roles where rolname='hc_app'),
 'columns',(select json_agg(json_build_array(a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull,pg_get_expr(d.adbin,d.adrelid)) order by a.attnum)
 from pg_attribute a left join pg_attrdef d on d.adrelid=a.attrelid and d.adnum=a.attnum where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped),
 'constraints',(select json_agg(pg_get_constraintdef(oid) order by pg_get_constraintdef(oid)) from pg_constraint where conrelid=c.oid),
 'indexes',(select json_agg(pg_get_indexdef(indexrelid) order by pg_get_indexdef(indexrelid)) from pg_index where indrelid=c.oid),
 'triggers',(select json_agg(json_build_array(tgenabled,tgtype,pg_get_triggerdef(oid)) order by tgname) from pg_trigger where tgrelid=c.oid and not tgisinternal),
 'runtime_select',has_table_privilege('hc_app',c.oid,'SELECT'),'runtime_insert',has_table_privilege('hc_app',c.oid,'INSERT'),
 'runtime_mutate',has_table_privilege('hc_app',c.oid,'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'),
 'public_revoked',not exists(select 1 from aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) where grantee=0)) order by n.name)
 from unnest(array['energy_tariff_snapshot','energy_tariff_p1_day','energy_tariff_cost_result']) n(name)
 left join pg_class c on c.oid=to_regclass('hc.'||n.name)),
 'functions',(select json_agg(json_build_object('name',n.name,'present',p.oid is not null,'body',p.prosrc,
 'not_definer',not p.prosecdef,'owner_not_runtime',p.proowner<>(select oid from pg_roles where rolname='hc_app'),
 'public_revoked',not exists(select 1 from aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) where grantee=0)) order by n.name)
 from unnest(array['energy_tariff_snapshot_immutable','energy_tariff_p1_day_immutable','energy_tariff_cost_result_immutable']) n(name)
 left join pg_proc p on p.oid=to_regprocedure('hc.'||n.name||'()')))"""

def state(engine):
 data=engine.sql(SQL)
 if type(data) is not dict:raise ValueError('schema_state_unavailable')
 for function in data['functions']:
  body=function.pop('body');function['body_sha256']=hashlib.sha256(body.encode()).hexdigest() if body is not None else None
 return data


def expected():return json.loads((HERE/'schema-expected.json').read_text())


def validate(data,installed):
 if data['version']!=16:raise ValueError('postgres_version_changed')
 if not installed:
  if any(row['present'] for row in data['tables']+data['functions']):raise ValueError('tariff_schema_already_present')
 elif data!=expected():raise ValueError('tariff_schema_definition_or_privilege_changed')
 return data


def migration_sql():
 sql="BEGIN; SET LOCAL lock_timeout='3s'; SET LOCAL statement_timeout='10s'; SELECT pg_advisory_xact_lock(764050);\n"
 for name in TABLES:sql+=(HERE/'payload/db'/f'{name}.sql').read_text()+'\n'
 sql+='''revoke all on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day,hc.energy_tariff_cost_result from hc_app;
 grant select,insert on hc.energy_tariff_snapshot,hc.energy_tariff_cost_result to hc_app;
 grant select on hc.energy_tariff_p1_day to hc_app;
 COMMIT;'''
 return sql
