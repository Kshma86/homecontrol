import json,subprocess,time,os,sys,uuid,shutil
from pathlib import Path
ROOT=Path('/srv/docker/homecontrol');OUT=Path('/tmp/hc_reaudit_20261104/ingest-integration');OUT.mkdir();OUT.chmod(0o777)
sys.path.insert(0,str(ROOT/'scripts'))
from stage_hc_test_source import stage
nonce=uuid.uuid4().hex[:10];source=stage(Path('/tmp/hc-reaudit-ingest-'+nonce),'deployed')
names={k:'hc-reaudit-'+nonce+'-'+k for k in ('test','db','mqtt')};volume='hc-reaudit-'+nonce+'-pg';created=[];label='hc.reaudit=20261104-'+nonce
images={n:json.loads(subprocess.check_output(['docker','inspect',n]))[0]['Image'] for n in ('homecontrol-ingest','homecontrol-postgres','homecontrol-mqtt')}
def run(*args,**kw):
 p=subprocess.run(['docker',*args],text=True,capture_output=True,timeout=60,**kw)
 if p.returncode:raise RuntimeError(str(args[:3])+': '+p.stderr[-1200:])
 return p.stdout
(OUT/'mosquitto.conf').write_text('listener 1883 127.0.0.1\nallow_anonymous true\npersistence false\n')
common=['--label',label,'--cap-drop','ALL','--security-opt','no-new-privileges','--memory','512m','--cpus','1','--pids-limit','128']
try:
 run('volume','create','--label',label,volume)
 run('run','--rm','--label',label,'--network','none','--user','0','--cap-drop','ALL','--cap-add','CHOWN','-v',volume+':/data','--entrypoint','chown',images['homecontrol-postgres'],'999:999','/data')
 for kind,image,options in [('mqtt',images['homecontrol-mqtt'],['--network','none','--user','1883:1883','--read-only','-v',str(OUT/'mosquitto.conf')+':/mosquitto/config/mosquitto.conf:ro']),('db',images['homecontrol-postgres'],['--network','container:'+names['mqtt'],'--user','999:999','--read-only','--tmpfs','/var/run/postgresql:rw,uid=999,gid=999,size=8m','--tmpfs','/tmp:rw,size=16m','-e','POSTGRES_HOST_AUTH_METHOD=trust','-e','POSTGRES_DB=hc11_recovery_test','-v',volume+':/var/lib/postgresql/data'])]:
  run('run','-d','--name',names[kind],*common,*options,image);created.append(names[kind])
 for _ in range(120):
  p=subprocess.run(['docker','exec',names['db'],'pg_isready','-h','127.0.0.1','-U','postgres'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  if p.returncode==0:break
  time.sleep(.15)
 else:raise RuntimeError('PG readiness timeout')
 run('exec',names['db'],'createdb','-h','127.0.0.1','-U','postgres','hc06_sleeping_test')
 command=['docker','run','--rm','--name',names['test'],*common,'--network','container:'+names['mqtt'],'--read-only','--user','1000:1000','--tmpfs','/tmp:rw,size=64m','-e','PYTHONDONTWRITEBYTECODE=1','-e','PYTHONPATH=/audit/apps/hc_ingest','-e','HC11_RECOVERY_LAB=1','-e','HC33_RECOVERY_LAB=1','-e','HC06_SLEEP_TEST_POSTGRES=1','-e','HC06_SLEEP_TEST_DATABASE_URL=postgresql://postgres@127.0.0.1/hc06_sleeping_test','-v',str(source)+':/audit:ro','-v',str(OUT)+':/evidence','--workdir','/audit/apps/hc_ingest','--entrypoint','python',images['homecontrol-ingest'],'-B','-m','unittest','-v','test_ingest_recovery_postgres','test_measurement_batch_postgres','test_safety_events_postgres']
 with (OUT/'tests.log').open('w') as log:
  proc=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT);created.append(names['test']);deadline=time.monotonic()+120
  while proc.poll() is None:
   for action in ('stop','start'):
    marker=OUT/('request-'+action)
    if marker.exists():
     marker.unlink();run(action,names['db']);(OUT/('done-'+action)).touch()
   if time.monotonic()>deadline:proc.terminate();raise RuntimeError('integration timeout')
   time.sleep(.05)
  result={'ok':proc.returncode==0,'images':images,'label':label,'production_changed':False,'network':'none; own broker namespace','log':'tests.log'}
  (OUT/'summary.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
finally:
 for name in reversed(created):
  p=subprocess.run(['docker','inspect',name],capture_output=True)
  if p.returncode==0:
   assert json.loads(p.stdout)[0]['Config']['Labels'].get('hc.reaudit')=='20261104-'+nonce
   subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 subprocess.run(['docker','volume','rm',volume],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 shutil.rmtree(source)
