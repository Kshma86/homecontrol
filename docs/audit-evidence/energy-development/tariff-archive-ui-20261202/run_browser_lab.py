"""Full built frontend + true cost API/SQL lab, published only on loopback."""
import argparse,hashlib,json,subprocess,time,uuid,urllib.request
from pathlib import Path
KIT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--dist',type=Path,required=True);a=p.parse_args()
OUT=a.output.resolve();OUT.mkdir(parents=True,exist_ok=False);dist=a.dist.resolve()
PREFIX='hc-tariff-archive-ui-new-'+uuid.uuid4().hex[:8];net=PREFIX+'-net';web=PREFIX+'-web';db=PREFIX+'-db';server=PREFIX+'-api';browser=PREFIX+'-browser'
containers=[];networks=[];report=dict(ok=False,lab_only=True,full_product_workers=False,production_changed=False)
PG='sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BACK='sha256:e9763cd3e4324603012045d8a03c4554c667d7c4dbef80ebfc9d78621ea6474a'
BROWSER='sha256:17403932fb05e99a328edbed8000a1ed42ba716a5444fa25d8b48af12332ad25'
def command(args,data=None,timeout=60):
 r=subprocess.run(list(map(str,args)),input=data,capture_output=True,timeout=timeout)
 if r.returncode:(OUT/'last-error.log').write_bytes(r.stdout+r.stderr);raise RuntimeError('Lab tool failed: '+str(args[:2]))
 return r.stdout

def snapshot():
 names=['homecontrol-backend','homecontrol-frontend','homecontrol-ingest','homecontrol-ha-growatt-poller']
 rows=json.loads(command(['docker','inspect',*names]))
 return {r['Name']:dict(Id=r['Id'],Image=r['Image'],RestartCount=r['RestartCount'],StartedAt=r['State']['StartedAt']) for r in rows}

def create(name,image,options,args=()):
 command(['docker','create','--pull','never','--name',name,'--network',net,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',*options,image,*args]);containers.append(name)
try:
 manifest=json.loads((KIT/'payload-manifest.json').read_text())
 for name,h in manifest.items():assert hashlib.sha256((KIT/'payload'/name).read_bytes()).hexdigest()==h,name
 before=snapshot()
 for name,options in [(net,['--internal']),(web,[])]:command(['docker','network','create',*options,name]);networks.append(name)
 create(db,PG,['--network-alias','db','--user','999:999','--memory','384m','--pids-limit','96',
  '--tmpfs','/var/lib/postgresql/data:rw,nosuid,nodev,uid=999,gid=999,size=256m','--tmpfs','/var/run/postgresql:rw,nosuid,nodev,uid=999,gid=999,size=8m',
  '--tmpfs','/tmp:rw,nosuid,nodev,uid=999,gid=999,size=8m','--env','POSTGRES_HOST_AUTH_METHOD=trust','--env','POSTGRES_DB=cost'])
 command(['docker','start',db])
 for _ in range(100):
  if subprocess.run(['docker','exec',db,'pg_isready','-h','127.0.0.1','-U','postgres','-d','cost'],capture_output=True).returncode==0:break
  time.sleep(.25)
 else:raise RuntimeError('Lab DB timeout')
 sql='create schema hc; create role tariff_writer login; create role tariff_reader login;\n'
 for name in ['energy_tariff_snapshot.sql','energy_tariff_p1_day.sql','energy_tariff_cost_result.sql']:sql+=(KIT/'payload/db'/name).read_text()+'\n'
 sql+=(KIT/'p1-fixture.sql').read_text()+'''\ngrant usage on schema hc to tariff_writer,tariff_reader;
 grant select,insert on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day to tariff_writer;
 grant select on hc.utility_p1_sample_with_provenance to tariff_writer;
 '''
 for i,(stamp,imp,exp) in enumerate([('2026-12-02T10:00:00Z','00000100.000','00000020.000'),('2026-12-02T10:00:20Z','00000102.000','00000020.500')]):
  fields=json.dumps(dict(active_import_energy_total=imp,active_export_energy_total=exp,meter_serial_number='SYNTHETIC-COST-LAB',cosem_logical_device_name='SYNTHETIC-DEVICE'))
  sql+=f"""insert into hc.tariff_p1_fixture(sample_id,received_at,source_time,source_timestamp,contract_version,invalid_fields,recording_mode,continuity_break,topic,
   provenance_version,origin,source_id,configuration_version,authentication,channel_id,adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,field_values)
   values('{uuid.uuid4()}','{stamp}','{stamp}','{stamp}',2,'{{}}','full',false,'homecontrol/tele/p1/esp-p1-1/telemetry',1,'measured','esp-p1-1','synthetic-v1','unauthenticated','synthetic-channel','esp-p1-1','esp-p1-1','grid','configured','synthetic-fixture',true,'synthetic-fixture','local',false,false,'{fields}');\n"""
 sql+='''create role hc_app login noinherit; revoke create on database cost from public; grant usage on schema hc to hc_app; grant select,insert on hc.energy_tariff_snapshot,hc.energy_tariff_cost_result to hc_app; grant select on hc.energy_tariff_p1_day,hc.utility_p1_sample_with_provenance to hc_app;'''
 command(['docker','exec','-i',db,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','cost'],sql.encode())
 create(server,BACK,['--user','1000:1000','--memory','384m','--pids-limit','96','--tmpfs','/tmp:rw,nosuid,nodev,size=16m','--publish','127.0.0.1::5000',
  '--mount',f'type=bind,src={KIT}/payload/backend,dst=/candidate,readonly','--mount',f'type=bind,src={KIT}/lab_server.py,dst=/lab/lab_server.py,readonly',
  '--mount',f'type=bind,src={dist},dst=/dist,readonly','--mount',f'type=bind,src={OUT},dst=/output','--env','LAB_DSN=host=db dbname=cost user=tariff_writer connect_timeout=3','--env','LAB_RUNTIME_DSN=host=db dbname=cost user=hc_app connect_timeout=3',
  '--env','PYTHONPATH=/candidate:/lab','--env','PYTHONDONTWRITEBYTECODE=1','--entrypoint','gunicorn'],
  ['--chdir','/lab','--config','/dev/null','--error-logfile','/output/gunicorn.log','--capture-output','--bind','0.0.0.0:5000','--workers','1','--threads','2','--access-logfile','/dev/null','lab_server:app'])
 command(['docker','network','connect',web,server]);command(['docker','start',server])
 port=json.loads(command(['docker','inspect',server]))[0]['NetworkSettings']['Ports']['5000/tcp'][0]['HostPort']
 for _ in range(100):
  try:urllib.request.urlopen('http://127.0.0.1:'+port+'/',timeout=1).close();break
  except OSError:time.sleep(.25)
 else:
  info=json.loads(command(['docker','inspect',server]))[0]
  (OUT/'server-state.json').write_text(json.dumps({k:info[k] for k in ['Path','Args','State']},indent=2)+'\n')
  probe=subprocess.run(['docker','exec',server,'python','-B','-c',"import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:5000/',timeout=2).status)"],capture_output=True,timeout=5)
  (OUT/'internal-probe.log').write_bytes(probe.stdout+probe.stderr)
  raise RuntimeError('Lab server unavailable')
 command(['docker','create','--pull','never','--name',browser,'--network','host','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
  '--user','1000:1000','--memory','768m','--pids-limit','256','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=256m',
  '--mount',f'type=bind,src={KIT}/browser.cjs,dst=/lab/browser.cjs,readonly','--mount',f'type=bind,src={OUT},dst=/output',
  '--env','LAB_URL=http://127.0.0.1:'+port,'--entrypoint','node',BROWSER,'/lab/browser.cjs']);containers.append(browser)
 result=subprocess.run(['docker','start','-a',browser],capture_output=True,timeout=180);(OUT/'browser.log').write_bytes(result.stdout+result.stderr)
 state=json.loads(command(['docker','inspect',browser]))[0]['State']['ExitCode']
 if result.returncode or state:raise RuntimeError('Browser scenario failed')
 counts=command(['docker','exec',db,'psql','-X','-At','-U','postgres','-d','cost','-c',
  'select contract_id,count(*),max(revision) from hc.energy_tariff_snapshot group by contract_id order by contract_id']).decode().strip().splitlines()
 assert counts==['synthetic-ui-1440|3|3','synthetic-ui-390|3|3'],counts
 after=snapshot();assert before==after,'Production application container drift'
 report.update(ok=True,actual_cost_api_and_sql=True,full_built_frontend=True,counts=counts,application_containers_unchanged=True,before=before,after=after)
finally:
 if server in containers:(OUT/'server.log').write_bytes(command(['docker','logs',server]))
 for name in reversed(containers):command(['docker','rm','-f',name])
 for name in reversed(networks):command(['docker','network','rm',name])
 report['lab_removed']=True;(OUT/'result.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k not in ['before','after']}))
