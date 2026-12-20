"""Bounded atomic JSON reads used by the versioned host-state backup component."""
import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import shutil
import tempfile

FILES={'ai':'config.json','gree':'buzzer.json'}
TEMP={'ai':'config.json.tmp','gree':'buzzer.tmp'}
MAX=1024*1024


def require(value,message):
    if not value:raise ValueError(message)


def sha(data):return hashlib.sha256(data).hexdigest()


def read_atomic(directory,name):
    path=Path(directory)/name
    require(all(not p.is_symlink() for p in (path,*path.parents)),'Symlink source rejected')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        require(stat.S_ISREG(before.st_mode) and before.st_nlink==1,'Regular single-link file required')
        data=stream.read(MAX+1)
        after=os.fstat(stream.fileno())
    require(len(data)<=MAX,'Configuration oversized')
    require((before.st_ino,before.st_size,before.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns)
            and os.path.samestat(before,path.lstat()),'Configuration changed during read')
    value=json.loads(data)
    require(type(value) is dict,'Configuration must be a JSON object')
    return data,dict(uid=before.st_uid,gid=before.st_gid,mode=stat.S_IMODE(before.st_mode))


def capture(roots,recipient,output,source_engine):
    require(set(roots)==set(FILES),'Exact two volume roots required')
    require(source_engine,'Source engine required')
    records={}
    for role,filename in FILES.items():
        root=Path(roots[role])
        require(not root.is_symlink() and root.is_dir(),'Volume root invalid')
        require({p.name for p in root.iterdir()}<={filename,TEMP[role]},'Unknown volume entry requires review')
        require(all(p.is_file() and not p.is_symlink() for p in root.iterdir()),'Volume links or special entries rejected')
        if not (root/filename).exists():
            records[role]=dict(present=False);continue
        data,meta=read_atomic(root,filename)
        if role=='gree':require(type(json.loads(data).get('buzzer')) is bool,'Invalid buzzer preference')
        again,_=read_atomic(root,filename)
        require(data==again,'Configuration drifted during capture')
        records[role]=dict(present=True,name=filename,payload=base64.b64encode(data).decode(),sha256=sha(data),metadata=meta)
    raw=json.dumps(dict(schema='hc.volume.configs.v1',source_engine=source_engine,files=records),sort_keys=True).encode()
    cipher=subprocess.run(['age','-r',recipient],input=raw,capture_output=True,check=True,timeout=15).stdout
    output=Path(output)
    require(all(not p.is_symlink() for p in (output,*output.parents)),'Symlink output rejected')
    require(not output.exists() and not output.is_symlink(),'Output already exists')
    parent=output.parent.stat()
    require(parent.st_uid==os.geteuid() and stat.S_IMODE(parent.st_mode)==0o700,'Private output parent required')
    fd,name=tempfile.mkstemp(prefix='.volume-cipher-',dir=output.parent)
    temporary=Path(name)
    try:
        with os.fdopen(fd,'wb') as stream:
            os.fchmod(stream.fileno(),0o600);stream.write(cipher);stream.flush();os.fsync(stream.fileno())
        require(not output.exists(),'Cipher destination appeared')
        os.rename(temporary,output)
    finally:temporary.unlink(missing_ok=True)
    return dict(ok=True,files=sum(v['present'] for v in records.values()),cipher_sha256=sha(cipher),
                consistency='Each independent atomic JSON file; no cross-service transaction',plaintext_staged=False)


def stage(cipher,identity,output,expected_source):
    cipher=Path(cipher).read_bytes()
    require(len(cipher)<=4*MAX,'Encrypted configuration oversized')
    raw=subprocess.run(['age','-d','-i',str(identity)],input=cipher,capture_output=True,check=True,timeout=15).stdout
    require(len(raw)<=4*MAX,'Decrypted configuration oversized')
    value=json.loads(raw)
    require(value.get('schema')=='hc.volume.configs.v1' and value.get('source_engine')==expected_source,'Mixed volume snapshot')
    require(set(value['files'])==set(FILES),'Volume file set differs')
    checked={}
    for role,row in value['files'].items():
        require(type(row.get('present')) is bool,'Invalid presence marker')
        if not row['present']:continue
        require(row['name']==FILES[role],'Unexpected configuration path')
        data=base64.b64decode(row['payload'],validate=True)
        require(len(data)<=MAX and sha(data)==row['sha256'] and type(json.loads(data)) is dict,'Payload differs')
        if role=='gree':require(type(json.loads(data).get('buzzer')) is bool,'Invalid restored buzzer')
        require(set(row['metadata'])=={'uid','gid','mode'} and all(type(v) is int and v>=0 for v in row['metadata'].values())
                and row['metadata']['mode']<=0o777 and max(row['metadata']['uid'],row['metadata']['gid'])<2**32-1,'Invalid original ownership metadata')
        checked[role]=data
    output=Path(output).absolute()
    require(not output.exists() and all(not p.is_symlink() for p in (output,*output.parents)),'Fresh staging path required')
    parent=output.parent.stat()
    require(parent.st_uid==os.geteuid() and stat.S_IMODE(parent.st_mode)==0o700,'Private staging parent required')
    staging=Path(tempfile.mkdtemp(prefix='.volume-stage-',dir=output.parent))
    try:
        for role,data in checked.items():
            directory=staging/role;directory.mkdir(mode=0o700)
            fd=os.open(directory/FILES[role],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
        require(not output.exists(),'Staging destination appeared')
        os.rename(staging,output)
    finally:
        if staging.exists():shutil.rmtree(staging)
    return dict(ok=True,files=len(checked),metadata={role:row.get('metadata') for role,row in value['files'].items()},
                staging_owns_plaintext=True,live_volume_applied=False)
