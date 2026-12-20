"""Start/clean an isolated SQL/API/editor lab, with published loopback HTTP only."""
import argparse
import json
import subprocess
import time
import uuid
from pathlib import Path
import urllib.request

KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True)
p.add_argument('--preview',type=Path,default=KIT/'preview-final');a=p.parse_args()
preview=a.preview.resolve()
OUT=a.output.resolve();OUT.mkdir(parents=True,exist_ok=False)
prefix='hc-consumer-workflow-'+uuid.uuid4().hex[:8];network=prefix+'-net';web=prefix+'-web'
containers=[];networks=[];report={'ok':False,'production_changed':False,'lab_only':True}
PG='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BACK='sha256:687df9775b69ae0233aa5fc68fc95f3400957acc7571fa29a5c89c49a163f1e4'
BROWSER='sha256:17403932fb05e99a328edbed8000a1ed42ba716a5444fa25d8b48af12332ad25'
def command(args,data=None,timeout=60):
    r=subprocess.run(list(map(str,args)),input=data,capture_output=True,timeout=timeout)
    if r.returncode:
        (OUT/'last-error.log').write_bytes(r.stdout+r.stderr);raise RuntimeError('Lab command failed: '+str(args[:2]))
    return r.stdout
def create(name,image,options,arguments=()):
    command(['docker','create','--pull','never','--name',name,'--network',network,
        '--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',*options,image,*arguments])
    containers.append(name)
try:
    for name,args in ((network,['--internal']),(web,[])):
        command(['docker','network','create',*args,name]);networks.append(name)
    db=prefix+'-db';server=prefix+'-api';browser=prefix+'-browser'
    create(db,PG,['--network-alias','db','--user','999:999','--memory','384m','--pids-limit','96',
        '--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,uid=999,gid=999,size=256m',
        '--tmpfs','/var/run/postgresql:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--tmpfs','/tmp:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_DB=constraints'])
    command(['docker','start',db])
    for _ in range(120):
        if subprocess.run(['docker','exec',db,'pg_isready','-h','127.0.0.1','-U','postgres','-d','constraints'],capture_output=True).returncode==0:break
        time.sleep(.25)
    else:raise RuntimeError('PostgreSQL unavailable')
    sql=(KIT/'fixture.sql').read_text()
    sql+='''
insert into hc.device(id,platform,name,location,manufacturer,model,is_active) values
 (1,'zigbee','Labor aljzat 1440','Labor','Fixture','socket',true),(2,'zigbee','Labor aljzat 390','Labor','Fixture','socket',true),
 (866,'wifi','Kazán labor 1440','Labor','Shelly','MiniPMG3',true),(867,'wifi','Kazán labor 390','Labor','Shelly','MiniPMG3',true);
insert into hc.entity(id,device_id,name,topic_base,is_active) select id,id,'entity-'||id,'lab/source',true from hc.device;
insert into hc.entity_metric select id,unnest(array['power','energy_kwh']),true from hc.entity;
insert into hc.entity_metric values(1,'switch_state',true),(2,'switch_state',true);
insert into hc.entity_presence select id,'online' from hc.entity;
insert into hc.entity_state select id,'switch_state','2026-12-02T10:00:00Z'::timestamptz,false,
 jsonb_build_object('retained',false,'recv_ts',extract(epoch from '2026-12-02T10:00:00Z'::timestamptz)::bigint,'topic_base','lab/source') from hc.entity;
insert into hc.measurement select e.id,'switch_state',t.at,t.value,
 jsonb_build_object('retained',false,'recv_ts',extract(epoch from t.at)::bigint,'topic_base','lab/source')
 from hc.entity e cross join (values
 ('2026-12-02T09:59:50Z'::timestamptz,false),('2026-12-02T09:00:00Z'::timestamptz,false),
 ('2026-12-02T08:59:50Z'::timestamptz,true)) t(at,value);
'''
    # Explicit unassignment exercises the actual existing binding resolver.
    import ast
    definitions=ast.literal_eval(next(node.value for node in ast.parse((KIT/'parent-backend/process_binding_service.py').read_text()).body
        if isinstance(node,ast.Assign) and any(isinstance(n,ast.Name) and n.id=='PROCESS_BINDING_DEFINITIONS' for n in node.targets)))
    for key in definitions:
        assert key.replace('_','').isalnum()
        sql+="insert into hc.process_sensor_binding(process_key) values('"+key+"');\n"
    sql+=(KIT/'payload/db/consumer_constraint_drafts.sql').read_text()
    sql+='''create role constraint_operator login;
grant usage on schema hc to constraint_operator;
grant select on all tables in schema hc to constraint_operator;
grant insert on hc.energy_consumer_constraint_revision to constraint_operator;
'''
    command(['docker','exec','-i',db,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','constraints'],sql.encode())
    create(server,BACK,['--user','1000:1000','--memory','256m','--pids-limit','96',
        '--tmpfs','/tmp:rw,nosuid,nodev,size=16m','--publish','127.0.0.1::5000',
        '--mount',f'type=bind,src={KIT}/payload/backend,dst=/candidate,readonly',
        '--mount',f'type=bind,src={KIT}/lab_server.py,dst=/lab/lab_server.py,readonly',
        '--mount',f'type=bind,src={preview},dst=/preview,readonly',
        '--env','LAB_DSN=host=db dbname=constraints user=constraint_operator connect_timeout=3',
        '--env','PYTHONPATH=/candidate:/lab:/app','--env','PYTHONDONTWRITEBYTECODE=1',
        '--entrypoint','gunicorn'],['--chdir','/candidate','--bind','0.0.0.0:5000','--workers','2','--threads','2','--access-logfile','/dev/null','lab_server:app'])
    command(['docker','network','connect',web,server]);command(['docker','start',server])
    port=json.loads(command(['docker','inspect',server]))[0]['NetworkSettings']['Ports']['5000/tcp'][0]['HostPort']
    for _ in range(80):
        try:
            urllib.request.urlopen(f'http://127.0.0.1:{port}/',timeout=1).close();break
        except OSError:time.sleep(.25)
    else:
        (OUT/'server.log').write_bytes(command(['docker','logs',server]));raise RuntimeError('Lab HTTP unavailable')
    # Browser uses host networking to reach ONLY the published loopback lab port.
    command(['docker','create','--pull','never','--name',browser,'--network','host','--read-only',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--user','1000:1000',
        '--memory','768m','--pids-limit','256','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=256m',
        '--mount',f'type=bind,src={KIT}/browser.cjs,dst=/lab/browser.cjs,readonly',
        '--mount',f'type=bind,src={OUT},dst=/output',
        '--env',f'LAB_URL=http://127.0.0.1:{port}','--entrypoint','node',BROWSER,'/lab/browser.cjs'])
    containers.append(browser)
    result=subprocess.run(['docker','start','-a',browser],capture_output=True,timeout=150)
    (OUT/'browser.log').write_bytes(result.stdout+result.stderr)
    status=json.loads(command(['docker','inspect',browser]))[0]['State']['ExitCode']
    if result.returncode or status:raise RuntimeError('Browser scenario failed')
    counts=command(['docker','exec',db,'psql','-X','-At','-U','postgres','-d','constraints','-c',
        'select entity_id,count(*),max(revision) from hc.energy_consumer_constraint_revision group by entity_id order by entity_id']).decode()
    assert counts.strip().splitlines()==['1|4|4','2|4|4','866|1|1','867|1|1'],counts
    report.update(ok=True,real_sql=True,writer_is_not_owner=True,counts=counts.strip().splitlines())
finally:
    for name in reversed(containers):command(['docker','rm','-f',name])
    for name in reversed(networks):command(['docker','network','rm',name])
    report['lab_removed']=True
    (OUT/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))
