import json
from pathlib import Path
import psycopg
from migrate_hc38 import install
from migrate_hc07 import migrate
from migrate_hc39 import provision

dsn='postgresql://postgres@127.0.0.1:5432/hc_energy_e2e_test'
sql=Path('/src/infra/db')
with psycopg.connect(dsn,autocommit=True) as conn:
    report={'baseline':install(conn,sql,apply=True)}
    report['startup']=migrate(conn,sql,apply=True,seed_initial=True)
    assert report['startup']['ready'],report
    report['privileges']=provision(conn,sql,apply=True,passwords={'hc_app':'a'*40,'hc_lab':'b'*40})
    # Migration 063 expects the existing kitchen contact. Supply an explicit
    # synthetic prerequisite only in this disposable cluster; no device exists.
    conn.execute("insert into hc.metric(key,value_type,unit,is_active) values('contact','bool',null,true) on conflict do nothing")
    device=conn.execute("insert into hc.device(platform,ext_id,name,is_active) values('zigbee','0xa4c138e8978f6832','SYNTHETIC contact fixture',true) returning id").fetchone()[0]
    entity=conn.execute("insert into hc.entity(device_id,name,topic_base,is_active) values(%s,'SYNTHETIC contact fixture','lab-only/contact',true) returning id",(device,)).fetchone()[0]
    conn.execute("insert into hc.entity_metric(entity_id,metric_key,store_mode,is_enabled) values(%s,'contact','both',true)",(entity,))
    report['synthetic_063_contact_prerequisite']=True
    report['migrations']=[]
    for number in range(62,82):
        files=list(sql.glob(f'{number:03d}_*.sql'));assert len(files)==1,number
        # 062 has SET LOCAL but no explicit transaction; later scripts have BEGIN/COMMIT.
        if number==62:
            with conn.transaction():conn.execute(files[0].read_text(),prepare=False)
        else:conn.execute(files[0].read_text(),prepare=False)
        report['migrations'].append(files[0].name)
    # No active schedules, bindings or live device identities in this synthetic lab.
    conn.execute('update hc.climate_schedule_rule set is_enabled=false')
    conn.execute('update hc.scheduler_job set is_enabled=false')
    conn.execute('update hc.entity set is_active=false;update hc.device set is_active=false')
    # The unrelated registered radiator service validates these two bindings even
    # for read-only feedback polling. Keep only these synthetic fixtures active;
    # there are no pending commands or actuator schedules.
    conn.execute("update hc.device set is_active=true where ext_id in ('0xa4c138e8978f6832','0xa4c1385b77eef48c')")
    conn.execute('update hc.entity set is_active=true where device_id in (select id from hc.device where is_active)')
    conn.execute("update hc.utility_p1_source set source_id='esp-p1-1'")
    report['app_role']=conn.execute("select rolname,rolsuper,rolcreatedb,rolcreaterole,rolinherit from pg_roles where rolname='hc_app'").fetchone()
print(json.dumps(report))
