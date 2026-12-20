"""Encrypted named-volume configuration and an empty-persistence MQTT restore gate."""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile

sys.dont_write_bytecode=True
import runtime_configs as rc
import volume_files
import backup_restore as journal
from backup_protocol import atomic_json, verify_archive

COMPONENT='host-state'
POLICY='fresh-empty-v1'
MAX=8*1024*1024
BASE=Path('/srv/docker/homecontrol')
VOLUMES={'ai':('homecontrol-ai-server','homecontrol_ai_server_data','ai_server_data','config.json','AI_CONFIG_PATH'),
         'gree':('homecontrol-gree-climate','homecontrol_gree-climate-settings','gree-climate-settings','buzzer.json','GREE_BUZZER_SETTINGS_PATH')}


def local_run(args,**kwargs):
    # Mountpoint paths below are local filesystem paths, never remote-daemon paths.
    environment=kwargs.pop('env',None)
    environment=os.environ if environment is None else environment
    environment={key:value for key,value in environment.items() if not key.startswith('DOCKER_')}
    if args[0]=='docker':args=['docker','--host','unix:///var/run/docker.sock',*args[1:]]
    return subprocess.run(args,env=environment,**kwargs)


def require(value,message):
    if not value:raise ValueError(message)


def metadata(path):
    with journal.parent_fd(path) as (fd,name):
        value=os.stat(name,dir_fd=fd,follow_symlinks=False)
    require(stat.S_ISDIR(value.st_mode),'Real directory required')
    return dict(uid=value.st_uid,gid=value.st_gid,mode=stat.S_IMODE(value.st_mode))


def valid_metadata(value):
    require(type(value) is dict and set(value)=={'uid','gid','mode'}
            and all(type(v) is int and 0<=v<2**31 for v in value.values())
            and value['mode']<=0o777,'Invalid owner or mode')
    return value


def info(run):
    raw=run(['docker','info','--format','{"ID":{{json .ID}},"DockerRootDir":{{json .DockerRootDir}}}'],
            capture_output=True,text=True,check=True,timeout=20).stdout
    value=rc.decode(raw)
    require(value.get('ID') and Path(value['DockerRootDir']).is_absolute(),'Missing local Docker identity/root')
    require('..' not in Path(value['DockerRootDir']).parts,'Unsafe Docker root')
    return value


def volume_info(name,run):
    raw=run(['docker','volume','inspect','--format','{"Name":{{json .Name}},"Driver":{{json .Driver}},"Mountpoint":{{json .Mountpoint}}}',name],
            capture_output=True,text=True,check=True,timeout=20).stdout
    return rc.decode(raw)


def expected_root(engine,name):return Path(engine['DockerRootDir'])/'volumes'/name/'_data'


def source_inventory(base,run):
    model=rc.decode(rc.read(base/'infra/docker-compose.yml')[0])['services']
    model={s.get('container_name',key):s for key,s in model.items()}
    names=[v[0] for v in VOLUMES.values()]+['homecontrol-mqtt']
    require(set(names)<=set(model),'Missing required host-state services')
    template='{"Name":{{json .Name}},"Id":{{json .Id}},"Image":{{json .Image}},"Mounts":{{json .Mounts}},"RestartCount":{{json .RestartCount}},"StartedAt":{{json .State.StartedAt}},"ConfigEnv":{{json .Config.Env}}}'
    rows=[rc.decode(line) for line in run(['docker','inspect','--format',template,*names],capture_output=True,text=True,check=True,timeout=30).stdout.splitlines()]
    require({r['Name'].lstrip('/') for r in rows}==set(names),'Incomplete host-state runtime')
    engine=info(run);roots={};guards=[]
    for role,(name,volume,short,filename,variable) in VOLUMES.items():
        row=next(r for r in rows if r['Name'].lstrip('/')==name)
        selected=[m for m in model[name].get('volumes',[]) if m.get('target')=='/data']
        require(len(selected)==1 and selected[0].get('type')=='volume'
                and selected[0].get('source') in (short,volume),'Compose volume differs')
        mounts=[m for m in row['Mounts'] if m['Destination']=='/data']
        root=expected_root(engine,volume)
        require(len(mounts)==1 and mounts[0]['Type']=='volume' and mounts[0]['Name']==volume
                and mounts[0]['Source']==str(root) and mounts[0]['RW'] is True,'Runtime volume differs')
        selected_env=[value.split('=',1)[1] for value in row.get('ConfigEnv',[]) or [] if value.startswith(variable+'=')]
        require(not selected_env or selected_env==['/data/'+filename],'Unknown configuration path override')
        v=volume_info(volume,run)
        require(v==dict(Name=volume,Driver='local',Mountpoint=str(root)),'Local volume path/driver differs')
        roots[role]=root
    mqtt=next(r for r in rows if r['Name'].lstrip('/')=='homecontrol-mqtt')
    mounts=[m for m in mqtt['Mounts'] if m['Destination']=='/mosquitto/data']
    selected=[m for m in model['homecontrol-mqtt'].get('volumes',[]) if m.get('target')=='/mosquitto/data']
    require(len(mounts)==len(selected)==1 and mounts[0]['Type']=='bind'
            and mounts[0]['Source']==str(BASE/'infra/mqtt/data') and mounts[0]['RW'] is True
            and selected[0].get('source')==mounts[0]['Source'],'MQTT data mount differs')
    for row in rows:
        # All other environment values are discarded; none enter a manifest/log.
        guards.append({key:value for key,value in row.items() if key!='ConfigEnv'})
    return engine,roots,sorted(guards,key=lambda r:r['Name'])


def capture(base,archive_root,run=local_run):
    base,archive_root=Path(base),Path(archive_root)
    binding=rc.verify_component(archive_root/'runtime-configs')
    engine,roots,guards=source_inventory(base,run)
    require(binding['source_engine']==engine['ID'],'Mixed source engine')
    records={}
    for role,root in roots.items():
        filename=VOLUMES[role][3]
        require({p.name for p in root.iterdir()}<={filename,volume_files.TEMP[role]},'Unknown named-volume entry')
        require(all(p.is_file() and not p.is_symlink() for p in root.iterdir()),'Volume link/special entry rejected')
        record=dict(present=False,volume=VOLUMES[role][1],directory=valid_metadata(metadata(root)))
        if (root/filename).exists():
            data,owner=volume_files.read_atomic(root,filename)
            valid_metadata(owner)
            if role=='gree':require(type(rc.decode(data).get('buzzer')) is bool,'Invalid buzzer preference')
            require(volume_files.read_atomic(root,filename)[0]==data,'Volume configuration drift')
            record.update(present=True,name=filename,payload=base64.b64encode(data).decode(),sha256=rc.sha(data),metadata=owner)
        records[role]=record
    mqtt=valid_metadata(metadata(base/'infra/mqtt/data'))
    after,after_roots,after_guards=source_inventory(base,run)
    require((engine,roots,guards)==(after,after_roots,after_guards),'Host runtime drift')
    header=dict(source_engine=engine['ID'],installation_id=binding['installation_id'],profile_sha256=binding['profile_sha256'],mqtt_policy=POLICY)
    raw=rc.encoded(dict(schema='hc.host.state.payload.v1',files=records,mqtt_directory=mqtt,**header))
    require(len(raw)<=MAX,'Host-state payload oversized')
    recipient=rc.read(base/'secrets/age-recipient.txt')[0].decode().strip()
    require(re.fullmatch(r'age1[0-9a-z]{58}',recipient),'One native age recipient required')
    component=archive_root/COMPONENT
    require(metadata(archive_root)==dict(uid=os.geteuid(),gid=archive_root.stat().st_gid,mode=0o700),'Private capture root required')
    component.mkdir(mode=0o700)
    try:
        cipher=run(['age','--encrypt','--recipient',recipient],input=raw,capture_output=True,check=True,timeout=60).stdout
        require(len(cipher)<=MAX and cipher.startswith(b'age-encryption.org/v1'),'Invalid host-state encryption result')
        rc.write(component/'configs.json.age',cipher)
        rc.write(component/'metadata.json',rc.encoded(dict(schema='hc.host.state.component.v1',ciphertext_sha256=rc.sha(cipher),
                  encrypted=True,files=sum(v['present'] for v in records.values()),**header)))
    except BaseException:
        shutil.rmtree(component);raise
    return dict(ok=True,files=sum(v['present'] for v in records.values()),encrypted=True,mqtt_policy=POLICY,plaintext_staged=False)


def verify_component(directory):
    directory=Path(directory)
    require({p.name for p in directory.iterdir()}=={'metadata.json','configs.json.age'},'Host-state component file set differs')
    value=rc.decode(rc.read(directory/'metadata.json')[0]);cipher=rc.read(directory/'configs.json.age',MAX)[0]
    require(value.get('schema')=='hc.host.state.component.v1' and value.get('encrypted') is True
            and type(value.get('files')) is int and 0<=value['files']<=2
            and value.get('mqtt_policy')==POLICY and value.get('source_engine')
            and value.get('ciphertext_sha256')==rc.sha(cipher),'Host-state component differs')
    return value


def validate_payload(value,outer):
    require(value.get('schema')=='hc.host.state.payload.v1','Unknown host-state payload')
    for field in ('source_engine','installation_id','profile_sha256','mqtt_policy'):
        require(value.get(field)==outer.get(field),'Mixed host-state identity/policy')
    require(value['mqtt_policy']==POLICY and set(value['files'])==set(VOLUMES),'Unknown host-state file set')
    entries=[]
    for role,row in value['files'].items():
        require(type(row.get('present')) is bool and row.get('volume')==VOLUMES[role][1],'Unknown volume binding')
        valid_metadata(row['directory'])
        if not row['present']:continue
        require(row.get('name')==VOLUMES[role][3],'Unknown volume filename')
        data=base64.b64decode(row['payload'],validate=True)
        require(len(data)<=volume_files.MAX and rc.sha(data)==row['sha256'] and type(rc.decode(data)) is dict,'Volume payload differs')
        if role=='gree':require(type(rc.decode(data).get('buzzer')) is bool,'Invalid restored preference')
        owner=valid_metadata(row['metadata'])
        entries.append((role+'/'+row['name'],data,owner))
    valid_metadata(value['mqtt_directory'])
    require(len(entries)==outer['files'],'Host-state file count differs')
    return entries


def stage_archive(archive,key,output,*,required=False,run=local_run):
    checked=verify_archive(archive)
    with tarfile.open(archive,'r:gz') as source:
        index,_=journal.archive_index(source)
        coverage=rc.decode(source.extractfile(index['backup_manifest.json']).read())['coverage']
        present=any(name.startswith(COMPONENT+'/') for name in index)
        if not coverage.get('include_host_state'):
            require(not present,'Undeclared host-state component')
            require(not required,'Host-state component required for full apply')
            return dict(ok=True,available=False)
        names={COMPONENT+'/metadata.json',COMPONENT+'/configs.json.age'}
        require({name for name in index if name.startswith(COMPONENT+'/') and not index[name].isdir()}==names,'Missing/extra host-state members')
        require(not any(name=='infra/mqtt/data' or name.startswith('infra/mqtt/data/') for name in index),'Raw MQTT state cannot accompany fresh policy')
        values={}
        for name in names:
            member=index[name]
            require(member.isfile() and member.size<=MAX,'Invalid host-state archive member')
            values[name]=source.extractfile(member).read(MAX+1)
        outer=rc.decode(values[COMPONENT+'/metadata.json']);cipher=values[COMPONENT+'/configs.json.age']
        require(outer.get('schema')=='hc.host.state.component.v1' and outer.get('encrypted') is True
                and rc.sha(cipher)==outer['ciphertext_sha256'],'Host-state ciphertext differs')
        # The profile component from the same selected archive binds this state.
        member=index['runtime-configs/metadata.json']
        require(member.isfile() and member.size<=rc.MAX_FILE,'Invalid profile component metadata')
        profile=rc.decode(source.extractfile(member).read(rc.MAX_FILE+1))
        require(profile.get('schema')=='hc.runtime.configs.component.v1' and profile.get('encrypted') is True,'Unknown profile component')
        require(all(profile.get(f)==outer.get(f) for f in ('source_engine','installation_id','profile_sha256')),'Mixed configuration components')
    raw=run(['age','--decrypt','--identity',str(key)],input=cipher,capture_output=True,check=True,timeout=60).stdout
    require(len(raw)<=MAX,'Host-state plaintext oversized')
    value=rc.decode(raw);entries=validate_payload(value,outer)
    output=Path(output).absolute()
    require(output!=BASE and not output.is_relative_to(BASE),'Staging must be outside the live project')
    with journal.parent_fd(output) as (fd,name):
        p=os.fstat(fd);require(p.st_uid==os.geteuid() and stat.S_IMODE(p.st_mode)==0o700,'Private staging parent required')
        os.mkdir(name,0o700,dir_fd=fd)
    try:
        normalized=rc.tar_bytes(entries,checksums=True)
        rc.write(output/'restore.tar.gz',normalized)
        rows={role:{k:v for k,v in row.items() if k!='payload'} for role,row in value['files'].items()}
        plan=dict(schema='hc.host.state.restore-plan.v1',archive_sha256=checked['sha256'],normalized_sha256=rc.sha(normalized),
                  metadata=outer,files=rows,mqtt_directory=value['mqtt_directory'])
        raw=rc.encoded(plan);rc.write(output/'plan.json',raw);rc.write(output/'PLAN_SHA256',(rc.sha(raw)+'\n').encode())
    except BaseException:
        shutil.rmtree(output);raise
    return dict(ok=True,available=True,files=len(entries),mqtt_policy=POLICY,plan=str(output/'plan.json'))


def checked_plan(path):
    path=Path(path);raw=rc.read(path)[0]
    require(rc.sha(raw)==rc.read(path.parent/'PLAN_SHA256')[0].decode().strip(),'Host-state plan changed')
    value=rc.decode(raw)
    require(value.get('schema')=='hc.host.state.restore-plan.v1' and value['metadata'].get('mqtt_policy')==POLICY
            and value['metadata'].get('source_engine') and set(value['files'])==set(VOLUMES)
            and rc.sha(rc.read(path.parent/'restore.tar.gz',MAX)[0])==value['normalized_sha256'],'Invalid host-state plan')
    for role,row in value['files'].items():
        require(type(row.get('present')) is bool and row.get('volume')==VOLUMES[role][1],'Volume plan binding differs')
        valid_metadata(row['directory'])
        if row['present']:
            require(row.get('name')==VOLUMES[role][3],'Volume plan filename differs');valid_metadata(row['metadata'])
    valid_metadata(value['mqtt_directory'])
    return value


def empty(path):
    path=Path(path)
    require(all(not p.is_symlink() for p in (path,*path.parents)),'Linked target rejected')
    if path.exists():
        metadata(path);require(not any(path.iterdir()),'Target state directory is not empty')


def check_target(path,run=local_run,*,target=BASE,require_empty=True):
    value=checked_plan(path);engine=info(run)
    active=run(['docker','ps','--quiet'],capture_output=True,text=True,check=True,timeout=20).stdout.strip()
    require(engine['ID']!=value['metadata']['source_engine'] and not active,'Distinct engine with no running containers required')
    known=run(['docker','volume','ls','--format','{{.Name}}'],capture_output=True,text=True,check=True,timeout=20).stdout.splitlines()
    roots={}
    for role,(_,name,*_) in VOLUMES.items():
        root=expected_root(engine,name)
        if name in known:require(volume_info(name,run)==dict(Name=name,Driver='local',Mountpoint=str(root)),'Target local volume differs')
        elif root.exists():raise ValueError('Unregistered target volume directory')
        if require_empty:empty(root)
        roots[role]=root
    roots['mqtt']=Path(target)/'infra/mqtt/data'
    if require_empty:empty(roots['mqtt'])
    return dict(ok=True,engine=engine,roots={role:str(root) for role,root in roots.items()},existing=known,mqtt_policy=POLICY)


def set_metadata(path,value):
    with journal.parent_fd(path) as (fd,name):
        directory=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
        try:
            if os.geteuid()==0:os.fchown(directory,value['uid'],value['gid'])
            else:require((value['uid'],value['gid'])==(os.geteuid(),os.getegid()),'Different directory owner requires root')
            os.fchmod(directory,value['mode']);os.fsync(directory)
        finally:os.close(directory)


def apply_stage(path,run=local_run,*,target=BASE):
    check_target(path,run,target=target)
    with journal.restore_lock(Path(target)/'backups/host-state-locks'):
        return _apply_stage(path,run,target=target)


def _apply_stage(path,run=local_run,*,target=BASE):
    path=Path(path);value=checked_plan(path);check=check_target(path,run,target=target)
    ledger_path=path.parent/'resources.json'
    require(not ledger_path.exists(),'This stage already has a transaction; recover or use a fresh stage')
    for row in value['files'].values():
        for meta in (row['directory'],row.get('metadata',row['directory'])):
            require(os.geteuid()==0 or (meta['uid'],meta['gid'])==(os.geteuid(),os.getegid()),'Different ownership requires root')
    roots={role:Path(root) for role,root in check['roots'].items()}
    ledger=dict(schema='hc.host.state.resources.v1',state='prepared',engine=check['engine'],roots=check['roots'],
                before={role:metadata(root) if root.exists() else None for role,root in roots.items()})
    atomic_json(ledger_path,ledger,0o600)
    for role,(_,name,*_) in VOLUMES.items():
        if name not in check['existing']:
            run(['docker','volume','create','--driver','local','--label','org.homecontrol.restore=host-state',name],capture_output=True,text=True,check=True,timeout=20)
            require(volume_info(name,run)==dict(Name=name,Driver='local',Mountpoint=str(roots[role])),'Created volume differs')
        empty(roots[role]);ledger['before'][role]=metadata(roots[role]);atomic_json(ledger_path,ledger,0o600)
    # Check again after creation and before file/directory changes.
    again=check_target(path,run,target=target)
    require(again['engine']==check['engine'] and again['roots']==check['roots'],'Target identity changed')
    selected=[role+'/'+row['name'] for role,row in value['files'].items() if row['present']]
    result=dict(ok=True,run_id=None)
    if selected:
        owners={role+'/'+row['name']:(row['metadata']['uid'],row['metadata']['gid']) for role,row in value['files'].items() if row['present']}
        result=journal.restore(path.parent/'restore.tar.gz',selected,'in_place','RESTORE',
            {role:roots[role] for role in VOLUMES},path.parent/'file-journal',path.parent/'locks',file_owners=owners)
        ledger['file_run_id']=result['run_id'];atomic_json(ledger_path,ledger,0o600)
        require(result['ok'],'Partial file restore; use recover-stage')
    for role,row in value['files'].items():set_metadata(roots[role],row['directory'])
    roots['mqtt'].mkdir(parents=True,exist_ok=True);empty(roots['mqtt']);set_metadata(roots['mqtt'],value['mqtt_directory'])
    ledger['state']='completed';atomic_json(ledger_path,ledger,0o600)
    return dict(ok=True,files=len(selected),mqtt_empty=True,resource_journal=str(ledger_path),file_run_id=result['run_id'],runtime_started=False)


def recover_stage(path,run=local_run,*,target=BASE):
    check_target(path,run,target=target,require_empty=False)
    with journal.restore_lock(Path(target)/'backups/host-state-locks'):
        return _recover_stage(path,run,target=target)


def _recover_stage(path,run=local_run,*,target=BASE):
    path=Path(path);check=check_target(path,run,target=target,require_empty=False)
    ledger_path=path.parent/'resources.json';ledger=rc.decode(rc.read(ledger_path)[0])
    require(ledger.get('schema')=='hc.host.state.resources.v1' and ledger['engine']==check['engine']
            and ledger['roots']==check['roots'],'Recovery target differs')
    if ledger['state']=='rolled_back':return dict(ok=True,state='rolled_back',idempotent=True)
    roots={role:Path(root) for role,root in check['roots'].items()}
    runs=list((path.parent/'file-journal').glob('*/journal.json'))
    require(len(runs)<=1,'Ambiguous file recovery journal')
    if runs:
        result=journal.recover(runs[0].parent.name,path.parent/'file-journal',
            {role:roots[role] for role in VOLUMES},path.parent/'locks','ROLLBACK')
        require(result['ok'],'File rollback incomplete')
    for role,root in roots.items():
        if ledger['before'][role] is None:
            if role=='mqtt' and root.exists():empty(root);root.rmdir()
        elif root.exists():set_metadata(root,valid_metadata(ledger['before'][role]))
    ledger['state']='rolled_back';atomic_json(ledger_path,ledger,0o600)
    return dict(ok=True,state='rolled_back',empty_named_volume_scaffolding_retained=True,runtime_started=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('capture');p.add_argument('archive_root',type=Path)
    p=sub.add_parser('verify-component');p.add_argument('directory',type=Path)
    p=sub.add_parser('stage-archive');p.add_argument('archive',type=Path);p.add_argument('--identity',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--require',action='store_true')
    for name in ('check-target','apply-stage','recover-stage'):
        p=sub.add_parser(name);p.add_argument('--plan',type=Path,required=True)
    args=parser.parse_args()
    if args.action=='capture':result=capture(Path(os.environ.get('HC_PROJECT_ROOT',BASE)),args.archive_root)
    elif args.action=='verify-component':result=verify_component(args.directory)
    elif args.action=='stage-archive':result=stage_archive(args.archive,args.identity,args.output,required=args.require)
    elif args.action=='check-target':result=check_target(args.plan)
    else:
        require(os.geteuid()==0,'Canonical volume apply/recovery requires root')
        result=apply_stage(args.plan) if args.action=='apply-stage' else recover_stage(args.plan)
    print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit('Host-state operation failed; inspect private journals without publishing secrets.')
