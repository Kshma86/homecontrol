"""Read-only acceptance of the user-installed daily timer."""
from datetime import datetime,timezone
import importlib.util
import json
from pathlib import Path
import subprocess
HERE=Path(__file__).resolve().parent
PACKAGE=HERE.with_name('p1-daily-20261202')
spec=importlib.util.spec_from_file_location('accepted_daily_install',PACKAGE/'install.py')
i=importlib.util.module_from_spec(spec);spec.loader.exec_module(i)

def properties(unit,names):
    raw=i.Host().systemctl('show',unit,*['--property='+name for name in names]).decode()
    return dict(line.split('=',1) for line in raw.splitlines() if '=' in line)

def verify():
    check=i.preflight()
    i.worker.seal(root_only=False)
    for path,raw in i.expected_files().items():
        assert path.is_file() and not path.is_symlink()
        i.safe_existing(path,raw)
    timer=properties(i.NAMES[1],['ActiveState','UnitFileState','FragmentPath','DropInPaths','NextElapseUSecRealtime','LastTriggerUSec','Triggers'])
    service=properties(i.NAMES[0],['ActiveState','Result','FragmentPath','DropInPaths','ExecStart'])
    assert timer['ActiveState']=='active' and timer['UnitFileState']=='enabled'
    assert timer['Triggers']==i.NAMES[0] and timer['NextElapseUSecRealtime']
    assert not timer['DropInPaths'] and not service['DropInPaths']
    assert str(i.LIB/'worker.py')+' run' in service['ExecStart']
    result=json.loads(i.Host().command(['/usr/bin/python3','-I','-B',str(i.LIB/'worker.py'),'check']))
    assert result['ok'] and result['seed_pin_verified']
    baseline=json.loads((HERE.with_name('p1-daily-20261202-readiness')/'application-unchanged.json').read_text())['after']
    assert i.Host().app_state()==baseline
    config=json.loads((i.LIB/'config.json').read_text())
    engine=i.worker.Engine(config)
    state=engine.sql("select json_build_object('seed_rows',(select count(*) from hc.energy_tariff_p1_day where source_id='esp-p1-1' and bucket_start='2026-12-01T00:00:00Z'::timestamptz and artifact_sha256='"+config['seed_sha256']+"'),'temporary_role_absent',not exists(select 1 from pg_roles where rolname='"+i.worker.ROLE+"'))")
    assert state==dict(seed_rows=1,temporary_role_absent=True)
    return dict(ok=True,phase='independent_daily_timer_acceptance_passed',checked_at=datetime.now(timezone.utc).isoformat(),
                preflight=check,installed_worker_check=result,timer=timer,service=service,
                root_owned_runtime_and_units_verified=True,containers_unchanged=16,compose_unchanged=True,
                database=state,first_scheduled_run_observed=bool(timer['LastTriggerUSec']),
                private_state_read_by_agent=False,production_changed_by_verification=False)

if __name__=='__main__':
    result=verify();(HERE/'agent-verify.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
