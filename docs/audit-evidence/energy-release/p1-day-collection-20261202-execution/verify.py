"""Independent read-only verification of the user-operated daily append."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
PACKAGE=HERE.with_name('p1-day-collection-20261202')
spec=importlib.util.spec_from_file_location('accepted_p1_collection',PACKAGE/'collect.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)

def verify():
    c.guard.seal(PACKAGE)
    engine=c.Engine()
    preflight=c.preflight(engine)
    stored=c.validate(engine.snapshot(stored=True))
    state=engine.sql("""select json_build_object(
      'exact_pin_rows',(select count(*) from hc.energy_tariff_p1_day
        where source_id='esp-p1-1' and bucket_start='2026-12-01T00:00:00Z'::timestamptz
        and artifact_sha256='"""+c.PIN+"""'),
      'temporary_role_absent',not exists(select 1 from pg_roles where rolname='"""+c.ROLE+"""'))""")
    assert state==dict(exact_pin_rows=1,temporary_role_absent=True)
    baseline=json.loads((PACKAGE/'containers-unchanged.json').read_text())['after']
    assert engine.runtime()==baseline
    manifest=json.loads((c.PARENT/'release-manifest.json').read_text())
    assert c.guard.digest(Path(manifest['compose_file']).read_bytes())==manifest['promoted_compose_sha256']
    capcode="""import json,urllib.request
with urllib.request.urlopen('http://127.0.0.1:5000/api/utility/energy-cost/capabilities',timeout=10) as r:
 print(json.dumps(json.load(r)))"""
    cap=json.loads(c.guard.command(['docker','exec','--user','1000','homecontrol-backend','python','-B','-c',capcode]))
    assert cap['collection_enabled'] is False and cap['can_issue_energy_commands'] is False
    return dict(ok=True,phase='independent_pinned_day_verified',checked_at=datetime.now(timezone.utc).isoformat(),
                artifact_sha256=c.PIN,plan_sha256=c.PLAN,source=c.SOURCE,start=c.START,end=c.END,
                exact_pin_rows=1,partial=True,rows=stored['rows_examined'],segments=len(stored['segments']),
                temporary_role_absent=True,containers_unchanged=True,compose_matches_deployed_release=True,
                backend_sources_verified=len(manifest['backend_sources']),automatic_collection_enabled=False,
                energy_commands_enabled=False,production_changed_by_verification=False,preflight=preflight)

if __name__=='__main__':
    result=verify()
    (HERE/'agent-verify.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
