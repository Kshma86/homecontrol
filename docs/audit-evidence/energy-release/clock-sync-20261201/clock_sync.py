"""Bounded host NTP repair. Never changes Compose, DB, firmware or app containers."""
import argparse
import concurrent.futures
import fcntl
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import socket
import stat
import struct
import subprocess
import tempfile
import time

HERE=Path(__file__).resolve().parent
ROOT=Path('/srv/docker/homecontrol')
STATE=ROOT/'maintenance/clock-sync-20261201-state'
EPOCH=2208988800
PAYLOAD=b'[Time]\nNTP=\nNTP=ntp.ubuntu.com time.cloudflare.com\nFallbackNTP=\nFallbackNTP=ntp.ubuntu.com time.cloudflare.com\nConnectionRetrySec=5s\n'

class Failure(Exception):pass

def require(ok,message):
    if not ok:raise Failure(message)

def digest(value):return hashlib.sha256(value).hexdigest()

def command(args,timeout=20):
    result=subprocess.run(args,capture_output=True,timeout=timeout)
    require(result.returncode==0,'command_failed:'+args[0])
    return result.stdout

def safe_path(path):
    for part in [path,*path.parents]:
        require(not part.is_symlink(),'symlink_path')

def seal(path):
    safe_path(path)
    for line in (path/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1);relative=Path(name)
        require(not relative.is_absolute() and '..' not in relative.parts,'invalid_seal')
        item=path/relative;safe_path(item)
        require(item.is_file() and digest(item.read_bytes())==expected,'package_changed')

def atomic(path,data,mode=0o600,*,replace=True):
    safe_path(path)
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        os.fchmod(fd,mode)
        with os.fdopen(fd,'wb',closefd=False) as stream:
            stream.write(data);stream.flush();os.fsync(fd)
        if replace:os.replace(name,path)
        else:os.link(name,path,follow_symlinks=False)
        directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        os.close(fd)
        if os.path.exists(name):os.unlink(name)

def decode_response(response,token,start,end):
    require(len(response)>=48,'short_ntp_response')
    require(response[0]&7==4 and response[0]>>6!=3 and 1<=response[1]<=15,'invalid_ntp_server')
    require(response[24:32]==token,'ntp_request_mismatch')
    def stamp(raw):
        sec,frac=struct.unpack('!II',raw)
        return sec-EPOCH+frac/2**32
    received,transmitted=stamp(response[32:40]),stamp(response[40:48])
    offset=((received-start)+(transmitted-end))/2
    delay=(end-start)-(transmitted-received)
    require(received>0 and transmitted>=received and -0.01<=delay<1 and end>=start,'invalid_ntp_timing')
    require(math.isfinite(offset),'invalid_ntp_offset')
    return dict(ok=True,offset_seconds=offset,roundtrip_seconds=delay,stratum=response[1])

def ntp_probe(host):
    try:
        address=socket.getaddrinfo(host,123,socket.AF_INET,socket.SOCK_DGRAM)[0][4]
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.settimeout(4);sock.connect(address)
            start=time.time();stamp=start+EPOCH;sec=int(stamp);frac=int((stamp-sec)*2**32)
            token=struct.pack('!II',sec,frac)
            sock.send(bytes([0x23])+bytes(39)+token)
            response=sock.recv(512);end=time.time()
        return dict(server=host,**decode_response(response,token,start,end))
    except (OSError,Failure,OverflowError,struct.error):
        return dict(server=host,ok=False)

def consensus(rows,manifest,*,post_sync=False):
    require(len(rows)==2 and {r.get('server') for r in rows}==set(manifest['servers']),'wrong_ntp_sources')
    require(all(r.get('ok') and math.isfinite(r.get('offset_seconds',float('nan'))) for r in rows),'ntp_sources_unavailable')
    offsets=[r['offset_seconds'] for r in rows]
    require(max(offsets)-min(offsets)<=manifest['agreement_tolerance_seconds'],'ntp_sources_disagree')
    limit=manifest['post_sync_tolerance_seconds'] if post_sync else manifest['maximum_offset_seconds']
    require(all(abs(v)<=limit for v in offsets),'clock_offset_outside_limit')
    # This release only permits the observed forward correction, never a large backward step.
    if not post_sync:require(min(offsets)>=-manifest['post_sync_tolerance_seconds'],'backward_clock_step_refused')
    return sum(offsets)/len(offsets)

class Live:
    def __init__(self):
        parent=ROOT/'docs/audit-evidence/energy-release/site-foundation-20261130'
        seal(parent)
        spec=importlib.util.spec_from_file_location('sealed_site_release',parent/'release.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        self.engine=module.Engine()
    def config_hash(self):return digest(command(['systemd-analyze','cat-config','systemd/timesyncd.conf']))
    def synchronized(self):return command(['timedatectl','show','-p','NTPSynchronized','--value']).strip()==b'yes'
    def active(self):return command(['systemctl','is-active','systemd-timesyncd.service']).strip()==b'active'
    def inspect(self,name):return self.engine.inspect(name)
    def quiet(self):return self.engine.quiet()
    def healthy(self):self.engine.probes('homecontrol-backend')
    def restart(self):command(['systemctl','restart','systemd-timesyncd.service'])
    def probes(self,manifest):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(ntp_probe,manifest['servers']))
    def wait(self,seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            if self.synchronized():return True
            time.sleep(2)
        return False


def runtime_check(manifest,live):
    require(digest(Path(manifest['compose_file']).read_bytes())==manifest['compose_sha256'],'compose_changed')
    for name,expected in manifest['containers'].items():
        current=live.inspect(name)
        require(current['Id']==expected['id'] and current['Image']==expected['image'],'container_changed:'+name)
        require(current['State'].get('Health',{}).get('Status')=='healthy' and not current['State'].get('OOMKilled') and current['RestartCount']==expected['restart_count'],'unhealthy:'+name)
    live.healthy()


def preflight(manifest,live):
    runtime_check(manifest,live)
    target=Path(manifest['target']);safe_path(target)
    require(not target.exists(),'ntp_dropin_already_exists')
    require(live.config_hash()==manifest['timesync_config_sha256'],'timesync_config_changed')
    require(live.active(),'timesyncd_inactive')
    require(not live.synchronized(),'already_synchronized_use_verify')
    quiet=live.quiet();require(set(quiet)=={'irrigation','solar_pump','scheduler','power_sessions'} and all(type(v)is int and v==0 for v in quiet.values()),'active_control_cycle')
    rows=live.probes(manifest);offset=consensus(rows,manifest)
    return dict(ok=True,quiet=quiet,ntp_sources=rows,estimated_forward_correction_seconds=offset,production_changed=False)


def verify(manifest,live):
    require(live.synchronized(),'not_synchronized')
    rows=live.probes(manifest);consensus(rows,manifest,post_sync=True)
    runtime_check(manifest,live)
    return dict(ok=True,ntp_synchronized=True,ntp_sources=rows,containers_unchanged=True,compose_unchanged=True,checks_changed_production=False)


def restore_target(target):
    # The sealed baseline explicitly requires absence; only remove our own unchanged file.
    safe_path(target)
    require(target.is_file() and target.read_bytes()==PAYLOAD,'rollback_refuses_concurrent_config_edit')
    target.unlink()


def apply(manifest,live,state):
    before=preflight(manifest,live)
    target=Path(manifest['target']);safe_path(target.parent)
    target.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
    require(not target.exists(),'concurrent_ntp_dropin')
    require(live.config_hash()==manifest['timesync_config_sha256'],'concurrent_timesync_config_edit')
    # The baseline has no target file. This record backs up its absence and effective config hash.
    backup=dict(target=str(target),previously_present=False,configuration_sha256=manifest['timesync_config_sha256'])
    atomic(state/'backup.json',json.dumps(backup).encode()+b'\n')
    require(not (state/'receipt.json').exists(),'previous_attempt_exists')
    atomic(target,PAYLOAD,0o644,replace=False)
    try:
        live.restart()
        require(live.wait(manifest['wait_seconds']),'synchronization_timeout')
        accepted=verify(manifest,live)
        result=dict(ok=True,phase='clock_synchronized',preflight=before,verification=accepted,production_changed=True,application_restarted=False,network_configuration_changed=False,host_clock_may_have_stepped=True)
    except Exception as exc:
        rolled_back=False
        try:
            restore_target(target);live.restart();rolled_back=True
        except Exception:pass
        result=dict(ok=False,phase='repair_failed',error=str(exc) if isinstance(exc,Failure) else type(exc).__name__,configuration_rollback_completed=rolled_back,production_changed=True,clock_reverted=False,application_restarted=False)
    atomic(state/'receipt.json',json.dumps(result,sort_keys=True).encode()+b'\n')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','apply','verify','rollback'],nargs='?',default='preflight')
    args=parser.parse_args()
    try:
        seal(HERE);manifest=json.loads((HERE/'clock-manifest.json').read_text())
        require(manifest['target']=='/etc/systemd/timesyncd.conf.d/60-homecontrol-ntp.conf','unexpected_target')
        require(manifest['servers']==['ntp.ubuntu.com','time.cloudflare.com'],'unexpected_servers')
        if args.action in ('apply','rollback'):require(os.geteuid()==0,'root_required')
        live=Live()
        if args.action=='preflight':result=preflight(manifest,live)
        elif args.action=='verify':result=verify(manifest,live)
        else:
            safe_path(STATE);STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
            require(STATE.stat().st_uid==0 and stat.S_IMODE(STATE.stat().st_mode)==0o700,'unsafe_state_directory')
            fd=os.open(STATE/'lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                if args.action=='apply':
                    require(not (STATE/'receipt.json').exists(),'previous_attempt_exists')
                    result=apply(manifest,live,STATE)
                else:
                    require((STATE/'backup.json').is_file(),'missing_prior_backup')
                    restore_target(Path(manifest['target']));live.restart()
                    result=dict(ok=True,phase='configuration_restored',production_changed=True,clock_reverted=False)
                    atomic(STATE/'rollback.json',json.dumps(result).encode()+b'\n')
            finally:os.close(fd)
        print(json.dumps(result));return 0 if result.get('ok') else 1
    except Exception as exc:
        print(json.dumps(dict(ok=False,action=args.action,error=str(exc) if isinstance(exc,Failure) else type(exc).__name__)));return 1

if __name__=='__main__':raise SystemExit(main())
