"""Authorized pilot OFF after sudo, then the unchanged sealed release procedure."""
import argparse,fcntl,importlib.util,json,os,stat,time,urllib.request
from pathlib import Path
HERE=Path(__file__).resolve().parent
RELEASE=HERE.with_name('planning-completion-20261203')
spec=importlib.util.spec_from_file_location('planning_sealed_release',RELEASE/'release.py')
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
require=r.require
BASE='http://127.0.0.1:3000'
PILOTS="""select jsonb_build_object('pilots',coalesce(jsonb_agg(jsonb_build_object(
 'entity_id',p.entity_id,'state',p.document->>'state','intent_at',p.document->>'intent_at',
 'enabled',c.enabled,'manual_value',c.manual_value,'online',pr.status='online',
 'is_on',s.v_bool,'observed_at',s.ts,'meta',s.meta)),'[]'::jsonb))
 from hc.energy_workbench_pilot p left join hc.play_light_channel c on c.entity_id=p.entity_id and c.slot='second'
 left join hc.entity_state s on s.entity_id=p.entity_id and s.key='switch_state'
 left join hc.entity_presence pr on pr.entity_id=p.entity_id
 where p.document->>'state' not in ('completed','cancelled','blocked','manual_takeover')"""

def candidate(rows):
    require(type(rows) is list and len(rows)<=1,'other_active_pilot')
    if not rows:return None
    row=rows[0]
    require(row.get('entity_id')==867 and row.get('state')=='unknown','pilot_not_settled_unknown')
    require(row.get('enabled') is False and row.get('manual_value') is False,'pilot_manual_off_or_disabled_required')
    require(row.get('online') is True and type(row.get('is_on')) is bool,'pilot_unavailable')
    return row


def api(path,data=None):
    request=urllib.request.Request(BASE+path,data=None if data is None else json.dumps(data).encode(),headers={'Content-Type':'application/json','Origin':BASE},method='GET' if data is None else 'POST')
    with urllib.request.urlopen(request,timeout=20) as response:
        require(response.status==200,'play_http_failed');result=json.load(response)
    require(result.get('ok') is True,'play_request_failed')
    return result


def binding(payload):
    channels=payload.get('channels')
    require(type(channels) is list,'play_channels_required')
    second=[c for c in channels if c.get('slot')=='second']
    require(len(second)==1 and second[0].get('entity_id')==867 and second[0].get('enabled') is False and second[0].get('manual_value') is False,'play_binding_or_manual_state_changed')
    return next((c for c in channels if c.get('slot')=='outdoor'),None)


def fresh_off(engine,state,*,clock=time.time,sleep=time.sleep,http=api):
    row=candidate(engine.sql(PILOTS)['pilots'])
    if row is None:return dict(off_sent=False,reason='no_unsettled_pilot')
    status_path=state/'launch-off-status.json'
    previous=json.loads(status_path.read_text()) if status_path.exists() else None
    if previous and previous.get('phase')=='intent':
        # No blind retry after an interrupted HTTP send. A fresh, observed OFF
        # at/after the recorded intent can resolve the earlier send safely.
        require(row['is_on'] is False and r.settled_unknown_off(row,clock()) and r.iso_epoch(row['observed_at'])>=previous['sent_at'],'previous_off_attempt_unconfirmed')
        previous.update(phase='confirmed',confirmed_at=row['observed_at'])
        r.guard.write_json(status_path,previous)
        return dict(off_sent=False,reason='previous_off_confirmed')
    if r.settled_unknown_off(row,clock()):return dict(off_sent=False,reason='already_fresh_confirmed_off')
    before=binding(http('/api/play'))
    pc=http('/api/energy-workbench/consumers/123')
    require(pc['context']['observation']['is_on'] is True,'pc_not_on_before')
    sent=clock();status=dict(phase='intent',entity_id=867,sent_at=sent,commands_sent=1)
    r.guard.write_json(status_path,status)  # Durable BEFORE the one possible send.
    http('/api/play/second/command',{'value':False})
    for _ in range(15):
        row=candidate(engine.sql(PILOTS)['pilots'])
        require(row is not None,'pilot_changed_during_off')
        if r.settled_unknown_off(row,clock()) and r.iso_epoch(row['observed_at'])>=sent:break
        sleep(1)
    else:raise r.guard.ReleaseError('fresh_off_not_confirmed_no_blind_retry')
    after=http('/api/play');require(binding(after)==before,'first_light_changed')
    after_pc=http('/api/energy-workbench/consumers/123')
    require(after_pc['context']['observation']['is_on'] is True,'pc_not_on_after')
    require(pc['draft']==after_pc['draft'] and pc['history']==after_pc['history'],'pc_plan_changed')
    status.update(phase='confirmed',confirmed_at=row['observed_at'],is_on=False,pc_on=True,pc_plan_unchanged=True,first_light_unchanged=True)
    r.guard.write_json(status_path,status)
    return dict(off_sent=True,commands_sent=1,confirmed_at=row['observed_at'],pc_on=True,first_light_unchanged=True)


def launch(m,engine,state):
    require(not (state/'compose.before.json').exists(),'previous_attempt_exists_use_rollback')
    ready=r.preflight(m,engine)
    counts=ready.get('quiet') or {}
    require(ready.get('release_ready') is True and all(counts.get(k)==0 for k in ('irrigation','solar_pump','scheduler','power_sessions')),'other_active_control_cycle')
    candidate(engine.sql(PILOTS)['pilots'])
    off=fresh_off(engine,state)
    engine.quiet()  # The ORIGINAL full gate must pass, unchanged.
    result=r.deploy(m,engine,state)  # Rechecks preflight/quiet and owns rollback.
    result['launch']=off
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','deploy'],nargs='?',default='preflight')
    parser.add_argument('--structure-only',action='store_true');parser.add_argument('--accept-maintenance-window',action='store_true')
    args=parser.parse_args()
    try:
        require(not args.structure_only or args.action=='preflight','structure_only_is_read_only')
        if args.action=='deploy':
            require(os.geteuid()==0,'root_required_for_deployment');require(args.accept_maintenance_window,'maintenance_window_required')
        elif not args.structure_only:require(os.geteuid()==0,'root_required_for_protected_env_preflight')
        r.guard.seal(HERE);m=r.manifest();engine=r.Engine()
        if args.action=='preflight':
            result=r.preflight(m,engine,structure_only=args.structure_only)
            row=candidate(engine.sql(PILOTS)['pilots'])
            result['launch']=dict(authorized_off_eligible=row is not None,off_sent=False,production_changed=False)
        else:
            state=r.STATE;require(not state.is_symlink(),'state_symlink');state.mkdir(mode=0o700,exist_ok=True)
            info=state.stat();require(info.st_uid==0 and stat.S_IMODE(info.st_mode)==0o700,'unsafe_state_permissions')
            fd=os.open(state/'release.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=launch(m,engine,state)
            finally:os.close(fd)
        print(json.dumps(result));return 0
    except Exception as error:
        result=dict(ok=False,action=args.action,error=str(error) if isinstance(error,r.guard.ReleaseError) else type(error).__name__)
        if isinstance(error,r.guard.ReleaseError) and error.details is not None:result['details']=error.details
        print(json.dumps(result));return 2
if __name__=='__main__':raise SystemExit(main())
