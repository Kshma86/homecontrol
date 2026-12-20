"""Pinned shared planning, price choice and observations; additive archive schema, no commands."""
import argparse
import copy
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import stat
import time

HERE=Path(__file__).resolve().parent
BASE=HERE.with_name('consumer-profiles-recovery-20261201')
spec=importlib.util.spec_from_file_location('accepted_consumer_release',BASE/'release.py')
previous=importlib.util.module_from_spec(spec);spec.loader.exec_module(previous)
guard=previous.guard;require=guard.require
STATE=Path('/srv/docker/homecontrol/maintenance/planning-completion-20261203-state')
PATCH={}
import sys
sys.path.insert(0,str(HERE))
import schema_guard


def manifest():
    for package in (guard.HERE,BASE,HERE.with_name('joint-planning-final-20261203'),HERE):guard.seal(package)
    status=json.loads((HERE/'release-status.json').read_text())
    require(status.get('artifact_checks_passed') is True,'artifact_checks_not_passed')
    require(status.get('manifest_sha256')==guard.digest((HERE/'release-manifest.json').read_bytes()),'artifact_manifest_mismatch')
    return json.loads((HERE/'release-manifest.json').read_text())


def promoted(raw,m):
    require(guard.digest(raw)==m['compose_sha256'],'compose_changed')
    require(m['environment_patch']==PATCH,'unexpected_environment_patch')
    model=json.loads(raw);backend=model['services']['backend']
    require(isinstance(backend.get('environment',{}),dict),'environment_shape')
    require(not any(k in backend.get('environment',{}) for k in tuple(PATCH)),'operator_config_already_present')
    for service,info in m['services'].items():
        require(model['services'][service]['image']==info['previous_ref'],'baseline_image_ref_changed')
        model['services'][service]['image']=info['candidate_image_id']
    backend.setdefault('environment',{}).update(PATCH)
    updated=(json.dumps(model,indent=2,ensure_ascii=False)+'\n').encode()
    require(guard.digest(updated)==m['promoted_compose_sha256'],'promotion_hash_mismatch')
    return updated


def compatible(before,after,*,rollback=False):
    env=lambda row:dict(value.split('=',1) for value in row['Config'].get('Env',[]) if '=' in value)
    expected=env(before);actual=env(after)
    # Only the two deliberately added backend keys may differ. Never normalize
    # arbitrary env drift, and never print values in an exception or receipt.
    if rollback:
        for key in PATCH:expected.pop(key,None)
    else:
        for key in PATCH:require(key not in expected,'unexpected_baseline_operator_flag')
        expected.update(PATCH)
    if expected!=actual:
        raise guard.ReleaseError('container_environment_drift',details=guard.environment_difference(expected,actual))
    normalized=copy.deepcopy(before);normalized['Config']['Env']=after['Config'].get('Env',[])
    previous.compatible(normalized,after)



def iso_epoch(value):
    # Python 3.10 accepts only certain fractional widths, while PostgreSQL
    # removes trailing zeros. Normalize precision; retain the exact instant.
    from datetime import datetime
    import re
    if type(value) is not str:raise ValueError('invalid_observation_timestamp')
    match=re.fullmatch(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})',value)
    if match is None:raise ValueError('invalid_observation_timestamp')
    fraction='.'+match[2].ljust(6,'0') if match[2] else ''
    zone='+00:00' if match[3]=='Z' else match[3]
    return datetime.fromisoformat(match[1]+fraction+zone).timestamp()


def settled_unknown_off(row,now):
    # Restart exception only after explicit HC manual OFF and a real recent OFF.
    # This never edits the historical unknown session or publishes a command.
    from datetime import datetime
    import math
    try:
        stamp=iso_epoch(row['observed_at'])
        intent=iso_epoch(row['intent_at'])
        meta=row['meta'];receipt=meta['recv_ts']
        return (row['entity_id']==867 and row['state']=='unknown'
            and row['enabled'] is False and row['manual_value'] is False
            and row['online'] is True and row['is_on'] is False
            and -5<=now-stamp<=120 and stamp>=intent
            and meta.get('retained') is False
            and type(receipt) in (int,float) and math.isfinite(receipt)
            and abs(stamp-receipt)<1.1
            and type(meta.get('topic_base')) is str and bool(meta['topic_base']))
    except (ValueError,TypeError,KeyError):return False


def migration_sql():return schema_guard.migration_sql()


def database_state(engine):
    import importlib.util
    path=HERE.with_name('joint-planning-final-20261203')/'schema_guard.py'
    spec=importlib.util.spec_from_file_location('planning_parent_schema',path);parent=importlib.util.module_from_spec(spec);spec.loader.exec_module(parent)
    parent.validate(parent.state(engine),True)
    return schema_guard.state(engine)


def schema_acceptable(data,m,*,installed):
    try:return schema_guard.validate(data,installed)
    except ValueError as error:raise guard.ReleaseError(str(error)) from None


class Engine(previous.Engine):
    def backup_schema(self):
        raw=self.database(lambda u,d:['pg_dump','-U',u,'-d',d,'-Fc','--schema-only','--schema=hc'],timeout=120)
        require(len(raw)>0,'schema_backup_empty')
        self.database(lambda u,d:['pg_restore','--list'],data=raw)
        return raw

    def migrate(self):self.sql(migration_sql(),readonly=False)
    def utility(self):return previous.semantic_probe(self)

    def quiet(self):
        value=super().quiet()
        present=self.sql("select json_build_object('present',to_regclass('hc.energy_workbench_pilot') is not null)")
        if present['present']:
            data=self.sql("""select jsonb_build_object('pilots',coalesce(jsonb_agg(jsonb_build_object(
              'entity_id',p.entity_id,'state',p.document->>'state','intent_at',p.document->>'intent_at',
              'enabled',c.enabled,'manual_value',c.manual_value,'online',pr.status='online',
              'is_on',s.v_bool,'observed_at',s.ts,'meta',s.meta)),'[]'::jsonb))
              from hc.energy_workbench_pilot p left join hc.play_light_channel c on c.entity_id=p.entity_id and c.slot='second'
              left join hc.entity_state s on s.entity_id=p.entity_id and s.key='switch_state'
              left join hc.entity_presence pr on pr.entity_id=p.entity_id
              where p.document->>'state' not in ('completed','cancelled','blocked','manual_takeover')""")
            active=[row for row in data['pilots'] if not settled_unknown_off(row,time.time())]
            value['energy_pilot']=len(active)
            if active:raise guard.ReleaseError('active_control_cycle',details=value)
        return value

    def workbench(self):
        code="""import json,urllib.request
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:5000/api/energy-workbench/'+path,timeout=30) as r:
  assert r.status==200 and r.headers.get('Cache-Control')=='no-store';return json.load(r)
c=get('capabilities');assert c['available'] and c['live_manager_enabled'] and c['shadow_manager']
assert c['recommendation_observation'] is True and c['joint_simulation'] is True
assert c['planning_only'] is True and c['can_create_control_session'] is False and c['can_issue_energy_commands'] is False and c['pilot_control_available'] is True
p=get('pilot');assert p['available'] and p['pilot']['entity_id']==867
session=p['pilot']['session'];assert session is None or session.get('empty_socket_only') is True
f=get('forecast')['forecast'];assert len(f['slots'])==24 and f['estimated'] and not f['physical_time_verified']
assert f['history_window']['hours']==72 and f['history_window']['basis']=='last_completed_utc_hours'
d=get('daily-coverage?days=7')['report'];assert d['schema']=='hc.energy.daily.coverage.v1' and d['period']['timezone']=='UTC' and len(d['days'])==7
assert d['can_collect'] is False and d['can_issue_energy_commands'] is False and d['physical_time_verified'] is False
customer=get('consumers/123');saved=next((row for row in customer['history'] if row['kind']=='recommendation'),None)
observed=None
if saved:
 observed=get('consumers/123/recommendations/'+saved['document']['recommendation_sha256']+'/observation')['report']
 assert observed['schema']=='hc.energy.recommendation.observation.v1' and observed['read_only'] and not observed['can_issue_energy_commands']
 assert observed['channels'][2]['basis']=='saved_power_samples' and observed['channels'][2]['estimated'] is True
 assert observed['actual_savings_kwh'] is None and observed['actual_savings_huf'] is None
 assert [row['metric_key'] for row in observed['channels']]==['energy_kwh','energy_calc_kwh','power_w_integrated_kwh']
print(json.dumps(dict(ok=True,joint_simulation=True,observation_states={row['metric_key']:row['state'] for row in observed['channels']} if observed else None,planning_only=c['planning_only'],planner_can_issue_commands=c['can_issue_energy_commands'],daily_coverage=d['summary'],pilot_entity=867,pilot_armed=session is not None and session['state'] not in ('completed','cancelled','blocked','unknown','manual_takeover'),forecast_slots=24,coverage_hours={key:sum(row[key] is not None for row in f['slots']) for key in ('grid_import','grid_export','production','household')},forecast_stale=f['stale'],missing_channels=f['missing_channels'],no_command_issued_by_probe=True)))
"""
        return json.loads(guard.command(['docker','exec','--user','1000','homecontrol-backend','python','-B','-c',code],timeout=60))

    def planning(self):
        code="""import json,urllib.request
with urllib.request.urlopen('http://127.0.0.1:5000/api/energy-planning/plans?first=4&second=123',timeout=15) as response:
 assert response.status==200 and response.headers.get('Cache-Control')=='no-store'
 data=json.load(response);assert data['ok'] and isinstance(data['plans'],list)
print(json.dumps(dict(ok=True,archive_available=True,plans=len(data['plans']),no_plan_written=True,no_command_issued=True)))
"""
        return json.loads(guard.command(['docker','exec','homecontrol-backend','python','-B','-c',code],timeout=30))

    def editor(self,container='homecontrol-backend'):
        code="""import json,urllib.request,urllib.error
base='http://127.0.0.1:5000'
def get(path):
 with urllib.request.urlopen(base+path,timeout=10) as response:
  assert response.status==200 and response.headers.get('Cache-Control')=='no-store'
  return json.load(response)
inventory=get('/api/power-wall/consumer-profiles');cap=inventory['constraint_editor']
assert cap==dict(schema='hc.energy.consumer.editor.capability.v1',available=True,mode='legacy_shared',individually_attributed=False)
records=0
for profile in inventory['profiles']:
 entity=profile['entity_id'];row=get('/api/power-wall/consumer-profiles/'+str(entity)+'/constraints')
 assert row['ok'] is True and row['entity_id']==entity and row['schema']=='hc.energy.consumer.editor.v1'
 if row['latest'] is not None:
  record=row['latest'];assert record['entity_id']==entity and record['state']=='draft'
  assert record['energy_control_approved'] is False and record['can_issue_energy_commands'] is False
  records+=1
path='/api/power-wall/consumer-profiles/'+str(inventory['profiles'][0]['entity_id'])+'/constraints'
for origin,status in [('http://invalid.example',403),(base,400)]:
 request=urllib.request.Request(base+path,data=b'{}',headers={'Content-Type':'application/json','Origin':origin,'X-HC-Constraint-Editor':'1'},method='POST')
 try:urllib.request.urlopen(request,timeout=10);raise AssertionError('malformed write accepted')
 except urllib.error.HTTPError as error:assert error.code==status
print(json.dumps(dict(ok=True,profiles_checked=len(inventory['profiles']),drafts_present=records,mode='legacy_shared',individually_attributed=False,no_draft_written_by_probe=True)))
"""
        return json.loads(guard.command(['docker','exec',container,'python','-B','-c',code],timeout=120))

    def tariff(self,container='homecontrol-backend'):
        code="""import json,urllib.request,urllib.error
base='http://127.0.0.1:5000';prefix='/api/utility/energy-cost'
def get(path):
 with urllib.request.urlopen(base+path,timeout=10) as r:
  assert r.headers.get('Cache-Control')=='no-store';return json.load(r)
cap=get(prefix+'/capabilities')
assert cap['available'] is True and cap['mode']=='legacy_shared' and cap['individually_attributed'] is False
assert cap['collection_enabled'] is False and cap['preview_persisted'] is False and cap['can_issue_energy_commands'] is False
assert cap['archive_enabled'] is True and cap['archive_modes']==['daily_artifacts']
for origin,status in [('http://invalid.example',403),(base,400)]:
 req=urllib.request.Request(base+prefix+'/contracts/__release_validation__/archives',data=b'{}',headers={'Content-Type':'application/json','Origin':origin,'X-HC-Cost-Editor':'1'},method='POST')
 try:urllib.request.urlopen(req,timeout=10);raise AssertionError('malformed write accepted')
 except urllib.error.HTTPError as error:assert error.code==status
print(json.dumps(dict(ok=True,available=True,archive_enabled=True,collection_enabled=False,no_tariff_or_archive_written=True,operator_mode='legacy_shared')))
"""
        return json.loads(guard.command(['docker','exec',container,'python','-B','-c',code],timeout=60))


def preflight(m,engine,*,structure_only=False):
    compose=Path(m['compose_file']);promoted(compose.read_bytes(),m)
    model=engine.model(compose,resolve=not structure_only)
    for service,info in m['services'].items():
        current=engine.inspect(info['container'])
        require(current['Id']==info['baseline_container_id'] and current['Image']==info['previous_image_id'],'runtime_baseline_changed: '+service)
        require(current['State'].get('Health',{}).get('Status')=='healthy','unhealthy_baseline: '+service)
        old,new=engine.image(info['previous_image_id']),engine.image(info['candidate_image_id'])
        require(old['Config']==new['Config'],'image_config_changed')
        require(new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]==old['RootFS']['Layers'],'image_base_changed')
        expected=dict(v.split('=',1) for v in old['Config'].get('Env',[]) if '=' in v)
        for key,value in (model['services'][service].get('environment') or {}).items():
            if value is None:expected.pop(key,None)
            else:expected[key]=str(value)
        actual=dict(v.split('=',1) for v in current['Config'].get('Env',[]) if '=' in v)
        if not structure_only and expected!=actual:
            raise guard.ReleaseError('resolved_environment_drift: '+service,details=guard.environment_difference(expected,actual))
        require(not any(actual.get(key,'').lower() in ('true','1','yes','on') for key in m['disabled_flags']),'site_activation_out_of_scope')
        if service=='backend':require(not any(key in actual for key in tuple(PATCH)),'operator_config_already_present')
    previous.verify_unrelated(m,engine)
    ingest=engine.inspect('homecontrol-ingest')
    require(ingest['Id']==m['ingest_container_id'] and ingest['Image']==m['ingest_image_id'],'ingest_changed')
    engine.sources('homecontrol-backend',m['previous_backend_sources'])
    engine.probes('homecontrol-backend');engine.site_disabled('homecontrol-backend')
    utility=engine.utility()  # Check the numeric Utility gate BEFORE touching production.
    database=schema_acceptable(database_state(engine),m,installed=None)
    try:quiet=engine.quiet();idle=True
    except guard.ReleaseError as error:
        if str(error)!='active_control_cycle':raise
        quiet=error.details;idle=False
    return dict(ok=True,release=m['release'],manifest_sha256=guard.digest((HERE/'release-manifest.json').read_bytes()),
        scope='structure_only' if structure_only else 'full_preflight',release_ready=not structure_only,
        artifact_checks_passed=True,protected_env_resolved=not structure_only,can_deploy_now=idle and not structure_only,
        quiet=quiet,database=database,utility=utility,checked_at=time.time(),production_changed=False,
        operator_mode='legacy_shared',individual_attribution=False,device_control_enabled=False)


def verify(m,engine):
    for service,info in m['services'].items():
        current=engine.inspect(info['container'])
        require(current['Image']==info['candidate_image_id'],'wrong_running_image')
        require(current['State'].get('Health',{}).get('Status')=='healthy','candidate_unhealthy')
    engine.sources('homecontrol-backend',m['backend_sources']);engine.probes('homecontrol-backend')
    engine.site_disabled('homecontrol-backend');engine.frontend('homecontrol-frontend',m['frontend_index_sha256'])
    schema=schema_acceptable(database_state(engine),m,installed=True)
    utility=engine.utility();editor=engine.editor();tariff=engine.tariff();workbench=engine.workbench();planning=engine.planning();previous.verify_unrelated(m,engine)
    return dict(ok=True,phase='semantic_acceptance_passed',database=schema,utility=utility,editor=editor,tariff=tariff,workbench=workbench,planning=planning,
        production_changed=False,longer_observation_complete=False)


def deploy(m,engine,state):
    require(not (state/'compose.before.json').exists(),'previous_attempt_exists_use_rollback')
    record=dict(ok=False,production_changed=False,database_changed=False,site_activation=False,
                schema_additive_retained_on_rollback=True)
    record['preflight']=preflight(m,engine)
    if record['preflight']['can_deploy_now'] is not True:
        raise guard.ReleaseError('active_control_cycle',details=record['preflight'].get('quiet'))
    compose=Path(m['compose_file']);raw=compose.read_bytes();updated=promoted(raw,m);meta=compose.stat()
    metadata=dict(mode=stat.S_IMODE(meta.st_mode),uid=meta.st_uid,gid=meta.st_gid)
    before={name:engine.inspect(info['container']) for name,info in m['services'].items()}
    dump=engine.backup_schema()
    guard.atomic(state/'compose.before.json',raw);guard.atomic(state/'hc-schema.before.dump',dump)
    guard.write_json(state/'compose-meta.json',metadata);guard.write_json(state/'database.before.json',record['preflight']['database'])
    record['backup']=dict(scope='compose_and_hc_schema_additive_archive',sha256=guard.digest(dump),bytes=len(dump),
        compose_sha256=guard.digest(raw));guard.write_json(state/'transaction.json',record)
    engine.quiet();require(guard.digest(compose.read_bytes())==m['compose_sha256'],'compose_changed_during_backup')
    try:
        record.update(production_changed=True,phase='adding_joint_archive_schema');guard.write_json(state/'transaction.json',record)
        initial=database_state(engine)
        schema_acceptable(initial,m,installed=None)
        if not initial['tables'][0]['present']:engine.migrate()
        record['database_changed']=not initial['tables'][0]['present']
        guard.write_json(state/'transaction.json',record)
        schema_acceptable(database_state(engine),m,installed=True)
        engine.quiet();require(guard.digest(compose.read_bytes())==m['compose_sha256'],'compose_changed_during_migration')
        record['phase']='updating_two_services';guard.write_json(state/'transaction.json',record)
        guard.atomic(compose,updated,**metadata);engine.up(compose,list(m['services']))
        for service,info in m['services'].items():
            current=engine.inspect(info['container'])
            if service=='backend':compatible(before[service],current)
            else:previous.compatible(before[service],current)
        accepted=verify(m,engine)
        record.update(accepted);record.update(production_changed=True)
        guard.write_json(state/'transaction.json',record);return record
    except Exception:
        record['phase']='failed'
        record['schema_additive_retained_on_rollback']=True
        guard.write_json(state/'transaction.json',record)
        try:rollback(m,engine,state);record['rolled_back']=True
        except Exception:record['rollback_failed']=True
        guard.write_json(state/'transaction.json',record);raise


def rollback(m,engine,state):
    compose=Path(m['compose_file']);raw=(state/'compose.before.json').read_bytes()
    require(guard.digest(compose.read_bytes()) in (m['compose_sha256'],m['promoted_compose_sha256']),'concurrent_compose_edit_preserved')
    require(guard.digest(raw)==m['compose_sha256'],'backup_changed')
    metadata=json.loads((state/'compose-meta.json').read_text())
    engine.quiet();before={name:engine.inspect(info['container']) for name,info in m['services'].items()}
    guard.atomic(compose,raw,**metadata);engine.up(compose,list(m['services']))
    for service,info in m['services'].items():
        current=engine.inspect(info['container'])
        require(current['Image']==info['previous_image_id'],'rollback_image_mismatch')
        require(current['State'].get('Health',{}).get('Status')=='healthy','rollback_unhealthy')
        if service=='backend':compatible(before[service],current,rollback=True)
        else:previous.compatible(before[service],current)
    engine.sources('homecontrol-backend',m['previous_backend_sources']);engine.probes('homecontrol-backend')
    engine.site_disabled('homecontrol-backend');engine.utility();previous.verify_unrelated(m,engine)
    result=dict(ok=True,rolled_back=True,production_changed=True,schema_additive_retained_on_rollback=True)
    guard.write_json(state/'rollback.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','deploy','rollback','verify'],nargs='?',default='preflight')
    parser.add_argument('--structure-only',action='store_true');parser.add_argument('--accept-maintenance-window',action='store_true')
    args=parser.parse_args()
    try:
        require(not args.structure_only or args.action=='preflight','structure_only_is_read_only')
        if args.action=='preflight' and not args.structure_only:require(os.geteuid()==0,'root_required_for_protected_env_preflight')
        m=manifest();engine=Engine()
        if args.action=='preflight':result=preflight(m,engine,structure_only=args.structure_only)
        elif args.action=='verify':result=verify(m,engine)
        else:
            require(os.geteuid()==0,'root_required_for_deployment');require(args.accept_maintenance_window,'maintenance_window_required')
            require(not STATE.is_symlink(),'state_symlink');STATE.mkdir(mode=0o700,exist_ok=True)
            info=STATE.stat();require(info.st_uid==0 and stat.S_IMODE(info.st_mode)==0o700,'unsafe_state_permissions')
            fd=os.open(STATE/'release.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=deploy(m,engine,STATE) if args.action=='deploy' else rollback(m,engine,STATE)
            finally:os.close(fd)
        print(json.dumps(result));return 0
    except Exception as error:
        result=dict(ok=False,action=args.action,error=str(error) if isinstance(error,guard.ReleaseError) else type(error).__name__)
        if isinstance(error,guard.ReleaseError) and error.details is not None:result['details']=error.details
        print(json.dumps(result));return 2


if __name__=='__main__':raise SystemExit(main())
