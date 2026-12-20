"""Run the actual release state machine against disposable images/SQL, never HC."""
import argparse
import ast
import copy
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import time
import uuid
import urllib.request
import urllib.error

KIT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('release_under_test',KIT/'release.py')
release=importlib.util.module_from_spec(spec);spec.loader.exec_module(release)
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
OUT=a.output.resolve();OUT.mkdir(parents=True,exist_ok=False)
M=json.loads((KIT/'release-manifest.json').read_text())
PREFIX='hc-tariff-release-lab-'+uuid.uuid4().hex[:8];NET=PREFIX+'-net';WEB=PREFIX+'-web'
DB=PREFIX+'-db';BACK=PREFIX+'-backend';FRONT=PREFIX+'-frontend'
PG='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BROWSER='sha256:17403932fb05e99a328edbed8000a1ed42ba716a5444fa25d8b48af12332ad25'
containers=[];networks=[];report={'ok':False,'lab_only':True,'production_changed':False,
    'full_product_workers':False,'utility_gate':'fixture plus separate 99 immutable-image regressions',
    'device_command_callbacks':'forbidden','uses_actual_release_state_machine':True}
with socket.socket() as listener:
    listener.bind(('127.0.0.1',0));PORT=listener.getsockname()[1]


def command(args,data=None,timeout=90):
    r=subprocess.run(list(map(str,args)),input=data,capture_output=True,timeout=timeout)
    if r.returncode:
        (OUT/'last-error.log').write_bytes(r.stdout+r.stderr);raise RuntimeError('Lab command failed: '+str(args[:2]))
    return r.stdout


def inspect(name):return json.loads(command(['docker','inspect',name]))[0]
def remove(name):
    if name in containers:command(['docker','rm','-f',name]);containers.remove(name)
def create(name,image,options,args=()):
    command(['docker','create','--pull','never','--name',name,'--network',NET,'--read-only',
        '--cap-drop','ALL','--security-opt','no-new-privileges',*options,image,*args]);containers.append(name)
    if name==FRONT:command(['docker','network','connect',WEB,name])
    command(['docker','start',name])
def healthy(name):
    for _ in range(120):
        row=inspect(name)
        if row['State'].get('Health',{}).get('Status')=='healthy':return
        if not row['State']['Running']:break
        time.sleep(.25)
    (OUT/(name+'-startup.log')).write_bytes(command(['docker','logs',name]))
    raise RuntimeError('Lab container unhealthy')


class LabEngine(release.Engine):
    def actual(self,name):
        return {'homecontrol-backend':BACK,'homecontrol-frontend':FRONT}.get(name,name)
    def inspect(self,name):
        if name=='homecontrol-ingest':return dict(Id='lab-ingest-marker',Image='lab-ingest-image-marker')
        return inspect(self.actual(name))
    def model(self,path,resolve=True):return json.loads(Path(path).read_text())
    def database(self,args,*,data=None,timeout=120):
        return command(['docker','exec','-i','--user','postgres',DB,*args('postgres','constraints')],data,timeout)
    def sources(self,name,files):return super().sources(self.actual(name),files)
    def probes(self,name):return super().probes(self.actual(name))
    def site_disabled(self,name):return super().site_disabled(self.actual(name))
    def frontend(self,name,digest):return super().frontend(self.actual(name),digest)
    def editor(self):return super().editor(BACK)
    def tariff(self):return super().tariff(BACK)
    def utility(self):
        # Lab has no real P1/PV; their production modules are unchanged and
        # separately regression tested in the same immutable backend image.
        code="import json,urllib.request;print(json.dumps(json.load(urllib.request.urlopen('http://127.0.0.1:5000/api/power-wall/consumer-profiles'))))"
        data=json.loads(command(['docker','exec',BACK,'python','-B','-c',code]))
        summary=release.previous.acceptable_profiles(data)
        return {**release.previous.acceptable(dict(daily_balance_kwh=0,phase_covered_seconds=20,
            phase_valid_samples=3,grid_known_buckets=[1,1],site_states=['disabled']*3)),
            'consumer_profiles':summary,'scope':'synthetic_utility_gate_only'}
    def up(self,path,services):
        model=json.loads(Path(path).read_text())
        for service in services:
            image=model['services'][service]['image']
            if service=='backend':
                remove(BACK)
                options=['--network-alias','backend','--user','1000:1000','--memory','384m','--pids-limit','128',
                    '--tmpfs','/tmp:rw,nosuid,nodev,size=16m',
                    '--mount',f'type=bind,src={KIT}/lab_server.py,dst=/lab/lab_server.py,readonly',
                    '--health-cmd',"python -c 'import urllib.request;urllib.request.urlopen(\"http://127.0.0.1:5000/health\",timeout=2)'",
                    '--health-interval','1s','--health-timeout','3s','--health-retries','20',
                    '--entrypoint','gunicorn']
                for key,value in model['services'][service]['environment'].items():options+=['--env',key+'='+value]
                create(BACK,image,options,['--config','/dev/null','--chdir','/app','--bind','0.0.0.0:5000','--workers','1','--threads','2','--access-logfile','/dev/null','lab_server:app'])
                healthy(BACK)
            elif service=='frontend':
                remove(FRONT)
                create(FRONT,image,['--user','101:101','--memory','128m','--pids-limit','96',
                    '--tmpfs','/var/cache/nginx:rw,nosuid,nodev,uid=101,gid=101,size=16m',
                    '--tmpfs','/var/run:rw,nosuid,nodev,uid=101,gid=101,size=4m',
                    '--tmpfs','/tmp:rw,nosuid,nodev,uid=101,gid=101,size=8m',
                    '--publish',f'127.0.0.1:{PORT}:3000'])
                healthy(FRONT)
            else:raise AssertionError('No unrelated lab service may be recreated')


try:
    for name,args in ((NET,['--internal']),(WEB,[])):
        command(['docker','network','create',*args,name]);networks.append(name)
    create(DB,PG,['--network-alias','db','--user','999:999','--memory','384m','--pids-limit','96',
        '--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,uid=999,gid=999,size=256m',
        '--tmpfs','/var/run/postgresql:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--tmpfs','/tmp:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_DB=constraints'])
    for _ in range(120):
        if subprocess.run(['docker','exec',DB,'pg_isready','-h','127.0.0.1','-U','postgres','-d','constraints'],capture_output=True).returncode==0:break
        time.sleep(.25)
    else:raise RuntimeError('PostgreSQL unavailable')
    dev=KIT.parents[1]/'energy-development/consumer-integration-20261202'
    sql=(KIT/'fixture.sql').read_text()
    # Reuse the reviewed synthetic device/state seed, without applying the migration.
    source=(dev/'run_browser_lab.py').read_text()
    seed=source.split("    sql+='''",1)[1].split("'''",1)[0];sql+=seed
    definitions=ast.literal_eval(next(node.value for node in ast.parse((dev/'parent-backend/process_binding_service.py').read_text()).body
        if isinstance(node,ast.Assign) and any(isinstance(n,ast.Name) and n.id=='PROCESS_BINDING_DEFINITIONS' for n in node.targets)))
    for key in definitions:
        assert key.replace('_','').isalnum();sql+="insert into hc.process_sensor_binding(process_key) values('"+key+"');\n"
    sql+='create role tariff_reader login;'
    sql+=(KIT/'p1-fixture.sql').read_text()
    sql+='''
create table hc.irrigation_manual_session(status text);
create table hc.irrigation_solar_pump_run(stopped_at timestamptz);
create table hc.scheduler_run(completed_at timestamptz,status text);
create role hc_app login noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema hc to hc_app;grant select on all tables in schema hc to hc_app;
'''
    sql+='revoke create on database constraints from public;'
    sql+=(KIT.with_name('consumer-constraints-20261202')/'payload/db/consumer_constraint_drafts.sql').read_text()
    sql+=(KIT.with_name('consumer-constraints-20261202')/'payload/db/consumer_constraint_runtime_grant.sql').read_text()
    # Synthetic fixed-width OBIS observations, no production data copied.
    fields={'meter_serial_number':'SYNTHETIC-COST-LAB','cosem_logical_device_name':'SYNTHETIC-DEVICE'}
    for stamp,imp,exp in [('2026-12-02T10:00:00Z','00000100.000','00000020.000'),('2026-12-02T10:00:20Z','00000102.000','00000020.500')]:
        data=json.dumps({**fields,'active_import_energy_total':imp,'active_export_energy_total':exp})
        sql+=f"""insert into hc.tariff_p1_fixture(sample_id,received_at,source_time,source_timestamp,contract_version,invalid_fields,recording_mode,continuity_break,topic,
          provenance_version,origin,source_id,configuration_version,authentication,channel_id,adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,field_values)
          values('{uuid.uuid4()}','{stamp}','{stamp}','{stamp}',2,'{{}}','full',false,'homecontrol/tele/p1/esp-p1-1/telemetry',1,'measured','esp-p1-1','synthetic-v1','unauthenticated','synthetic-channel','esp-p1-1','esp-p1-1','grid','configured','synthetic-fixture',true,'synthetic-fixture','local',false,false,'{data}');"""
    command(['docker','exec','-i',DB,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','constraints'],sql.encode())
    m=copy.deepcopy(M);m.update(compose_file=str(OUT/'compose.json'),unrelated_containers={},
        ingest_container_id='lab-ingest-marker',ingest_image_id='lab-ingest-image-marker')
    m['services']['backend']['container']=BACK;m['services']['frontend']['container']=FRONT
    model={'services':{'backend':{'image':m['services']['backend']['previous_image_id'],'environment':{
        'LAB_DSN':'host=db dbname=constraints user=hc_app connect_timeout=3',
        'PYTHONPATH':'/app:/lab','PYTHONDONTWRITEBYTECODE':'1','ENERGY_CONSUMER_DRAFTS_ENABLED':'1','ENERGY_CONSUMER_OPERATOR_MODE':'legacy_shared'}},
        'frontend':{'image':m['services']['frontend']['previous_image_id']}}}
    compose=Path(m['compose_file']);raw=(json.dumps(model,indent=2)+'\n').encode();compose.write_bytes(raw)
    m['compose_sha256']=release.guard.digest(raw)
    expected=copy.deepcopy(model)
    for name,info in m['services'].items():expected['services'][name]['image']=info['candidate_image_id']
    expected['services']['backend']['environment'].update(release.PATCH)
    updated=(json.dumps(expected,indent=2,ensure_ascii=False)+'\n').encode();m['promoted_compose_sha256']=release.guard.digest(updated)
    engine=LabEngine();engine.up(compose,['backend','frontend'])
    for name,info in m['services'].items():info['baseline_container_id']=engine.inspect(info['container'])['Id']
    db_before=engine.inspect(DB)['Id']
    state=OUT/'state';state.mkdir(mode=0o700)
    deployed=release.deploy(m,engine,state)
    require=lambda condition:condition or (_ for _ in ()).throw(AssertionError('Lab assertion failed'))
    require(deployed['ok'] and deployed['database_changed'])
    report['deployment']=deployed
    # Only the test fixture creates day variants. Runtime retains SELECT-only day access.
    seed_code="""import copy,psycopg
from psycopg.rows import dict_row
from energy_tariff_annual_store import P1DayArtifacts,P1DayCollector
from energy_tariff_model import _hash
conn=lambda:psycopg.connect('host=db dbname=constraints user=postgres connect_timeout=3',row_factory=dict_row)
report=P1DayCollector(conn).snapshot('esp-p1-1','2026-12-02T00:00:00Z')
store=P1DayArtifacts(conn);store.put(report);other=copy.deepcopy(report);other['input_sha256']=_hash('synthetic-alternate-day');store.put(other)
"""
    command(['docker','exec',BACK,'python','-B','-c',seed_code])
    browser=PREFIX+'-browser'
    command(['docker','create','--pull','never','--name',browser,'--network','host','--read-only',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--user','1000:1000','--memory','768m','--pids-limit','256',
        '--tmpfs','/tmp:rw,exec,nosuid,nodev,size=256m',
        '--mount',f'type=bind,src={KIT}/browser.cjs,dst=/lab/browser.cjs,readonly',
        '--mount',f'type=bind,src={OUT},dst=/output','--env',f'LAB_URL=http://127.0.0.1:{PORT}',
        '--entrypoint','node',BROWSER,'/lab/browser.cjs'])
    containers.append(browser)
    result=subprocess.run(['docker','start','-a',browser],capture_output=True,timeout=180)
    (OUT/'browser.log').write_bytes(result.stdout+result.stderr)
    require(result.returncode==0 and inspect(browser)['State']['ExitCode']==0)
    count_sql="select json_build_object('tariffs',(select count(*) from hc.energy_tariff_snapshot),'archives',(select count(*) from hc.energy_tariff_cost_result),'days',(select count(*) from hc.energy_tariff_p1_day))"
    saved=engine.sql(count_sql);require(saved=={'tariffs':6,'archives':50,'days':2})
    report['rollback']=release.rollback(m,engine,state)
    require(engine.sql(count_sql)==saved)
    code="import urllib.request,urllib.error;\ntry:urllib.request.urlopen('http://127.0.0.1:5000/api/utility/energy-cost/capabilities');raise AssertionError()\nexcept urllib.error.HTTPError as error:assert error.code==404"
    command(['docker','exec',BACK,'python','-B','-c',code])
    engine.frontend(FRONT,m['previous_frontend_index_sha256'])
    compose.write_bytes(updated);engine.up(compose,['backend','frontend'])
    require(release.verify(m,engine)['ok']);require(engine.sql(count_sql)==saved)
    verify_saved="""import json,urllib.request
base='http://127.0.0.1:5000/api/utility/energy-cost/contracts/'
for width in (1440,390):
 path=base+'synthetic-ui-'+str(width)+'/archives'
 req=urllib.request.Request(path+'/history',data=b'{"limit":100,"before":null}',headers={'Content-Type':'application/json','Origin':'http://127.0.0.1:5000','X-HC-Cost-Editor':'1'})
 rows=json.load(urllib.request.urlopen(req))['history']['records'];assert len(rows)==25
 for row in rows:
  record=json.load(urllib.request.urlopen(path+'/'+row['result_id']))['archive']
  if row['reason']=='Teljes napi referencia':assert record['document']['preview']['estimate']['model_total']=='70.00'
print(json.dumps(dict(ok=True,archive_records_read_after_rollback_reapply=50)))
"""
    report['read_after_reapply']=json.loads(command(['docker','exec',BACK,'python','-B','-c',verify_saved]))
    require(engine.inspect(DB)['Id']==db_before)
    report.update(ok=True,rows_preserved_after_rollback_and_reapply=saved,lab_db_container_unchanged=True,
        migration_applied_once=True,image_mount_overlay=False,source_modules_verified=len(m['backend_sources']),
        rollback_old_tariff_route_absent=True,baseline_and_candidate_frontend_verified=True)
finally:
    for name in reversed(containers):command(['docker','rm','-f',name])
    for name in reversed(networks):command(['docker','network','rm',name])
    report['lab_removed']=True
    (OUT/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({key:value for key,value in report.items() if key not in ('deployment','rollback')}))
