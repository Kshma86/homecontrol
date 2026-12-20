"""Real candidate nginx/Gunicorn/route/SQL lab, followed by image rollback/reapply."""
import json
from pathlib import Path
import subprocess
import time
import urllib.request
import urllib.error
import uuid
import argparse

KIT=Path(__file__).resolve().parent
M=json.loads((KIT/'release-manifest.json').read_text())
parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=KIT/'lab-output-accepted')
OUTPUT=parser.parse_args().output.resolve();OUTPUT.mkdir(exist_ok=False)
PREFIX='hc-consumer-release-'+uuid.uuid4().hex[:8]
NETWORK=PREFIX+'-net';WEB=PREFIX+'-web';DB=PREFIX+'-db';BACK=PREFIX+'-backend';FRONT=PREFIX+'-frontend'
PG='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BROWSER='sha256:17403932fb05e99a328edbed8000a1ed42ba716a5444fa25d8b48af12332ad25'
created=[];networks=[];report={'ok':False,'production_changed':False,'database':'isolated PostgreSQL 16 tmpfs','full_product_app':False}

def command(args,data=None,timeout=60):
    result=subprocess.run(list(map(str,args)),input=data,capture_output=True,timeout=timeout)
    if result.returncode:
        (OUTPUT/'last-lab-error.log').write_bytes(result.stderr)
        raise RuntimeError('Lab command failed: '+str(args[0]))
    return result.stdout

def start(name,more,image,args=()):
    command(['docker','create','--pull','never','--name',name,'--network',NETWORK,
        '--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',*more,image,*args])
    created.append(name)
    if name==FRONT:command(['docker','network','connect',WEB,name])
    command(['docker','start',name])

def remove(name):
    if name in created:
        command(['docker','rm','-f',name]);created.remove(name)

def http(port,path,expected=200):
    deadline=time.monotonic()+35
    while time.monotonic()<deadline:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}'+path,timeout=2) as response:
                assert response.status==expected
                return response.read(),dict(response.headers)
        except urllib.error.HTTPError as error:
            if error.code==expected:return error.read(),dict(error.headers)
        except (OSError,AssertionError):pass
        time.sleep(.2)
    raise RuntimeError('Lab HTTP readiness timeout: '+path)

def pair(old=False):
    key='previous_image_id' if old else 'candidate_image_id'
    start(BACK,['--network-alias','backend','--memory','512m','--cpus','1',
        '--pids-limit','128','--tmpfs','/tmp:rw,nosuid,nodev,size=64m',
        '--mount',f'type=bind,src={KIT}/lab_server.py,dst=/lab/lab_server.py,readonly',
        '--env','PYTHONPATH=/app:/lab','--env','PYTHONDONTWRITEBYTECODE=1',
        '--env',f'LAB_DSN=host=db dbname=profiles user=consumer_reader',
        '--entrypoint','gunicorn'],M['services']['backend'][key],
        ['--bind','0.0.0.0:5000','--workers','2','--threads','2','--access-logfile','/dev/null','lab_server:app'])
    start(FRONT,['--memory','128m','--cpus','.5','--pids-limit','64','--user','101:101',
        '--tmpfs','/var/cache/nginx:rw,nosuid,nodev,uid=101,gid=101,size=16m',
        '--tmpfs','/var/run:rw,nosuid,nodev,uid=101,gid=101,size=4m',
        '--tmpfs','/tmp:rw,nosuid,nodev,uid=101,gid=101,size=8m',
        '--publish','127.0.0.1::3000'],M['services']['frontend'][key])
    port=int(json.loads(command(['docker','inspect',FRONT]))[0]['NetworkSettings']['Ports']['3000/tcp'][0]['HostPort'])
    http(port,'/health')
    return port

try:
    command(['docker','network','create','--internal',NETWORK]);networks.append(NETWORK)
    command(['docker','network','create',WEB]);networks.append(WEB)
    start(DB,['--network-alias','db','--memory','384m','--cpus','.5','--pids-limit','96',
        '--user','999:999','--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,uid=999,gid=999,size=256m',
        '--tmpfs','/var/run/postgresql:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--tmpfs','/tmp:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_DB=profiles'],PG)
    for attempt in range(60):
        probe=subprocess.run(['docker','exec',DB,'pg_isready','-h','127.0.0.1','-U','postgres','-d','profiles'],capture_output=True)
        if probe.returncode==0:break
        time.sleep(.25)
    else:raise RuntimeError('Lab PostgreSQL unavailable')
    sql='''create schema hc;
create table hc.device(id int primary key,platform text,name text,location text,manufacturer text,model text,is_active bool);
create table hc.entity(id int primary key,device_id int references hc.device,name text,topic_base text,is_active bool);
create table hc.entity_metric(entity_id int references hc.entity,metric_key text);
create table hc.power_wall_policy(entity_id int primary key,always_on bool,auto_climate bool,scheduler_enabled bool,scheduler_mode text,
 scheduler_window_start time,scheduler_window_end time,scheduler_min_on_minutes int,scheduler_max_on_minutes int,scheduler_min_off_minutes int,scheduler_max_off_minutes int);
insert into hc.device select n,'zigbee','Labor aljzat '||n,'Labor','Fixture','socket',true from generate_series(1,17)n;
insert into hc.entity select id,id,'socket-'||id,'lab/socket/'||id,true from hc.device;
insert into hc.entity_metric select id,unnest(array['switch_state','power','energy_kwh']) from hc.entity;
insert into hc.device values(866,'wifi','Kazán fogyasztásmérő','Kazán','Shelly','MiniPMG3',true),(867,'wifi','Másik mérő','Labor','Shelly','MiniPMG3',true),
 (900,'zigbee','Inaktív','Labor','Fixture','socket',false),(901,'zigbee','Mozgásérzékelő','Labor','Fixture','sensor',true);
insert into hc.entity select id,id,'fixture-'||id,'lab/fixture/'||id,true from hc.device where id>17;
insert into hc.entity_metric select id,unnest(array['power','energy_kwh']) from hc.entity where id in(866,867,900,901);
insert into hc.entity_metric values(901,'motion');
insert into hc.power_wall_policy values(1,false,false,true,'random','20:00','06:00',12,35,20,90);
create role consumer_reader login;
grant usage on schema hc to consumer_reader;
grant select on all tables in schema hc to consumer_reader;
'''
    command(['docker','exec','-i',DB,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','profiles'],data=sql.encode())
    port=pair()
    raw,headers=http(port,'/api/power-wall/consumer-profiles');inventory=json.loads(raw)
    assert inventory['summary']=={'total':19,'measurement_only':2,'switch_candidates':17,'energy_control_approved':0}
    assert all(not p['can_issue_energy_commands'] for p in inventory['profiles'])
    assert headers.get('Cache-Control')=='no-store'
    # Real SQL permissions, independently of read_only connection defaults.
    permission=command(['docker','exec',DB,'psql','-X','-At','-U','postgres','-d','profiles','-c',
        "select not has_table_privilege('consumer_reader','hc.entity','INSERT,UPDATE,DELETE')"])
    assert permission.strip()==b't'
    report.update(real_http=True,profile_api_injection=False,static_injection=False,
        sql_read_only_role=True,inventory_filtering=True,summary=inventory['summary'])
    (OUTPUT/'inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2)+'\n')
    remove(FRONT);remove(BACK)
    old_port=pair(old=True)
    http(old_port,'/api/power-wall/consumer-profiles',expected=404)
    index,_=http(old_port,'/index.html')
    import hashlib
    assert hashlib.sha256(index).hexdigest()!=M['frontend_index_sha256']
    report['previous_images_rollback_verified']=True
    remove(FRONT);remove(BACK)
    port=pair();assert len(json.loads(http(port,'/api/power-wall/consumer-profiles')[0])['profiles'])==19
    assert hashlib.sha256(http(port,'/index.html')[0]).hexdigest()==M['frontend_index_sha256']
    report['candidate_reapply_verified']=True
    args=['docker','run','--rm','--pull','never','--network','host','--read-only','--memory','1g','--cpus','2',
        '--pids-limit','256','--user','1000:1000','--cap-drop','ALL','--security-opt','no-new-privileges',
        '--tmpfs','/tmp:rw,exec,nosuid,nodev,size=256m','--env',f'LAB_PORT={port}',
        '--mount',f'type=bind,src={KIT},dst=/kit,readonly','--mount',f'type=bind,src={OUTPUT},dst=/output',
        '--entrypoint','node',BROWSER,'/kit/lab_browser.cjs']
    with (OUTPUT/'browser.log').open('wb') as log:
        result=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=100)
    assert result.returncode==0,'Runtime browser acceptance failed'
    report['browser']=json.loads((OUTPUT/'runtime-browser.json').read_text())
    report['ok']=True
except BaseException:
    for name in created:
        (OUTPUT/(name+'.log')).write_bytes(command(['docker','logs',name]))
    raise
finally:
    for name in list(reversed(created)):remove(name)
    for name in reversed(networks):command(['docker','network','rm',name])
    report['lab_containers_removed']=not created
    report['lab_networks_removed']=True
    (OUTPUT/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='browser'}))
