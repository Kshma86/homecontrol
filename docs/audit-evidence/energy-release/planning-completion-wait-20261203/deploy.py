"""Bounded read-only idle wait; then exec the sealed authorized-OFF launcher."""
import argparse,importlib.util,json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
LAUNCH=HERE.with_name('planning-completion-launch-20261203')
spec=importlib.util.spec_from_file_location('planning_off_launcher',LAUNCH/'deploy.py')
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)
r=launcher.r
require=r.require


def wait_idle(engine,seconds,*,clock=time.monotonic,sleep=time.sleep,emit=lambda data:print(json.dumps(data),flush=True)):
    require(type(seconds) is int and 0<=seconds<=3600,'wait_seconds_range')
    deadline=clock()+seconds
    while True:
        launcher.candidate(engine.sql(launcher.PILOTS)['pilots'])
        try:
            # Read-only FOUR-domain check solely to decide how long to wait.
            # The sealed launcher subsequently executes the original FULL gate.
            counts=r.previous.Engine.quiet(engine)
            return counts
        except r.guard.ReleaseError as error:
            if str(error)!='active_control_cycle':raise
            counts=error.details
            require(type(counts) is dict and set(counts)=={'irrigation','solar_pump','scheduler','power_sessions'} and all(type(v) is int and v>=0 for v in counts.values()),'control_status_invalid')
        remaining=deadline-clock()
        require(remaining>0,'idle_wait_timeout')
        emit(dict(ok=True,phase='waiting_for_idle',quiet=counts,remaining_seconds=int(remaining),production_changed=False,off_sent=False))
        sleep(min(15,remaining))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','deploy'],nargs='?',default='preflight')
    parser.add_argument('--structure-only',action='store_true');parser.add_argument('--accept-maintenance-window',action='store_true')
    parser.add_argument('--wait-for-idle-seconds',type=int,default=2700)
    args=parser.parse_args()
    try:
        require(not args.structure_only or args.action=='preflight','structure_only_is_read_only')
        require(0<=args.wait_for_idle_seconds<=3600,'wait_seconds_range')
        if args.action=='deploy':
            require(os.geteuid()==0,'root_required_for_deployment');require(args.accept_maintenance_window,'maintenance_window_required')
        elif not args.structure_only:require(os.geteuid()==0,'root_required_for_protected_env_preflight')
        for package in (HERE,LAUNCH):r.guard.seal(package)
        m=r.manifest();engine=r.Engine()
        ready=r.preflight(m,engine,structure_only=args.structure_only)
        launcher.candidate(engine.sql(launcher.PILOTS)['pilots'])
        if args.action=='preflight':
            ready['launch_wait']=dict(max_wait_seconds=args.wait_for_idle_seconds,off_sent=False,production_changed=False)
            print(json.dumps(ready));return 0
        require(not (r.STATE/'compose.before.json').exists(),'previous_attempt_exists_use_rollback')
        wait_idle(engine,args.wait_for_idle_seconds)
        # No writes or HTTP commands in this wrapper. The sealed inner launcher
        # obtains the shared deployment lock and rechecks the FULL preflight.
        os.execv(sys.executable,[sys.executable,'-B',str(LAUNCH/'deploy.py'),'deploy','--accept-maintenance-window'])
        raise RuntimeError('exec_returned')
    except Exception as error:
        result=dict(ok=False,action=args.action,error=str(error) if isinstance(error,r.guard.ReleaseError) else type(error).__name__)
        if isinstance(error,r.guard.ReleaseError) and error.details is not None:result['details']=error.details
        print(json.dumps(result));return 2
if __name__=='__main__':raise SystemExit(main())
