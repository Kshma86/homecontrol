"""Encrypted mounted configuration component for the versioned backup/restore runtime."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'infra/backend'))
import backup_restore
from backup_protocol import verify_archive
from installation_profile import validate as validate_profile, fingerprint
from radiator_binding import validate as validate_binding
from runtime_files import BASE, DESTINATIONS, plan, relative

MAX_FILE=256*1024
MAX_BUNDLE=20*1024*1024
COMPONENT='runtime-configs'


def sha(data): return hashlib.sha256(data).hexdigest()


def decode(data):
    def unique(pairs):
        value={}
        for key,item in pairs:
            if key in value: raise ValueError('Duplicate metadata key')
            value[key]=item
        return value
    return json.loads(data,object_pairs_hook=unique)


def encoded(value): return (json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()


def read(path,limit=MAX_FILE):
    with backup_restore.parent_fd(path) as (fd,name):
        file_fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
        with os.fdopen(file_fd,'rb') as stream:
            before=os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size>limit: raise ValueError('Invalid bounded file')
            data=stream.read(limit+1)
            after=os.fstat(stream.fileno())
    if len(data)>limit or (before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_ino,after.st_size,after.st_mtime_ns):
        raise ValueError('File changed during capture')
    return data,dict(uid=before.st_uid,gid=before.st_gid,mode=stat.S_IMODE(before.st_mode)&0o777)


def write(path,data):
    with path.open('xb') as stream:
        os.fchmod(stream.fileno(),0o600)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def inventory(base,run=subprocess.run):
    names=[]
    expected=set()
    for path in (base/'infra/docker-compose.yml',base/'homeassistant/docker-compose.yml'):
        if not path.exists(): continue
        model=decode(read(path)[0])
        for key,service in model['services'].items():
            name=service.get('container_name',key)
            names.append(name)
            for mount in service.get('volumes',[]):
                if not isinstance(mount,dict): raise ValueError('Explicit JSON Compose mount model required')
                if mount.get('type')=='bind' and mount.get('target') in DESTINATIONS:
                    expected.add((name,mount['source'],mount['target'],not mount.get('read_only',False)))
    if not names or len(names)!=len(set(names)): raise ValueError('Explicit unique Compose services required')
    template='{"Name":{{json .Name}},"Id":{{json .Id}},"Image":{{json .Image}},"Mounts":{{json .Mounts}},"RestartCount":{{json .RestartCount}},"StartedAt":{{json .State.StartedAt}}}'
    response=run(['docker','inspect','--format',template,*names],check=True,capture_output=True,text=True,timeout=30)
    rows=[decode(line) for line in response.stdout.splitlines()]
    if {r['Name'].lstrip('/') for r in rows}!=set(names): raise ValueError('Incomplete runtime metadata')
    services=[dict(name=r['Name'].lstrip('/'),mounts=r['Mounts']) for r in rows]
    actual={(s['name'],m['Source'],m['Destination'],m['RW']) for s in services for m in s['mounts']
            if m['Type']=='bind' and m['Destination'] in DESTINATIONS}
    if expected!=actual: raise ValueError('Compose/runtime mounted configuration differs')
    for service in services:
        for mount in service['mounts']:
            if mount['Type']=='bind' and mount['Source'].startswith(str(BASE/'maintenance')+'/') and mount['Destination'] not in DESTINATIONS:
                raise ValueError('Unreviewed maintenance mount must not be silently skipped')
    engine=run(['docker','info','--format','{{.ID}}'],check=True,capture_output=True,text=True,timeout=20).stdout.strip()
    if not engine: raise ValueError('Source engine identity missing')
    return dict(schema='hc.host.state.inventory.v1',services=services,docker_id=engine),rows


def identity(files):
    profiles=[]
    for row,data in files:
        if any(c['destination']=='/etc/homecontrol/installation.json' for c in row['consumers']):
            profile=validate_profile(decode(data))
            if not profile['installation_id']: raise ValueError('Installation UUID required')
            profiles.append((profile['installation_id'],fingerprint(profile)))
    if not profiles or len(set(profiles))!=1: raise ValueError('Missing or mixed installation profiles')
    installation_id,profile_sha=profiles[0]
    for row,data in files:
        if any(c['destination']=='/etc/homecontrol/radiator.json' for c in row['consumers']):
            validate_binding(decode(data),installation_id=installation_id,profile_sha256=profile_sha)
    return dict(installation_id=installation_id,profile_sha256=profile_sha)


def tar_bytes(entries, *, checksums=False):
    output=io.BytesIO()
    with tarfile.open(fileobj=output,mode='w') as archive:
        if checksums:
            root=tarfile.TarInfo('restored-configs');root.type=tarfile.DIRTYPE;root.mode=0o700
            archive.addfile(root)
        sums=[]
        for name,data,metadata in entries:
            info=tarfile.TarInfo(('restored-configs/' if checksums else '')+name)
            info.size=len(data);info.mode=metadata.get('mode',0o600)
            info.uid=metadata.get('uid',0);info.gid=metadata.get('gid',0)
            archive.addfile(info,io.BytesIO(data))
            sums.append(sha(data)+'  ./'+name+'\n')
        if checksums:
            data=''.join(sums).encode()
            info=tarfile.TarInfo('restored-configs/SHA256SUMS.txt');info.size=len(data);info.mode=0o600
            archive.addfile(info,io.BytesIO(data))
    return gzip.compress(output.getvalue(),mtime=0)


def capture(base,archive_root,run=subprocess.run):
    base,archive_root=Path(base),Path(archive_root)
    before,guards=inventory(base,run)
    selected=plan(before)
    if not 1<=len(selected)<=64: raise ValueError('Expected 1–64 explicit mounted configuration files')
    files=[]
    for index,row in enumerate(selected):
        data,metadata=read(base/row['relative'])
        files.append((dict(row,payload=f'payload-{index:04d}',sha256=sha(data),bytes=len(data),original_metadata=metadata),data))
    binding=identity(files)
    recipient=read(base/'secrets/age-recipient.txt')[0].decode().strip()
    if not re.fullmatch(r'age1[0-9a-z]{58}',recipient): raise ValueError('One native age recipient required')
    for row,data in files:
        if read(base/row['relative'])[0]!=data: raise ValueError('Configuration changed during capture')
    after,after_guards=inventory(base,run)
    if before!=after or guards!=after_guards: raise ValueError('Runtime changed during capture')
    payload=dict(schema='hc.runtime.configs.payload.v1',files=[row for row,data in files],
                 source_engine=before['docker_id'],**binding)
    plaintext=tar_bytes([('manifest.json',encoded(payload),{})]+[(row['payload'],data,{}) for row,data in files])
    if len(plaintext)>MAX_BUNDLE: raise ValueError('Configuration bundle too large')
    component=archive_root/COMPONENT
    with backup_restore.parent_fd(component) as (fd,name):
        info=os.fstat(fd)
        if info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o700:
            raise ValueError('Private archive staging root required')
        os.mkdir(name,0o700,dir_fd=fd)
    try:
        partial=component/'.cipher.partial'
        with partial.open('xb') as stream:
            os.fchmod(stream.fileno(),0o600)
            run(['age','--encrypt','--recipient',recipient],input=plaintext,stdout=stream,stderr=subprocess.PIPE,check=True,timeout=60)
            stream.flush();os.fsync(stream.fileno())
        cipher=read(partial,MAX_BUNDLE)[0]
        if not cipher.startswith(b'age-encryption.org/v1'): raise ValueError('Invalid encrypted component')
        partial.rename(component/'configs.tar.gz.age')
        metadata=dict(schema='hc.runtime.configs.component.v1',encrypted=True,files=len(files),
                      ciphertext_sha256=sha(cipher),source_engine=before['docker_id'],**binding)
        write(component/'metadata.json',encoded(metadata))
    except BaseException:
        shutil.rmtree(component)
        raise
    return dict(ok=True,encrypted=True,files=len(files),plaintext_staged=False,**binding)


def verify_component(directory):
    directory=Path(directory)
    if {p.name for p in directory.iterdir()}!={'metadata.json','configs.tar.gz.age'}: raise ValueError('Component file set differs')
    metadata=decode(read(directory/'metadata.json')[0])
    cipher=read(directory/'configs.tar.gz.age',MAX_BUNDLE)[0]
    if (metadata.get('schema')!='hc.runtime.configs.component.v1' or metadata.get('encrypted') is not True
            or metadata.get('ciphertext_sha256')!=sha(cipher) or not 1<=metadata.get('files',0)<=64):
        raise ValueError('Encrypted component metadata differs')
    return metadata


def decrypt(metadata,cipher,key,run=subprocess.run,expected_installation_id=None):
    if (metadata.get('schema')!='hc.runtime.configs.component.v1' or metadata.get('encrypted') is not True
            or metadata.get('ciphertext_sha256')!=sha(cipher)):
        raise ValueError('Encrypted component checksum differs')
    response=run(['age','--decrypt','--identity',str(key)],input=cipher,capture_output=True,check=True,timeout=60)
    with gzip.GzipFile(fileobj=io.BytesIO(response.stdout)) as compressed: raw=compressed.read(MAX_BUNDLE+1)
    if len(raw)>MAX_BUNDLE: raise ValueError('Decrypted component too large')
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
        members={}
        for member in archive:
            if not member.isfile() or member.name in members or member.size>MAX_FILE:
                raise ValueError('Invalid inner archive member')
            members[member.name]=archive.extractfile(member).read(MAX_FILE+1)
    payload=decode(members.get('manifest.json',b'{}'))
    rows=payload.get('files',[])
    if payload.get('schema')!='hc.runtime.configs.payload.v1' or not 1<=len(rows)<=64:
        raise ValueError('Unknown decrypted configuration payload')
    files=[]
    names=set()
    for index,row in enumerate(rows):
        name=row['relative']
        if relative(str(BASE/name))!=name or name in names or row['payload']!=f'payload-{index:04d}':
            raise ValueError('Invalid configuration destination')
        names.add(name)
        data=members[row['payload']]
        owner=row['original_metadata']
        if (len(data)!=row['bytes'] or len(data)>MAX_FILE or sha(data)!=row['sha256']
                or set(owner)!={'uid','gid','mode'} or any(type(owner[k]) is not int or not 0<=owner[k]<2**31 for k in ('uid','gid'))
                or type(owner['mode']) is not int or not 0<=owner['mode']<=0o777):
            raise ValueError('Configuration content or ownership differs')
        if not row['consumers'] or any(c['destination'] not in DESTINATIONS for c in row['consumers']):
            raise ValueError('Unknown configuration consumer')
        files.append((row,data))
    if set(members)!={'manifest.json'}|{row['payload'] for row,data in files}:
        raise ValueError('Unexpected inner payload')
    if any(str(parent) in names for name in names for parent in PurePosixPath(name).parents):
        raise ValueError('Configuration path collision')
    binding=identity(files)
    for key_name in ('installation_id','profile_sha256','source_engine'):
        if metadata[key_name]!=payload[key_name]: raise ValueError('Inner/outer installation identity differs')
    if any(binding[k]!=metadata[k] for k in binding) or len(files)!=metadata['files']:
        raise ValueError('Installation binding differs')
    if expected_installation_id and binding['installation_id']!=expected_installation_id:
        raise ValueError('Unexpected installation identity')
    return files


def stage_archive(archive_path,key,output, *, required=False,run=subprocess.run,expected_installation_id=None):
    checked=verify_archive(archive_path)
    with tarfile.open(archive_path,'r:gz') as archive:
        index,_=backup_restore.archive_index(archive)
        manifest=decode(archive.extractfile(index['backup_manifest.json']).read(MAX_FILE+1))
        declared=manifest.get('coverage',{}).get('include_runtime_configs',False)
        if not declared:
            if required or any(n.startswith(COMPONENT+'/') for n in index): raise ValueError('Runtime configuration coverage missing')
            return dict(ok=True,available=False,legacy_archive=True)
        expected={COMPONENT+'/metadata.json',COMPONENT+'/configs.tar.gz.age'}
        if {n for n in index if n.startswith(COMPONENT+'/') and not index[n].isdir()}!=expected:
            raise ValueError('Runtime configuration component missing or changed')
        values={}
        for name in expected:
            member=index[name]
            limit=MAX_FILE if name.endswith('.json') else MAX_BUNDLE
            if not member.isfile() or member.size>limit: raise ValueError('Invalid encrypted component member')
            values[name]=archive.extractfile(member).read(limit+1)
    metadata=decode(values[COMPONENT+'/metadata.json'])
    files=decrypt(metadata,values[COMPONENT+'/configs.tar.gz.age'],key,run,expected_installation_id)
    output=Path(output).absolute()
    if output==BASE or output.is_relative_to(BASE): raise ValueError('Restore staging must be separate from the live project')
    with backup_restore.parent_fd(output) as (fd,name):
        info=os.fstat(fd)
        if info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o700: raise ValueError('Private staging parent required')
        os.mkdir(name,0o700,dir_fd=fd)
    try:
        normalized=tar_bytes([(row['relative'],data,row['original_metadata']) for row,data in files],checksums=True)
        write(output/'restore.tar.gz',normalized)
        plan_value=dict(schema='hc.runtime.configs.restore-plan.v1',archive_sha256=checked['sha256'],
                        normalized_sha256=sha(normalized),metadata=metadata,files=[row for row,data in files])
        data=encoded(plan_value)
        write(output/'plan.json',data)
        write(output/'PLAN_SHA256',(sha(data)+'\n').encode())
    except BaseException:
        shutil.rmtree(output)
        raise
    return dict(ok=True,available=True,encrypted=True,files=len(files),plan=str(output/'plan.json'),
                archive_sha256=checked['sha256'],**{k:metadata[k] for k in ('installation_id','profile_sha256')})


def checked_plan(path):
    path=Path(path)
    data=read(path)[0]
    if sha(data)!=read(path.parent/'PLAN_SHA256')[0].decode().strip(): raise ValueError('Restore plan changed')
    value=decode(data)
    if value.get('schema')!='hc.runtime.configs.restore-plan.v1' or sha(read(path.parent/'restore.tar.gz',MAX_BUNDLE)[0])!=value['normalized_sha256']:
        raise ValueError('Staged restore changed')
    return value


def check_target(path,run=subprocess.run):
    value=checked_plan(path)
    engine=run(['docker','info','--format','{{.ID}}'],capture_output=True,text=True,check=True,timeout=20).stdout.strip()
    active=run(['docker','ps','--quiet'],capture_output=True,text=True,check=True,timeout=20).stdout.strip()
    if not engine or engine==value['metadata']['source_engine'] or active:
        raise ValueError('Restore requires a distinct target engine with no running containers')
    return dict(ok=True,source_engine_rejected=True,target_engine=engine)


def apply_stage(path, *, target=BASE,run=subprocess.run):
    check_target(path,run)
    value=checked_plan(path)
    rows=value['files']
    selections=[row['relative'] for row in rows]
    owners={row['relative']:(row['original_metadata']['uid'],row['original_metadata']['gid']) for row in rows}
    result=backup_restore.restore(Path(path).parent/'restore.tar.gz',selections,'in_place','RESTORE',
        {'maintenance':Path(target)/'maintenance'},Path(path).parent/'journal',Path(path).parent/'locks',file_owners=owners)
    if not result['ok']: raise ValueError('Configuration restore incomplete; use its private recovery journal')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('capture');p.add_argument('archive_root',type=Path)
    p=sub.add_parser('verify-component');p.add_argument('directory',type=Path)
    p=sub.add_parser('stage-archive');p.add_argument('archive',type=Path);p.add_argument('--identity',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--require',action='store_true');p.add_argument('--expected-installation-id')
    for name in ('check-target','apply-stage'):
        p=sub.add_parser(name);p.add_argument('--plan',type=Path,required=True)
    args=parser.parse_args()
    if args.action=='capture': result=capture(Path(os.environ.get('HC_PROJECT_ROOT',BASE)),args.archive_root)
    elif args.action=='verify-component': result=verify_component(args.directory)
    elif args.action=='stage-archive': result=stage_archive(args.archive,args.identity,args.output,required=args.require,expected_installation_id=args.expected_installation_id)
    elif args.action=='check-target': result=check_target(args.plan)
    else: result=apply_stage(args.plan)
    print(json.dumps(result))


if __name__=='__main__':
    try: main()
    except Exception: raise SystemExit('Runtime configuration operation failed; no success recorded. Inspect private evidence without publishing secret values.')
