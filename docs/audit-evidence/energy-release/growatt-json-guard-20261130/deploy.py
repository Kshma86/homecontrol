"""Deploy only the verified Growatt image; restore the previous image on startup failure."""
import argparse,fcntl,hashlib,io,json,os,stat,subprocess,sys,tarfile,tempfile,time
from datetime import datetime,timezone
from pathlib import Path
import preflight

HERE=Path(__file__).resolve().parent
REPO=Path('/srv/docker/homecontrol')
STATE=REPO/'maintenance/growatt-json-guard-20261130-state'
EVIDENCE=REPO/'docs/audit-evidence/energy-release/growatt-json-guard-20261130-execution'
SERVICE=preflight.SERVICE
class DeployError(Exception):pass

def now():return datetime.now(timezone.utc).isoformat()
def digest(data):return hashlib.sha256(data).hexdigest()
def require(value,code):
 if not value:raise DeployError(code)

def atomic_write(path,data,*,mode=0o600,uid=None,gid=None):
 path=Path(path);require(not path.is_symlink(),'symlink_destination')
 fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
 try:
  with os.fdopen(fd,'wb',closefd=False) as f:
   f.write(data);f.flush();os.fsync(fd)
  if uid is not None:os.fchown(fd,uid,gid)
  os.fchmod(fd,mode)
  os.replace(name,path)
  directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
  try:os.fsync(directory)
  finally:os.close(directory)
 finally:
  os.close(fd)
  try:os.unlink(name)
  except FileNotFoundError:pass

def write_json(path,data,mode=0o600):atomic_write(path,(json.dumps(data,indent=2)+'\n').encode(),mode=mode)

def verify_seal(here):
 for line in (here/'SHA256SUMS').read_text().splitlines():
  expected,name=line.split('  ',1);relative=Path(name)
  require(not relative.is_absolute() and '..' not in relative.parts,'unsafe_seal_path')
  p=here/relative
  require(not p.is_symlink() and p.is_file() and digest(p.read_bytes())==expected,'package_integrity_failed')

def compatible(before,after):
 for key in ('Cmd','Entrypoint','WorkingDir','User','Healthcheck'):
  require(before['Config'].get(key)==after['Config'].get(key),'runtime_config_drift')
 env=lambda d:dict(x.split('=',1) for x in d['Config'].get('Env',[]) if '=' in x)
 require(env(before)==env(after),'runtime_environment_drift')
 for key in ('NetworkMode','RestartPolicy','LogConfig'):
  require(before['HostConfig'].get(key)==after['HostConfig'].get(key),'runtime_host_config_drift')
 mounts=lambda d:sorted((m['Type'],m['Source'],m['Destination'],m['RW']) for m in d.get('Mounts',[]))
 require(mounts(before)==mounts(after),'runtime_mount_drift')
 for key in ('com.docker.compose.project','com.docker.compose.service'):
  require((before['Config'].get('Labels') or {}).get(key)==(after['Config'].get('Labels') or {}).get(key),'runtime_compose_identity_drift')

def public_container(d):
 return dict(id=d['Id'],image=d['Image'],status=d['State']['Status'],health=d['State'].get('Health',{}).get('Status'),started_at=d['State'].get('StartedAt'),restart_count=d.get('RestartCount'))

class Engine:
 def command(self,args,timeout=60):
  p=subprocess.run(args,capture_output=True,timeout=timeout)
  if p.returncode:raise DeployError('docker_command_failed')
  return p.stdout
 def inspect(self):return json.loads(self.command(['docker','inspect',SERVICE]))[0]
 def inventory(self):
  names=self.command(['docker','ps','-a','--format','{{.Names}}']).decode().splitlines()
  if not names:return {}
  rows=json.loads(self.command(['docker','inspect',*names]))
  return {d['Name'].lstrip('/'):public_container(d) for d in rows if d['Name'].lstrip('/')!=SERVICE}
 def file(self,path,limit):
  raw=self.command(['docker','cp',SERVICE+':'+path,'-'])
  with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
   rows=archive.getmembers();require(len(rows)==1 and rows[0].isreg() and rows[0].size<limit,'invalid_container_file')
   return archive.extractfile(rows[0]).read()
 def up(self,compose):
  base=['docker','compose','-p','homecontrol','-f',str(compose),'--profile','ha-growatt']
  self.command(base+['config','--quiet'])
  self.command(base+['up','-d','--no-deps','--no-build','--pull','never','--wait','--wait-timeout','120',SERVICE],timeout=180)
 def verified(self,image,source_hash,timeout=90):
  deadline=time.monotonic()+timeout
  while True:
   d=self.inspect()
   require(d['Image']==image,'wrong_running_image')
   require(digest(self.file('/app/ha_growatt_poller.py',131072))==source_hash,'wrong_running_source')
   try:
    require(d['State']['Status']=='running' and d['State'].get('Health',{}).get('Status')=='healthy','startup_not_healthy')
    health=json.loads(self.file('/tmp/hc_worker_health.json',16384));preflight.fresh_health(health,time.time())
    return d
   except (DeployError,preflight.CheckError,OSError,ValueError):
    if time.monotonic()>=deadline:raise DeployError('startup_readiness_failed') from None
    time.sleep(2)

class Release:
 def __init__(self,here=HERE,state=STATE,evidence=EVIDENCE,engine=None,check=None):
  self.here=Path(here);self.state=Path(state);self.evidence=Path(evidence)
  self.engine=engine or Engine();self.check=check or (lambda:preflight.check(False))
  self.m=json.loads((self.here/'release-manifest.json').read_text());self.compose=Path(self.m['compose_file'])
  self.record=dict(schema='hc.growatt.deployment.v1',started_at=now(),ok=False,production_changed=False,monitoring_complete=False,previous_image_id=self.m['previous_image_id'],candidate_image_id=self.m['candidate_image_id'])
 def save(self,phase):
  self.record['phase']=phase;write_json(self.state/'transaction.json',self.record)
 def receipt(self):
  self.record['recorded_at']=now();write_json(self.evidence/'deployment-receipt.json',self.record,0o644)
 def metadata(self):return json.loads((self.state/'compose-metadata.json').read_text())
 def replace_compose(self,data):
  meta=self.metadata()
  atomic_write(self.compose,data,mode=meta['mode'],uid=meta['uid'],gid=meta['gid'])
 def rollback(self):
  old=(self.state/'compose.before.json').read_bytes()
  require(digest(old)==self.m['compose_sha256'],'backup_hash_mismatch')
  current=digest(self.compose.read_bytes())
  require(current in (self.m['compose_sha256'],self.m['promoted_compose_sha256']),'compose_changed_during_release')
  if current!=self.m['compose_sha256']:self.replace_compose(old)
  self.save('restoring_previous_image');self.engine.up(self.compose)
  restored=self.engine.verified(self.m['previous_image_id'],self.m['previous_source_sha256'])
  self.record.update(rolled_back=True,production_changed=True,target=public_container(restored))
  self.save('rolled_back');return restored
 def deploy(self):
  require(not (self.state/'compose.before.json').exists(),'previous_attempt_exists_use_receipt_or_rollback')
  self.record['full_preflight']=self.check()
  require(self.record['full_preflight'].get('release_ready') is True,'full_preflight_not_ready')
  before=self.engine.inspect();others=self.engine.inventory()
  require(not self.compose.is_symlink(),'symlink_compose')
  info=self.compose.stat();original=self.compose.read_bytes()
  require(stat.S_ISREG(info.st_mode) and digest(original)==self.m['compose_sha256'],'compose_baseline_changed')
  old='"image": "'+self.m['previous_image_id']+'"';new='"image": "'+self.m['candidate_image_id']+'"'
  require(original.count(old.encode())==1,'ambiguous_image_replacement')
  updated=original.replace(old.encode(),new.encode(),1)
  require(digest(updated)==self.m['promoted_compose_sha256'],'promotion_hash_mismatch')
  write_json(self.state/'compose-metadata.json',dict(mode=stat.S_IMODE(info.st_mode),uid=info.st_uid,gid=info.st_gid))
  atomic_write(self.state/'compose.before.json',original)
  require(digest((self.state/'compose.before.json').read_bytes())==self.m['compose_sha256'],'backup_write_failed')
  self.record['before_target']=public_container(before);self.record['before_other_containers']=others;self.save('backed_up')
  try:
   require(self.compose.stat().st_ino==info.st_ino and digest(self.compose.read_bytes())==self.m['compose_sha256'],'compose_changed_before_promotion')
   self.replace_compose(updated);self.record['production_changed']=True;self.save('compose_promoted')
   print('Growatt image csere és indulási ellenőrzés...',flush=True)
   self.engine.up(self.compose)
   after=self.engine.verified(self.m['candidate_image_id'],self.m['candidate_source_sha256']);compatible(before,after)
   self.record.update(ok=True,target=public_container(after),compose_sha256=digest(self.compose.read_bytes()),other_containers_unchanged=others==self.engine.inventory())
   require(self.record['other_containers_unchanged'],'other_container_state_changed')
   self.save('deployed_initial_checks_passed')
  except Exception:
   self.record['ok']=False
   # A concurrent third-party Compose edit is never overwritten.
   try:self.rollback()
   except Exception:
    self.record['rollback_failed']=True;self.save('manual_recovery_required')
   raise DeployError('deployment_failed_see_receipt') from None
 def run(self,action):
  require(not self.state.is_symlink() and not self.evidence.is_symlink(),'symlink_state_directory')
  self.state.mkdir(mode=0o700,parents=True,exist_ok=True);self.evidence.mkdir(mode=0o755,parents=True,exist_ok=True)
  fd=os.open(self.state/'release.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
  try:
   fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
   try:
    self.record['action']=action
    if action=='deploy':self.deploy()
    else:
     self.rollback();self.record['ok']=True
    self.receipt();return self.record
   except Exception:
    self.receipt();raise
  finally:os.close(fd)

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('deploy','rollback'));args=parser.parse_args()
 if os.geteuid()!=0:
  print(json.dumps(dict(ok=False,production_changed=False,error='Rootjog szükséges; sudo python3 -B deploy.py '+args.action)));return 2
 try:
  verify_seal(HERE);report=Release().run(args.action)
 except Exception:
  print(json.dumps(dict(ok=False,error='Az átállás megállt; lásd a titokmentes deployment-receipt.json eredményt.',receipt=str(EVIDENCE/'deployment-receipt.json'))));return 2
 print(json.dumps({k:v for k,v in report.items() if k not in ('before_other_containers',)}));return 0
if __name__=='__main__':raise SystemExit(main())
