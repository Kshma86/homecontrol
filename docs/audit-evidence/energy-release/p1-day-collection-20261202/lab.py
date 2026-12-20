"""Actual PG16: bounded NOLOGIN writer, atomic rollback, collision, retry."""
import json
import subprocess
import time
from pathlib import Path
import collect as c

HERE=Path(__file__).resolve().parent
NAME='hc-p1-once-lab-20261202'
PG='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'


def command(args,data=None):
    return subprocess.run(args,input=data,text=True,capture_output=True,check=True).stdout


def sql(code,success=True):
    result=subprocess.run(['docker','exec','-i','--user','postgres',NAME,'psql','-XAt','-v','ON_ERROR_STOP=1','-U','postgres'],input=code,text=True,capture_output=True)
    assert (result.returncode==0)==success, result.stderr
    lines=[line for line in result.stdout.splitlines() if line.startswith('{')]
    return json.loads(lines[-1]) if lines else None


def state():
    return sql("select json_build_object('rows',(select count(*) from hc.energy_tariff_p1_day),'role',exists(select 1 from pg_roles where rolname='"+c.ROLE+"'))")


def run():
    # Fail on name collision, never remove an existing container.
    command(['docker','run','-d','--name',NAME,'--network','none','--user','999:999',
             '--memory','384m','--tmpfs','/var/lib/postgresql/data:rw,uid=999,gid=999,mode=0700',
             '-e','POSTGRES_HOST_AUTH_METHOD=trust',PG])
    checks=[]
    try:
        for _ in range(60):
            r=subprocess.run(['docker','exec',NAME,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True)
            if r.returncode==0:break
            time.sleep(.25)
        else:raise AssertionError('lab_not_ready')
        schema=(c.PARENT/'payload/db/energy_tariff_p1_day.sql').read_text()
        sql('create schema hc;'+schema+'\ncreate table hc.unrelated(secret text);revoke all on hc.unrelated from public;')
        report=json.loads((HERE/'readonly-preview.json').read_text())['report']
        base=c.append_sql(report)
        before=state();assert before==dict(rows=0,role=False)
        # A forced late failure rolls back the insert AND temporary role.
        sql(base.replace('commit;','select 1/0;commit;'),success=False)
        assert state()==before;checks.append('late_failure_atomic_rollback')
        for forbidden in ('select * from hc.unrelated;',
                          'update hc.energy_tariff_p1_day set source_id=source_id;',
                          'delete from hc.energy_tariff_p1_day;',
                          'truncate hc.energy_tariff_p1_day;',
                          'create table hc.forbidden(x int);',
                          'create role hc_forbidden;'):
            sql(base.replace('reset role;',forbidden+'reset role;'),success=False)
            assert state()==before
        checks.append('six_writer_privilege_denials_atomic')
        probe="""select json_build_object('login',rolcanlogin,'inherit',rolinherit,
          'super',rolsuper,'create_role',rolcreaterole,'create_db',rolcreatedb,
          'replication',rolreplication,'bypass',rolbypassrls)
          from pg_roles where rolname=current_user;"""
        observed=sql(base.replace('reset role;',probe+'reset role;'))
        assert observed and not any(observed.values());checks.append('nologin_unprivileged_writer')
        assert state()==dict(rows=1,role=False);checks.append('commit_and_role_removal')
        stored=sql(base)
        assert stored['artifact_sha256']==c.PIN and c.canonical(stored['document'])==c.PIN
        assert state()==dict(rows=1,role=False);checks.append('retry_exact_pin_idempotent')
        sql('create role '+c.ROLE+' nologin;')
        sql(base,success=False)
        assert state()==dict(rows=1,role=True)
        sql('drop role '+c.ROLE+';');checks.append('role_collision_preserved')
        attack="';drop schema hc cascade;--$hc_text_0$\\'"
        assert sql('select json_build_object(\'text\','+c.literal(attack)+');')['text']==attack
        assert state()==dict(rows=1,role=False);checks.append('sql_literal_injection_roundtrip')
        # Existing app-style reader may SELECT but cannot append.
        sql('create role hc_app login noinherit;grant usage on schema hc to hc_app;grant select on hc.energy_tariff_p1_day to hc_app;')
        row=sql('begin;set local role hc_app;select json_build_object(\'document\',document) from hc.energy_tariff_p1_day;commit;')
        assert c.canonical(row['document'])==c.PIN
        sql('begin;set local role hc_app;insert into hc.energy_tariff_p1_day select * from hc.energy_tariff_p1_day;commit;',success=False)
        checks.append('reader_readback_without_insert_right')
        code="""from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
from energy_tariff_annual_store import P1DayArtifacts
from energy_tariff_annual import make_manifest
from energy_tariff_model import _hash
conn=lambda:DatabaseRuntime('postgresql://hc_app@127.0.0.1/postgres').conn(dict_row)
report=P1DayArtifacts(conn).read(make_manifest(%r,%r,%r,{%r:%r}))[0]
assert _hash(report)==%r
print('immutable_reader_ok')
""" % (c.SOURCE,c.START,c.END,c.START,c.PIN,c.PIN)
        output=command(['docker','run','--rm','--network','container:'+NAME,'--user','1000','--entrypoint','python',c.IMAGE,'-B','-c',code])
        assert output.strip()=='immutable_reader_ok';checks.append('actual_image_guarded_pinned_reader')
        return dict(ok=True,checks=checks,assertions='real_postgresql_16',final=state(),production_changed=False)
    finally:
        command(['docker','rm','-f',NAME])


if __name__=='__main__':
    result=run()
    (HERE/'lab-result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
