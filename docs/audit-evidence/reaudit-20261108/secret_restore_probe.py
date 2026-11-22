import io,json,os,subprocess,tarfile,tempfile,sys,stat
from pathlib import Path
sys.path.insert(0,'/src/infra/backend');sys.path.insert(0,'/src/scripts')
from restore_archive import secrets
results=[]
with tempfile.TemporaryDirectory() as td:
 root=Path(td); bindir=root/'bin';bindir.mkdir()
 age=bindir/'age';age.write_text('#!/usr/bin/env python3\nimport os,sys\nsys.stdout.buffer.write(open(os.environ["FIXTURE_TAR"],"rb").read())\n');age.chmod(0o755)
 for case,entries in [('outside_allowlist',[('SECRETS_BUNDLE_CONTENTS.txt',b'fixture\n'),('outside-component/probe.txt',b'fixture')]),('partial_late_rejection',[('SECRETS_BUNDLE_CONTENTS.txt',b'fixture\n'),('srv/docker/homecontrol/infra/.env',b'SYNTHETIC=1\n'),('../escape.txt',b'fixture')]),('file_mode',[('SECRETS_BUNDLE_CONTENTS.txt',b'fixture\n'),('srv/docker/homecontrol/infra/.env',b'SYNTHETIC=1\n')])]:
  base=root/case; (base/'secrets').mkdir(parents=True);(base/'infra/ssh').mkdir(parents=True)
  (base/'secrets/homecontrol-secrets-latest.tar.gz.age').write_text('fixture only')
  (base/'infra/ssh/homecontrol-secrets-age-key.txt').write_text('fixture only')
  archive=base/'fixture.tar.gz'
  with tarfile.open(archive,'w:gz') as tar:
   for name,value in entries:
    info=tarfile.TarInfo(name);info.size=len(value);info.mode=0o644;tar.addfile(info,io.BytesIO(value))
  env={**os.environ,'BASE':str(base),'PATH':str(bindir)+':'+os.environ['PATH'],'FIXTURE_TAR':str(archive)}
  p=subprocess.run(['bash','/src/scripts/restore_secrets_bundle.sh'],env=env,capture_output=True,text=True)
  files=list((base/'restore_staging').rglob('.env')); outsiders=list((base/'restore_staging').rglob('probe.txt'))
  strict=base/'strict';strict.mkdir();strict_error=None
  try:secrets(archive,strict)
  except ValueError as e:strict_error=str(e)
  strictfile=strict/'srv/docker/homecontrol/infra/.env'
  row={'case':case,'legacy_returncode':p.returncode,'legacy_env_written':bool(files),'legacy_outside_allowlist_written':bool(outsiders),'legacy_mode':oct(stat.S_IMODE(files[0].stat().st_mode)) if files else None,'strict_error':strict_error,'strict_env_written':strictfile.exists(),'strict_mode':oct(stat.S_IMODE(strictfile.stat().st_mode)) if strictfile.exists() else None}
  results.append(row)
print(json.dumps({'synthetic_only':True,'age_is_fixture_passthrough':True,'tests_age_crypto':False,'mode':'staging only','results':results},indent=2))
