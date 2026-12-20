"""Encrypted recovery journals; restore is quarantine only, never executable queues."""
import argparse
import gzip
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
import runtime_configs as rc
import recovery_state_inventory as inv

COMPONENT='recovery-state'
SCHEMA='hc.recovery.journals.v1'
POLICY='quarantine-no-replay-v1'
MAX=24*1024*1024
SURFACES={k:v for k,v in inv.SURFACES.items() if k!='host_jobs'}
BINDING=('source_engine','installation_id','profile_sha256')


def require(value):
    if not value: raise ValueError('Recovery state contract rejected')


def snapshot(base):
    """FD-based reads, preserve absence, allow only validated empty lease files."""
    base=Path(base)
    fd=inv._directory(base,'backups');os.close(fd)
    surfaces={};payloads={};rows=[]
    for surface,(relative,kind) in SURFACES.items():
        summary=inv.collect_surface(base,relative,kind)
        many=kind in ('requests','jobs');path=PurePosixPath(relative)
        records=[]
        if not summary['absent']:
            fd=inv._directory(base,str(path) if many else str(path.parent))
            try:
                names=sorted(n for n in os.listdir(fd) if n.endswith('.json')) if many else [path.name]
                for name in names:
                    require(bool(re.fullmatch(r'[A-Za-z0-9_-]{1,128}\.json',name)))
                    raw=inv._read(fd,name);records.append((name,raw))
                    original=os.stat(name,dir_fd=fd,follow_symlinks=False)
                    payload='payload-%05d'%len(rows)
                    rows.append(dict(surface=surface,name=name,payload=payload,sha256=rc.sha(raw),bytes=len(raw),
                        original_metadata=dict(uid=original.st_uid,gid=original.st_gid,mode=stat.S_IMODE(original.st_mode))))
                    payloads[payload]=raw
            finally: os.close(fd)
        actual=inv.summarize(records,kind,observed=True,absent=summary['absent'])
        require(actual['content_set_sha256']==summary['content_set_sha256'])
        require(sum(len(x) for x in payloads.values())<=inv.MAX_TOTAL and len(rows)<=inv.MAX_ENTRIES)
        surfaces[surface]=dict(relative=relative,absent=summary['absent'],files=len(records),
            content_set_sha256=summary['content_set_sha256'],auxiliary_lock_files=summary.get('auxiliary_lock_files',0))
    # Detect a newly queued request or any cross-surface capture change; not an atomic snapshot claim.
    for surface,(relative,kind) in SURFACES.items():
        check=inv.collect_surface(base,relative,kind)
        require(check['absent']==surfaces[surface]['absent'] and check['content_set_sha256']==surfaces[surface]['content_set_sha256'])
    return surfaces,rows,payloads


def capture(base,archive_root,run=subprocess.run):
    base,archive_root=Path(base),Path(archive_root)
    binding=rc.verify_component(archive_root/'runtime-configs')
    surfaces,rows,payloads=snapshot(base)
    payload=dict(schema=SCHEMA,restore_policy=POLICY,cross_surface_atomic=False,
        captured_at=inv.datetime.now(inv.timezone.utc).isoformat(),surfaces=surfaces,files=rows,
        **{k:binding[k] for k in BINDING})
    plaintext=rc.tar_bytes([('manifest.json',rc.encoded(payload),{})]+[(name,raw,{}) for name,raw in payloads.items()])
    require(len(plaintext)<=MAX)
    recipient=rc.read(base/'secrets/age-recipient.txt')[0].decode().strip()
    require(bool(re.fullmatch(r'age1[0-9a-z]{58}',recipient)))
    directory=archive_root/COMPONENT
    parent=archive_root.stat();require(parent.st_uid==os.geteuid() and stat.S_IMODE(parent.st_mode)==0o700)
    directory.mkdir(mode=0o700)
    try:
        partial=directory/'.cipher.partial'
        with partial.open('xb') as stream:
            os.fchmod(stream.fileno(),0o600)
            run(['age','--encrypt','--recipient',recipient],input=plaintext,stdout=stream,stderr=subprocess.PIPE,check=True,timeout=60)
            stream.flush();os.fsync(stream.fileno())
        cipher=rc.read(partial,MAX)[0];require(cipher.startswith(b'age-encryption.org/v1'))
        partial.rename(directory/'journals.tar.gz.age')
        meta=dict(schema=SCHEMA,encrypted=True,restore_policy=POLICY,surfaces=6,files=len(rows),ciphertext_sha256=rc.sha(cipher),
            **{k:binding[k] for k in BINDING})
        rc.write(directory/'metadata.json',rc.encoded(meta))
    except BaseException:
        shutil.rmtree(directory);raise
    return dict(ok=True,encrypted=True,surfaces=6,files=len(rows),plaintext_staged=False,restore_policy=POLICY)


def verify_values(metadata,cipher):
    require(type(metadata)is dict and metadata.get('schema')==SCHEMA and metadata.get('encrypted')is True
        and metadata.get('restore_policy')==POLICY and metadata.get('surfaces')==6
        and type(metadata.get('files'))is int and 0<=metadata['files']<=inv.MAX_ENTRIES
        and metadata.get('ciphertext_sha256')==rc.sha(cipher) and cipher.startswith(b'age-encryption.org/v1'))
    require(all(type(metadata.get(k))is str and 0<len(metadata[k])<=128 for k in BINDING))
    return metadata


def verify_component(directory):
    directory=Path(directory)
    require({p.name for p in directory.iterdir()}=={'metadata.json','journals.tar.gz.age'})
    return verify_values(rc.decode(rc.read(directory/'metadata.json')[0]),rc.read(directory/'journals.tar.gz.age',MAX)[0])


def unpack(metadata,cipher,key,run=subprocess.run):
    verify_values(metadata,cipher)
    response=run(['age','--decrypt','--identity',str(key)],input=cipher,capture_output=True,check=True,timeout=60)
    with gzip.GzipFile(fileobj=io.BytesIO(response.stdout)) as compressed: raw=compressed.read(MAX+1)
    require(len(raw)<=MAX)
    members={}
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:') as archive:
        for member in archive:
            require(member.isfile() and member.name not in members and
                (member.name=='manifest.json' or re.fullmatch(r'payload-[0-9]{5}',member.name))
                and member.size<=(4*1024*1024 if member.name=='manifest.json' else inv.MAX_FILE))
            require(len(members)<=inv.MAX_ENTRIES)
            members[member.name]=archive.extractfile(member).read(member.size+1)
    payload=rc.decode(members.pop('manifest.json',b'{}'))
    require(payload.get('schema')==SCHEMA and payload.get('restore_policy')==POLICY and payload.get('cross_surface_atomic')is False)
    require(all(payload.get(k)==metadata[k] for k in BINDING))
    require(type(payload.get('surfaces'))is dict and set(payload['surfaces'])==set(SURFACES))
    rows=payload.get('files');require(type(rows)is list and len(rows)==metadata['files'])
    names=set();used=set();reconstructed={n:[] for n in SURFACES}
    for row in rows:
        require(type(row)is dict and row.get('surface') in SURFACES and type(row.get('name'))is str
            and re.fullmatch(r'[A-Za-z0-9_-]{1,128}\.json',row['name']))
        key_name=(row['surface'],row['name']);require(key_name not in names);names.add(key_name)
        require(row.get('payload') in members and row['payload'] not in used);used.add(row['payload'])
        raw=members[row['payload']];require(type(row.get('bytes'))is int and row['bytes']==len(raw) and row.get('sha256')==rc.sha(raw))
        relative,kind=SURFACES[row['surface']]
        if kind not in ('jobs','requests'):require(row['name']==PurePosixPath(relative).name)
        inv.inspect_state(inv.decode(raw),kind)
        original=row.get('original_metadata');require(type(original)is dict and set(original)=={'uid','gid','mode'}
            and all(type(v)is int and 0<=v<2**31 for v in original.values()) and original['mode']<=0o777)
        reconstructed[row['surface']].append((row['name'],raw))
    require(used==set(members) and sum(len(r) for r in members.values())<=inv.MAX_TOTAL)
    for name,(relative,kind) in SURFACES.items():
        value=payload['surfaces'][name]
        require(type(value)is dict and value.get('relative')==relative and type(value.get('absent'))is bool
            and type(value.get('files'))is int and value['files']==len(reconstructed[name])
            and type(value.get('auxiliary_lock_files'))is int and 0<=value['auxiliary_lock_files']<=inv.MAX_ENTRIES)
        require(not value['absent'] or not reconstructed[name])
        require(kind in ('jobs','requests') or value['files']==(0 if value['absent'] else 1))
        summary=inv.summarize(reconstructed[name],kind,observed=True,absent=value['absent'])
        require(summary['content_set_sha256']==value.get('content_set_sha256'))
    return payload,members


def stage_archive(archive_path,key,output,*,required=False,run=subprocess.run):
    checked=rc.verify_archive(archive_path)
    values={};profile=None
    # One streaming pass; no extraction and no seeking repeatedly through a large gzip.
    with tarfile.open(archive_path,'r|gz') as archive:
        roots=set();seen=set();declared=False
        for member in archive:
            p=PurePosixPath(member.name);require(not p.is_absolute() and '..' not in p.parts)
            roots.add(p.parts[0]);require(len(roots)==1)
            name=PurePosixPath(*p.parts[1:]).as_posix()
            if name=='backup_manifest.json':
                require(member.isfile() and member.size<=rc.MAX_FILE and name not in seen);seen.add(name)
                manifest=rc.decode(archive.extractfile(member).read(rc.MAX_FILE+1))
                declared=manifest.get('coverage',{}).get('include_recovery_state',False);require(type(declared)is bool)
            if name=='runtime-configs/metadata.json':
                require(profile is None and member.isfile() and member.size<=rc.MAX_FILE)
                profile=rc.decode(archive.extractfile(member).read(rc.MAX_FILE+1))
            if name.startswith(COMPONENT+'/') and not member.isdir():
                require(name in {COMPONENT+'/metadata.json',COMPONENT+'/journals.tar.gz.age'} and name not in values
                    and member.isfile() and member.size<=(rc.MAX_FILE if name.endswith('.json') else MAX))
                values[name]=archive.extractfile(member).read(member.size+1)
    if not declared:
        require(not required and not values)
        return dict(ok=True,available=False,legacy_archive=True)
    require(set(values)=={COMPONENT+'/metadata.json',COMPONENT+'/journals.tar.gz.age'})
    metadata=rc.decode(values[COMPONENT+'/metadata.json'])
    require(type(profile)is dict and all(profile.get(k)==metadata.get(k) for k in BINDING))
    payload,members=unpack(metadata,values[COMPONENT+'/journals.tar.gz.age'],key,run)
    output=Path(output).absolute()
    require(output!=rc.BASE and not output.is_relative_to(rc.BASE))
    # Refuse symlink ancestors, existing destinations and non-private staging parents.
    with rc.backup_restore.parent_fd(output) as (fd,name):
        parent=os.fstat(fd);require(parent.st_uid==os.geteuid() and stat.S_IMODE(parent.st_mode)==0o700)
        os.mkdir(name,0o700,dir_fd=fd)
    try:
        # Preserve evidence byte-for-byte; never create live requests/runs or coordinator paths.
        evidence=output/'evidence';evidence.mkdir(mode=0o700)
        for surface,description in payload['surfaces'].items():
            if not description['absent']:(evidence/surface).mkdir(mode=0o700)
        for row in payload['files']:rc.write(evidence/row['surface']/row['name'],members[row['payload']])
        rc.write(output/'manifest.json',rc.encoded(payload))
        receipt=dict(schema='hc.recovery.journals.quarantine.v1',archive_sha256=checked['sha256'],restore_policy=POLICY,
            surfaces=6,files=len(payload['files']),source_metadata=metadata,automatic_replay_allowed=False,
            live_paths_written=False,requires_reconciliation=True)
        rc.write(output/'receipt.json',rc.encoded(receipt))
    except BaseException:
        shutil.rmtree(output);raise
    return dict(ok=True,available=True,surfaces=6,files=len(payload['files']),archive_sha256=checked['sha256'],
        restore_policy=POLICY,automatic_replay_allowed=False,live_paths_written=False,quarantine=str(output))


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('capture');p.add_argument('archive_root',type=Path)
    p=sub.add_parser('verify-component');p.add_argument('directory',type=Path)
    p=sub.add_parser('stage-archive');p.add_argument('archive',type=Path);p.add_argument('--identity',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--require',action='store_true')
    args=parser.parse_args()
    try:
        if args.action=='capture':result=capture(Path(os.environ.get('HC_PROJECT_ROOT',str(rc.BASE))),args.archive_root)
        elif args.action=='verify-component':verify_component(args.directory);result=dict(ok=True)
        else:result=stage_archive(args.archive,args.identity,args.output,required=args.require)
        print(json.dumps(result))
    except Exception as error:
        print(json.dumps(dict(ok=False,error_type=type(error).__name__,reason='recovery_state_contract_failed')),file=sys.stderr)
        raise SystemExit(1)
if __name__=='__main__':main()
