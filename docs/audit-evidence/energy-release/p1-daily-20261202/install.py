"""Install the reviewed host timer; never edits Compose or restarts app services."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
LIB=Path('/usr/local/lib/homecontrol-p1-daily-20261202')
STATE=Path('/var/lib/homecontrol-p1-daily')
UNITS=Path('/etc/systemd/system')
NAMES=('hc-p1-daily.service','hc-p1-daily.timer')
spec=importlib.util.spec_from_file_location('accepted_daily_worker',HERE/'runtime/worker.py')
worker=importlib.util.module_from_spec(spec);spec.loader.exec_module(worker)
require=worker.require


def seal():
    for line in (HERE/'SHA256SUMS').read_text().splitlines():
        sha,name=line.split('  ',1);relative=Path(name)
        require(not relative.is_absolute() and '..' not in relative.parts,'invalid_seal_path')
        path=HERE/relative
        require(not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest()==sha,'package_changed:'+name)
    worker.seal()


class Host:
    def command(self,args):return worker.command(args)
    def systemctl(self,*args):return self.command(['systemctl',*args])
    def execute(self,action):return json.loads(self.command(['/usr/bin/python3','-I','-B',str(LIB/'worker.py'),action]))
    def verify_units(self):self.command(['systemd-analyze','--generators=no','--man=no','verify',*(str(UNITS/name) for name in NAMES)])
    def timer_active(self):return self.systemctl('is-active',NAMES[1]).decode().strip()=='active'
    def app_state(self):
        ids=self.command(['docker','ps','-q']).decode().split()
        require(bool(ids),'containers_missing')
        rows=json.loads(self.command(['docker','inspect',*ids]))
        return dict(containers={r['Name']:dict(id=r['Id'],image=r['Image'],started=r['State']['StartedAt'],restarts=r['RestartCount']) for r in rows},
                    compose_sha256=worker.digest(Path('/srv/docker/homecontrol/infra/docker-compose.yml').read_bytes()))


def expected_files():
    names=['worker.py','schema_guard.py','schema-expected.json','config.json','runtime-manifest.json']
    return {**{LIB/name:(HERE/'runtime'/name).read_bytes() for name in names},
            **{UNITS/name:(HERE/name).read_bytes() for name in NAMES}}


def safe_existing(path,raw):
    require(not path.is_symlink(),'symlink_install_target')
    if path.exists():
        require(path.is_file() and path.stat().st_uid==0 and not path.stat().st_mode & 0o022 and path.read_bytes()==raw,'install_target_collision:'+path.name)


def preflight():
    seal()
    config=json.loads((HERE/'runtime/config.json').read_text())
    engine=worker.Engine(config);check=engine.preflight()
    report=engine.backend('read',config['start'],pin=config['seed_sha256'])
    worker.validate(report['report'],config['start'],config,config['seed_sha256'])
    require(not LIB.is_symlink(),'symlink_runtime_directory')
    if LIB.exists():require(LIB.stat().st_uid==0 and not LIB.stat().st_mode & 0o022,'unsafe_runtime_directory')
    for path,raw in expected_files().items():safe_existing(path,raw)
    for root in ('/etc/systemd/system','/run/systemd/system','/usr/lib/systemd/system','/lib/systemd/system'):
        for name in NAMES:
            require(not (Path(root)/(name+'.d')).exists(),'unit_dropin_collision')
            path=Path(root)/name
            if Path(root)!=UNITS:require(not path.exists() and not path.is_symlink(),'unit_name_collision')
    for name in NAMES:
        raw=Host().systemctl('show',name,'--property=LoadState','--property=FragmentPath','--property=DropInPaths').decode()
        props=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
        require(props.get('LoadState') in ('not-found','loaded') and not props.get('DropInPaths'),'unit_runtime_collision')
        require(not props.get('FragmentPath') or props['FragmentPath']==str(UNITS/name),'unit_fragment_collision')
    return dict(**check,seed_pin_verified=True,release='p1-daily-20261202',production_changed=False,
                interval='hourly_at_minute_20_UTC',grace_seconds=3600,max_days_per_run=7,
                app_restart_required=False,root_required_for_install=True)


def private_state():
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not STATE.is_symlink() and STATE.stat().st_uid==0 and not STATE.stat().st_mode & 0o077,'unsafe_state_directory')
    return os.open(STATE/'install.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)


def write_new(path,raw):
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.chmod(name,0o644)
        os.link(name,path,follow_symlinks=False)
        directory=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:os.unlink(name)


def activate(host):
    host.verify_units()
    host.execute('check')
    bootstrap=host.execute('run')
    require(bootstrap['ok'],'bootstrap_failed')
    host.systemctl('daemon-reload')
    host.systemctl('enable','--now',NAMES[1])
    require(host.timer_active(),'timer_not_active')
    return bootstrap


def install(host,*,enable):
    require(os.geteuid()==0,'root_required')
    require(enable,'explicit_enable_required')
    check=preflight()
    lock=private_state();created=[]
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        baseline=host.app_state()
        LIB.mkdir(mode=0o755,parents=True,exist_ok=True)
        try:
            for path,raw in expected_files().items():
                safe_existing(path,raw)
                if not path.exists():write_new(path,raw);created.append(path)
            bootstrap=activate(host)
            require(host.app_state()==baseline,'application_state_changed')
            receipt=dict(ok=True,phase='daily_timer_enabled',production_changed=True,preflight=check,
                         bootstrap=bootstrap,timer_active=True,app_restarted=False,compose_changed=False,
                         runtime_root_owned=True,state_directory=str(STATE),database_schema_changed=False,unrelated_containers_unchanged=True,
                         tariff_written=False,energy_commands_issued=False)
            worker.atomic(STATE/'installation.json',receipt)
            return receipt
        except Exception:
            # Only newly installed files are reverted; retained append-only day
            # artifacts and their private progress are never destructively undone.
            if any(path.parent==UNITS for path in created):
                try:host.systemctl('disable','--now',NAMES[1]);host.systemctl('stop',NAMES[0])
                except Exception:pass
            for path in reversed(created):
                if path.exists():path.unlink()
            try:host.systemctl('daemon-reload')
            except Exception:pass
            raise
    finally:os.close(lock)


def disable(host):
    require(os.geteuid()==0,'root_required');seal()
    for path,raw in expected_files().items():safe_existing(path,raw)
    lock=private_state()
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        host.systemctl('disable','--now',NAMES[1]);host.systemctl('stop',NAMES[0])
        return dict(ok=True,timer_disabled=True,artifacts_and_progress_retained=True,app_restarted=False)
    finally:os.close(lock)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','install','disable'],nargs='?',default='preflight')
    parser.add_argument('--enable',action='store_true');args=parser.parse_args(argv)
    try:
        if args.action=='install':result=install(Host(),enable=args.enable)
        elif args.action=='disable':result=disable(Host())
        else:result=preflight()
        print(json.dumps(result));return 0
    except Exception as error:
        print(json.dumps(dict(ok=False,action=args.action,error=str(error) if isinstance(error,worker.Failure) else type(error).__name__,day_artifacts_retained=True)))
        return 1


if __name__=='__main__':raise SystemExit(main())
