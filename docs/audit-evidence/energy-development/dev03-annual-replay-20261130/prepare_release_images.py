"""Prepare narrow production-compatible image overlays; no live changes."""
import hashlib,json,shutil,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent;SOURCE=Path('/tmp/hc-energy-annual-replay-20261130')
baseline=json.loads((HERE/'runtime-baseline.json').read_text());wheel=HERE/'pip-26.2.2-py3-none-any.whl'
assert hashlib.sha256(wheel.read_bytes()).hexdigest()=='fd7f4dfa8190e014013b9f08f3e973f4e4c26ffd179a204895533a7254813a70'
manifest={'schema':'hc.energy.runtime-overlay.v1','production_changed':False,'feature_activation_included':False,'roles':{}}
for role,row in baseline['roles'].items():
 prefix='infra/backend/' if role=='backend' else 'apps/hc_ingest/'
 excluded={'backup_restore.py','router_backup.py'} if role=='backend' else set()
 selected=[n for n in row['changed_or_added'] if n not in excluded and not n.startswith('test_')]
 assert len(selected)==(13 if role=='backend' else 5)
 # The two declared source differences are solely the Energy additions reviewed
 # in retained diffs; unrelated backup helpers stay at the deployed versions.
 assert set(row['unexpected_source_drift'])-excluded==({'energy_history_service.py'} if role=='backend' else {'mqtt_ingest_multi.py'})
 context=Path('/tmp/hc-site-release-'+role+'-context-20261130');context.mkdir()
 for n in selected:shutil.copyfile(SOURCE/prefix/n,context/n)
 shutil.copyfile(SOURCE/prefix/'requirements.lock',context/'requirements.lock');shutil.copyfile(wheel,context/wheel.name)
 config=json.loads(subprocess.check_output(['docker','image','inspect','--format','{"user":{{json .Config.User}},"cmd":{{json .Config.Cmd}},"entrypoint":{{json .Config.Entrypoint}},"working_dir":{{json .Config.WorkingDir}},"healthcheck":{{json .Config.Healthcheck}}}',row['image']],text=True))
 lines=['FROM '+row['image']]
 switch=config['user'] not in ('','0','0:0','root')
 if switch:lines+=['USER root']
 lines+=['COPY '+(' '.join(selected+['requirements.lock']))+' /app/','COPY '+wheel.name+' /tmp/'+wheel.name,'RUN python -m pip install --no-index --no-deps --force-reinstall --root-user-action=ignore /tmp/'+wheel.name,"RUN python -c \"from pathlib import Path; Path('/tmp/"+wheel.name+"').unlink()\""]
 if switch:lines+=['USER '+config['user']]
 dockerfile='\n'.join(lines)+'\n';(context/'Dockerfile').write_text(dockerfile);(HERE/('Dockerfile.release-'+role)).write_text(dockerfile)
 expected=dict(row['baseline_runtime_files']);expected.update({n:row['candidate_files'][n] for n in selected});expected['requirements.lock']=hashlib.sha256((context/'requirements.lock').read_bytes()).hexdigest()
 manifest['roles'][role]={'base_image':row['image'],'context':str(context),'expected_config':config,'overlay_files':{n:expected[n] for n in selected},'all_expected_public_runtime_files':expected,'unrelated_runtime_files_retained':{n:row['baseline_runtime_files'][n] for n in excluded},'requirements_lock_sha256':expected['requirements.lock']}
(HERE/'release-image-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps({r:list(v['overlay_files']) for r,v in manifest['roles'].items()}))
