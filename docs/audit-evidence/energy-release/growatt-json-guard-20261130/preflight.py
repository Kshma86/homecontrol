"""Read-only release checks. Full mode resolves protected Compose inputs in memory."""
import argparse,copy,hashlib,io,json,math,subprocess,sys,tarfile,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
SERVICE='homecontrol-ha-growatt-poller'
FIELDS=('Cmd','Entrypoint','WorkingDir','User','Env','Healthcheck','ExposedPorts','Volumes','Labels','StopSignal','Shell')
class CheckError(Exception):pass

def require(ok,message):
 if not ok:raise CheckError(message)

def command(args):
 p=subprocess.run(args,capture_output=True,timeout=60)
 # Never relay raw Compose stdout/stderr, which can contain secrets.
 if p.returncode:raise CheckError('A parancs nem sikerült; Docker-jog és a védett Compose-fájlok olvasásához rootjog szükséges.')
 return p.stdout

def image_pair(before,after):
 require(all(before['Config'].get(k)==after['Config'].get(k) for k in FIELDS),'Az image futtatási konfigurációja is megváltozott.')
 require(after['RootFS']['Layers'][:-1]==before['RootFS']['Layers'],'Az új image nem pontosan egy réteggel bővíti a rögzített alapot.')

def compose_pair(before,after,image):
 expected=copy.deepcopy(before)
 require(SERVICE in expected.get('services',{}),'Hiányzó Growatt-szolgáltatás.')
 expected['services'][SERVICE]['image']=image
 require(after==expected,'Az image-mezőn túl is változik a Compose-konfiguráció.')

def environment_matches(model,image,container):
 env=dict(v.split('=',1) for v in image['Config'].get('Env',[]) if '=' in v)
 configured=model['services'][SERVICE].get('environment') or {}
 require(isinstance(configured,dict),'A Compose-környezet nincs feloldva.')
 for key,value in configured.items():
  if value is None:env.pop(key,None)
  else:env[key]=str(value)
 actual=dict(v.split('=',1) for v in container['Config'].get('Env',[]) if '=' in v)
 require(env==actual,'A feloldott környezet eltér a futó pollerétől; értékek nem kerülnek kiírásra.')

def verify_inputs(manifest):
 for name,expected in manifest['artifact_sha256'].items():
  relative=Path(name)
  require(not relative.is_absolute() and '..' not in relative.parts,'Érvénytelen csomagútvonal.')
  path=HERE/relative
  require(not path.is_symlink() and path.is_file(),'Hiányzó vagy linkelt csomagbemenet.')
  require(hashlib.sha256(path.read_bytes()).hexdigest()==expected,'Megváltozott csomagbemenet: '+name)

def compose_model(base,override=None,*,resolve=False):
 args=['docker','compose','-p','homecontrol','-f',str(base)]
 if override:args+=['-f',str(override)]
 args+=['--profile','ha-growatt','config','--format','json']
 if not resolve:args+=['--no-env-resolution','--no-interpolate']
 return json.loads(command(args))

def fresh_health(health,now):
 stamp=health.get('written_at');age=health.get('last_success_age_sec')
 require(type(stamp) in (int,float) and math.isfinite(stamp) and 0<=now-stamp<=15,'A worker health nem friss.')
 require(type(age) in (int,float) and math.isfinite(age) and 0<=age<=180,'Nincs friss sikeres pollciklus.')
 require(all(health.get(k) is True for k in ('live','ready','mqtt_connected','configured')),'A futó poller nem áll készen.')

def check(structure_only=False):
 m=json.loads((HERE/'release-manifest.json').read_text());verify_inputs(m)
 base=Path(m['compose_file'])
 require(hashlib.sha256(base.read_bytes()).hexdigest()==m['compose_sha256'],'Az éles Compose-fájl megváltozott; újra kell egyeztetni a kiadást.')
 container=json.loads(command(['docker','inspect',SERVICE]))[0]
 require(container['Id']==m['baseline_container_id'] and container['Image']==m['previous_image_id'],'A futó poller eltér a rögzített kiinduló állapottól.')
 require(container['State']['Status']=='running' and container['State'].get('Health',{}).get('Status')=='healthy','A futó poller nem egészséges.')
 raw=command(['docker','cp',SERVICE+':/app/ha_growatt_poller.py','-'])
 with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
  members=archive.getmembers();require(len(members)==1 and members[0].isreg() and members[0].size<131072,'Érvénytelen forrásmásolat.')
  require(hashlib.sha256(archive.extractfile(members[0]).read()).hexdigest()==m['previous_source_sha256'],'A konténerben módosult a poller forrása.')
 raw=command(['docker','cp',SERVICE+':/tmp/hc_worker_health.json','-'])
 with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
  members=archive.getmembers();require(len(members)==1 and members[0].isreg() and members[0].size<16384,'Érvénytelen health-adat.')
  fresh_health(json.loads(archive.extractfile(members[0]).read()),time.time())
 images={key:json.loads(command(['docker','image','inspect',m[key]]))[0] for key in ('previous_image_id','candidate_image_id')}
 image_pair(images['previous_image_id'],images['candidate_image_id'])
 before=compose_model(base)
 for file,key in [('candidate.compose.json','candidate_image_id'),('rollback.compose.json','previous_image_id')]:
  compose_pair(before,compose_model(base,HERE/file),m[key])
 report=dict(ok=True,scope='structure_only' if structure_only else 'full_preflight',protected_env_resolved=False,release_ready=False,production_changed=False)
 if not structure_only:
  full_before=compose_model(base,resolve=True)
  full_after=compose_model(base,HERE/'candidate.compose.json',resolve=True)
  compose_pair(full_before,full_after,m['candidate_image_id'])
  environment_matches(full_before,images['previous_image_id'],container)
  report.update(protected_env_resolved=True,release_ready=True)
 return report

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--structure-only',action='store_true');args=parser.parse_args()
 try:report=check(args.structure_only)
 except (CheckError,OSError,ValueError,KeyError,subprocess.TimeoutExpired,tarfile.TarError):
  print(json.dumps(dict(ok=False,release_ready=False,production_changed=False,error='Az előellenőrzés nem teljesült. Változatlan csomag és futó alapállapot, Docker-hozzáférés, teljes módban a védett Compose-bemenetekhez rootjog szükséges.'),ensure_ascii=False));return 2
 print(json.dumps(report));return 0
if __name__=='__main__':raise SystemExit(main())
