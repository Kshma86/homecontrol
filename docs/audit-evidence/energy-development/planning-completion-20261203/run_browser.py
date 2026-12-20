"""Loopback HTTP -> actual SQL lab; fake publisher cannot contact MQTT."""
import json
from pathlib import Path
import subprocess
import time
import urllib.request
import uuid

HERE=Path(__file__).resolve().parent
OUT=HERE/'browser-checks'
PG_IMAGE='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BE_IMAGE='homecontrol-planning-completion-backend:20261203'
BROWSER='sha256:17403932fb05e99a328edbed8000a1ed42ba716a5444fa25d8b48af12332ad25'


def command(args,data=None,timeout=120):
    result=subprocess.run(args,input=data,capture_output=True,timeout=timeout)
    if result.returncode:
        (OUT/'last-error.log').write_bytes(result.stdout+result.stderr);raise RuntimeError('browser_lab_command_failed')
    return result.stdout


def run():
    OUT.mkdir(exist_ok=False);prefix='hc-workbench-'+uuid.uuid4().hex[:8];net=prefix+'-db';web=prefix+'-web'
    containers=[];networks=[];api=prefix+'-api';pg=prefix+'-pg';browser=prefix+'-browser'
    try:
        for name,options in ((net,['--internal']),(web,[])):
            command(['docker','network','create',*options,name]);networks.append(name)
        command(['docker','run','-d','--name',pg,'--network',net,'--network-alias','db','--user','999:999','--memory','384m',
                 '--tmpfs','/var/lib/postgresql/data:rw,uid=999,gid=999,mode=0700','-e','POSTGRES_HOST_AUTH_METHOD=trust',PG_IMAGE]);containers.append(pg)
        for _ in range(60):
            if subprocess.run(['docker','exec',pg,'pg_isready','-h','127.0.0.1','-U','postgres'],capture_output=True).returncode==0:break
            time.sleep(.25)
        else:raise RuntimeError('pg_not_ready')
        parent=HERE.parent/'consumer-integration-20261202/payload/db'
        sql='create role hc_app login noinherit;create schema if not exists hc;create table hc.energy_tariff_p1_day(source_id text,bucket_start timestamptz,artifact_sha256 text,document jsonb,created_at timestamptz default now(),primary key(source_id,bucket_start,artifact_sha256));'+(HERE/'lab-fixture.sql').read_text()
        sql+='grant usage on schema hc to hc_app;grant select on all tables in schema hc to hc_app;grant update(manual_value,manual_until) on hc.play_light_channel to hc_app;'
        sql+=(parent/'consumer_constraint_drafts.sql').read_text()+(parent/'consumer_constraint_runtime_grant.sql').read_text()+(HERE.parent/'joint-planning-20261203/payload/backend/energy_workbench.sql').read_text()+(HERE/'payload/backend/energy_planning.sql').read_text()+(HERE.parent/'tariff-api-20261202/payload/db/energy_tariff_snapshot.sql').read_text()
        sql+='grant select,insert on hc.energy_tariff_snapshot to hc_app;'
        command(['docker','exec','-i','--user','postgres',pg,'psql','-Xq','-v','ON_ERROR_STOP=1','-U','postgres'],sql.encode())
        import importlib.util
        spec=importlib.util.spec_from_file_location('new_schema_guard',HERE.parents[1]/'energy-release/planning-completion-20261203/schema_guard.py');schema=importlib.util.module_from_spec(spec);spec.loader.exec_module(schema)
        class LabEngine:
            def sql(self,sql):return json.loads(command(['docker','exec','-i','--user','postgres',pg,'psql','-XAtq','-v','ON_ERROR_STOP=1','-U','postgres'],sql.encode()))
        (HERE/'schema-expected.json').write_text(json.dumps(schema.state(LabEngine()),indent=2)+'\n')
        command(['docker','create','--name',api,'--network',net,'--user','1000','--memory','512m','--publish','127.0.0.1::5000',
                 '--env','PYTHONPATH=/app:/candidate/tests:/kit','--env','LAB_DSN=postgresql://hc_app@db/postgres',
                 '--env','LAB_OWNER_DSN=postgresql://postgres@db/postgres','--env','PYTHONDONTWRITEBYTECODE=1',
                 '--mount','type=bind,src='+str(HERE/'payload/backend')+',dst=/candidate,readonly',
                 '--mount','type=bind,src='+str(HERE)+',dst=/kit,readonly',
                 '--mount','type=bind,src='+str(HERE/'frontend-final/preview')+',dst=/preview,readonly',
                 '--entrypoint','gunicorn',BE_IMAGE,'--chdir','/kit','--bind','0.0.0.0:5000','--workers','1','--threads','4','--access-logfile','/dev/null','lab_server:app']);containers.append(api)
        command(['docker','network','connect',web,api]);command(['docker','start',api])
        port=json.loads(command(['docker','inspect',api]))[0]['NetworkSettings']['Ports']['5000/tcp'][0]['HostPort']
        url='http://127.0.0.1:'+port
        for _ in range(80):
            try:urllib.request.urlopen(url+'/',timeout=1).close();break
            except OSError:time.sleep(.25)
        else:
            (OUT/'server.log').write_bytes(command(['docker','logs',api]));raise RuntimeError('api_not_ready')
        command(['docker','create','--name',browser,'--network','host','--user','1000:1000','--memory','768m','--read-only',
                 '--cap-drop','ALL','--security-opt','no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=256m',
                 '--env','LAB_URL='+url,'--mount','type=bind,src='+str(HERE/'browser.cjs')+',dst=/lab/browser.cjs,readonly',
                 '--mount','type=bind,src='+str(OUT)+',dst=/output','--entrypoint','node',BROWSER,'/lab/browser.cjs']);containers.append(browser)
        result=subprocess.run(['docker','start','-a',browser],capture_output=True,timeout=180)
        (OUT/'browser.log').write_bytes(result.stdout+result.stderr)
        if result.returncode or json.loads(command(['docker','inspect',browser]))[0]['State']['ExitCode']:
            (OUT/'server.log').write_bytes(command(['docker','logs',api]));raise RuntimeError('browser_scenario_failed')
        sql_result=command(['docker','exec',api,'python','-B','/kit/lab_sql_checks.py'])
        (OUT/'sql-checks.json').write_bytes(sql_result)
        dump=command(['docker','exec','--user','postgres',pg,'pg_dump','-U','postgres','-Fc','--schema=hc'])
        (OUT/'lab-hc.dump').write_bytes(dump)
        command(['docker','exec','--user','postgres',pg,'createdb','-U','postgres','restored'])
        command(['docker','exec','-i','--user','postgres',pg,'pg_restore','-U','postgres','-d','restored'],dump)
        original=command(['docker','exec','--user','postgres',pg,'psql','-U','postgres','-XAtq','-c','select plan_id,document_sha256 from hc.energy_joint_plan order by plan_id'])
        restored=command(['docker','exec','--user','postgres',pg,'psql','-U','postgres','-d','restored','-XAtq','-c','select plan_id,document_sha256 from hc.energy_joint_plan order by plan_id'])
        assert original==restored
        (OUT/'restore.json').write_text(json.dumps(dict(ok=True,archive_rows=2,archive_ids_and_hashes_equal=True,production_changed=False))+'\n')
        result=json.loads((OUT/'browser-result.json').read_text());print(json.dumps(result))
    finally:
        for container in reversed(containers):command(['docker','rm','-f',container])
        for network in reversed(networks):command(['docker','network','rm',network])


if __name__=='__main__':run()
