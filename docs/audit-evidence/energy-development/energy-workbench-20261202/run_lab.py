"""Disposable integration lab, no production names or external network."""
import json
from pathlib import Path
import subprocess
import time
import importlib.util

HERE=Path(__file__).resolve().parent
PG='hc-energy-workbench-lab-pg-20261202';BE='hc-energy-workbench-lab-api-20261202'
PG_IMAGE='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BE_IMAGE=json.loads((HERE/'backend-image.json').read_text())['id']


def command(args,data=None):
    result=subprocess.run(args,input=data,capture_output=True,timeout=120)
    if result.returncode:raise RuntimeError(result.stderr.decode()[-6000:]+result.stdout.decode()[-6000:])
    return result.stdout


def run():
    made=[]
    try:
        command(['docker','run','-d','--name',PG,'--network','none','--user','999:999','--memory','384m',
                 '--tmpfs','/var/lib/postgresql/data:rw,uid=999,gid=999,mode=0700','-e','POSTGRES_HOST_AUTH_METHOD=trust',PG_IMAGE]);made.append(PG)
        for _ in range(60):
            ready=subprocess.run(['docker','exec',PG,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True)
            if ready.returncode==0:break
            time.sleep(.25)
        else:raise RuntimeError('pg_not_ready')
        source=HERE.parent/'consumer-integration-20261202/payload/db'
        sql="create role hc_app login noinherit;"+(HERE/'lab-fixture.sql').read_text()
        sql+="grant usage on schema hc to hc_app;grant select on all tables in schema hc to hc_app;grant update(manual_value,manual_until) on hc.play_light_channel to hc_app;"
        sql+=(source/'consumer_constraint_drafts.sql').read_text()+(source/'consumer_constraint_runtime_grant.sql').read_text()
        command(['docker','exec','-i','--user','postgres',PG,'psql','-Xq','-v','ON_ERROR_STOP=1','-U','postgres'],sql.encode())
        migration=(HERE/'payload/backend/energy_workbench.sql').read_text()
        try:
            command(['docker','exec','-i','--user','postgres',PG,'psql','-Xq','-v','ON_ERROR_STOP=1','-U','postgres'],migration.replace('commit;','select 1/0;commit;').encode())
            raise AssertionError('migration_fault_not_triggered')
        except RuntimeError:pass
        absent=command(['docker','exec','--user','postgres',PG,'psql','-XAt','-U','postgres','-c',"select to_regclass('hc.energy_workbench_event') is null and to_regclass('hc.energy_workbench_pilot') is null"])
        assert absent.decode().strip()=='t'
        command(['docker','exec','-i','--user','postgres',PG,'psql','-Xq','-v','ON_ERROR_STOP=1','-U','postgres'],migration.encode())
        release=HERE.parents[1]/'energy-release/energy-workbench-20261202'
        spec=importlib.util.spec_from_file_location('candidate_schema_guard',release/'schema_guard.py')
        guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
        class SchemaEngine:
            def sql(self,code):
                raw=command(['docker','exec','-i','--user','postgres',PG,'psql','-XAt','-v','ON_ERROR_STOP=1','-U','postgres'],('set default_transaction_read_only=on;'+code).encode())
                return json.loads(next(line for line in raw.decode().splitlines() if line.startswith('{')))
        expected=guard.state(SchemaEngine())
        (release/'schema-expected.json').write_text(json.dumps(expected,indent=2)+'\n')
        guard.validate(expected,True)
        command(['docker','run','-d','--name',BE,'--network','container:'+PG,'--user','1000','--memory','512m',
                 '--env','PYTHONPATH=/app:/candidate/tests','--env','LAB_DSN=postgresql://hc_app@127.0.0.1/postgres',
                 '--env','LAB_OWNER_DSN=postgresql://postgres@127.0.0.1/postgres',
                 '--mount','type=bind,src='+str(HERE/'payload/backend')+',dst=/candidate,readonly',
                 '--mount','type=bind,src='+str(HERE)+',dst=/kit,readonly','--entrypoint','sleep',BE_IMAGE,'600']);made.append(BE)
        raw=command(['docker','exec',BE,'python','-B','/kit/lab_checks.py'])
        (HERE/'lab.log').write_bytes(raw)
        result=json.loads(raw.decode().splitlines()[-1]);assert result['ok']
        result['migration_fault_atomicity']=True
        old_code="""import os,json
from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
with DatabaseRuntime(os.environ['LAB_DSN']).conn(dict_row) as db:
 db.execute('set transaction read only')
 print(json.dumps(dict(events=db.execute('select count(*) as n from hc.energy_workbench_event').fetchone()['n'])))
"""
        old=command(['docker','run','--rm','--network','container:'+PG,'--user','1000','--env','LAB_DSN=postgresql://hc_app@127.0.0.1/postgres',
                     '--entrypoint','python','sha256:45b265689ceddf0bc94bc8d46d17a7ff4a34984a28e77763241e8d96c219ace8','-B','-c',old_code])
        assert json.loads(old)['events']==result['events']
        result['previous_image_reads_retained_stream']=True
        (HERE/'lab-result.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result))
    finally:
        for name in reversed(made):command(['docker','rm','-f',name])


if __name__=='__main__':run()
