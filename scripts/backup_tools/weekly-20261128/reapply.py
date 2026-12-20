#!/usr/bin/env python3
"""Apply/recover unified weekly checks, retention and isolated restore proof."""
import argparse,ctypes,fcntl,hashlib,json,os,tempfile,time
from pathlib import Path
ROOT=Path('/srv/docker/homecontrol')
PACKAGE=Path(__file__).resolve().parent
MANIFEST=json.loads((PACKAGE/'release.json').read_text())
NAME='zz-hc-weekly-backup.conf'
TIMER='homecontrol-restic-check.timer'
UNITS={'homecontrol-backup.service':'--mode local',
       'homecontrol-full-ai-backup-request.service':'--drain',
       'homecontrol-ai-weekly-backup.service':'--mode weekly'}
def content(args):
    return '[Service]\nExecStart=\nExecStart=/usr/bin/python3 /srv/docker/homecontrol/scripts/backup_runner.py '+args+'\n'
def atomic(path,data,mode=0o644):
    fd,tmp=tempfile.mkstemp(prefix='.hc-weekly-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)
lib = ctypes.CDLL('libsystemd.so.0')
bus = ctypes.c_void_p()
lib.sd_bus_open_system.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
assert lib.sd_bus_open_system(ctypes.byref(bus)) >= 0
lib.sd_bus_call_method.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                                  ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                                  ctypes.POINTER(ctypes.c_void_p), ctypes.c_char_p]
lib.sd_bus_message_read.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
lib.sd_bus_message_unref.argtypes = [ctypes.c_void_p]
lib.sd_bus_get_property_string.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p,
                                          ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_char_p)]
DEST = b'org.freedesktop.systemd1'
MANAGER = b'org.freedesktop.systemd1.Manager'


def call(method, signature=b'', *values):
    reply = ctypes.c_void_p()
    rc = lib.sd_bus_call_method(bus, DEST, b'/org/freedesktop/systemd1', MANAGER,
                                method, None, ctypes.byref(reply), signature, *values)
    if rc < 0:
        raise RuntimeError('systemd operation failed: ' + method.decode() + ' code ' + str(rc))
    return reply


def manager(method, signature=b'', *values):
    reply = call(method, signature, *values)
    lib.sd_bus_message_unref(reply)


def state(unit):
    reply = call(b'LoadUnit', b's', unit.encode())
    path = ctypes.c_char_p()
    assert lib.sd_bus_message_read(reply, b'o', ctypes.byref(path)) > 0
    object_path = path.value
    value = ctypes.c_char_p()
    rc = lib.sd_bus_get_property_string(bus, DEST, object_path, b'org.freedesktop.systemd1.Unit',
                                        b'ActiveState', None, ctypes.byref(value))
    lib.sd_bus_message_unref(reply)
    assert rc >= 0
    return value.value.decode()


def timer_enabled():
    reply=call(b'GetUnitFileState',b's',TIMER.encode())
    value=ctypes.c_char_p()
    assert lib.sd_bus_message_read(reply,b's',ctypes.byref(value))>0
    result=value.value.decode();lib.sd_bus_message_unref(reply)
    return result

def timer_set(enabled,active):
    method=b'EnableUnitFiles' if enabled else b'DisableUnitFiles'
    signature=b'asbb' if enabled else b'asb'
    values=[ctypes.c_int(1),TIMER.encode(),ctypes.c_int(0)]
    if enabled:values.append(ctypes.c_int(0))
    manager(method,signature,*values)
    manager(b'Reload')
    manager(b'StartUnit' if active else b'StopUnit',b'ss',TIMER.encode(),b'replace')
    for _ in range(100):
        if state(TIMER)==('active' if active else 'inactive'):return
        time.sleep(.1)
    raise RuntimeError('Timer state did not settle')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','apply','rollback'])
    action=parser.parse_args().action
    if os.geteuid()!=0:raise SystemExit('Run this recovery action as root')
    locks=[]
    for name in ['ai-backup.lock','homecontrol-backup.lock']:
        f=(ROOT/'backups'/name).open('rb');fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);locks.append(f)
    for p in Path('/var/lib/homecontrol-hostops/jobs').glob('*.json'):
        assert json.loads(p.read_text()).get('state') not in ['running','queued'],'Host operation active'
    for unit in [*UNITS,'homecontrol-restic-check.service']:
        assert state(unit)=='inactive','Backup service is not idle: '+unit
    for rel,digest in MANIFEST['files'].items():
        assert hashlib.sha256((PACKAGE/rel).read_bytes()).hexdigest()==digest,'Package changed: '+rel
    launcher=ROOT/'scripts/backup_runner.py'
    assert not launcher.is_symlink()
    before=launcher.read_bytes()
    baseline=(PACKAGE/'original-launcher.py').read_bytes()
    candidate=(PACKAGE/'launcher.py').read_bytes()
    assert before in [baseline,candidate],'Unrecognized canonical launcher'
    paths={Path('/etc/systemd/system')/(unit+'.d')/NAME:content(args).encode() for unit,args in UNITS.items()}
    previous={}
    for p,expected in paths.items():
        assert not p.is_symlink()
        previous[p]=p.read_bytes() if p.exists() else None
        assert previous[p] in [None,expected],'Unrecognized drop-in'
    previous_timer={'enabled':timer_enabled(),'active':state(TIMER)}
    assert previous_timer['enabled'] in ['enabled','disabled']
    saved=PACKAGE/'activation-baseline.json'
    if action=='apply' and not saved.exists():
        atomic(saved,json.dumps(previous_timer).encode(),0o600)
    if action=='check':
        assert before==candidate and all(previous[p]==v for p,v in paths.items())
        assert previous_timer=={'enabled':'disabled','active':'inactive'}
    else:
        target_timer={'enabled':'disabled','active':'inactive'} if action=='apply' else json.loads(saved.read_text())
        try:
            for p,data in paths.items():
                if action=='apply':p.parent.mkdir(parents=True,exist_ok=True);atomic(p,data)
                else:p.unlink(missing_ok=True)
            atomic(launcher,candidate if action=='apply' else baseline,0o755)
            timer_set(target_timer['enabled']=='enabled',target_timer['active']=='active')
        except BaseException:
            atomic(launcher,before,0o755)
            for p,data in previous.items():
                if data is None:p.unlink(missing_ok=True)
                else:atomic(p,data)
            timer_set(previous_timer['enabled']=='enabled',previous_timer['active']=='active')
            raise
    print(json.dumps({'ok':True,'action':action,'daily_policy':'backup + structure check',
                      'weekly_policy':'full check + prune + full check + archive and DB restore proof',
                      'separate_monthly_check':False if action!='rollback' else True}))
if __name__=='__main__':main()
