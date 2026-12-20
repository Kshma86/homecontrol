"""Consumer constraint drafts: root preflight, additive migration, two-image release."""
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
STATE=Path('/srv/docker/homecontrol/maintenance/consumer-constraints-20261202-state')
PATCH={'ENERGY_CONSUMER_DRAFTS_ENABLED':'1','ENERGY_CONSUMER_OPERATOR_MODE':'legacy_shared'}
COLUMNS=['entity_id','revision','base_revision','document','document_sha256','actor','reason','request_id','created_at']
TYPES=['bigint','integer','integer','jsonb','text','text','text','uuid','timestamp with time zone']

DATABASE_SQL="""select json_build_object(
 'version',current_setting('server_version_num')::int/10000,
 'table_present',c.oid is not null,'function_present',p.oid is not null,
 'columns',(select json_agg(a.attname order by a.attnum) from pg_attribute a where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped),
 'types',(select json_agg(format_type(a.atttypid,a.atttypmod) order by a.attnum) from pg_attribute a where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped),
 'all_not_null',(select bool_and(a.attnotnull) from pg_attribute a where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped),
 'primary_key',exists(select 1 from pg_constraint where conrelid=c.oid and contype='p' and pg_get_constraintdef(oid)='PRIMARY KEY (entity_id, revision)'),
 'request_unique',exists(select 1 from pg_constraint where conrelid=c.oid and contype='u' and pg_get_constraintdef(oid)='UNIQUE (entity_id, request_id)'),
 'entity_fk',exists(select 1 from pg_constraint where conrelid=c.oid and contype='f' and confrelid='hc.entity'::regclass and confdeltype='r' and pg_get_constraintdef(oid)='FOREIGN KEY (entity_id) REFERENCES hc.entity(id) ON DELETE RESTRICT'),
 'checks',(select count(*) from pg_constraint where conrelid=c.oid and contype='c'),
 'trigger_valid',exists(select 1 from pg_trigger where tgrelid=c.oid and tgfoid=p.oid and not tgisinternal and tgenabled='O' and tgtype=58),
 'function_body',p.prosrc,'function_not_definer',not p.prosecdef,
 'runtime_not_owner',c.relowner<> (select oid from pg_roles where rolname='hc_app') and p.proowner<> (select oid from pg_roles where rolname='hc_app'),
 'runtime_append_only',has_table_privilege('hc_app',c.oid,'SELECT') and has_table_privilege('hc_app',c.oid,'INSERT')
    and not has_table_privilege('hc_app',c.oid,'UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'),
 'public_revoked',not exists(select 1 from aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) where grantee=0))
from (select to_regclass('hc.energy_consumer_constraint_revision') as id) i
left join pg_class c on c.oid=i.id
left join pg_proc p on p.oid=to_regprocedure('hc.energy_constraint_history_immutable()')"""


def manifest():
    for package in (guard.HERE,BASE,HERE):guard.seal(package)
    status=json.loads((HERE/'release-status.json').read_text())
    require(status.get('artifact_checks_passed') is True,'artifact_checks_not_passed')
    require(status.get('manifest_sha256')==guard.digest((HERE/'release-manifest.json').read_bytes()),'artifact_manifest_mismatch')
    return json.loads((HERE/'release-manifest.json').read_text())


def promoted(raw,m):
    require(guard.digest(raw)==m['compose_sha256'],'compose_changed')
    require(m['environment_patch']==PATCH,'unexpected_environment_patch')
    model=json.loads(raw);backend=model['services']['backend']
    require(isinstance(backend.get('environment',{}),dict),'environment_shape')
    require(not any(k in backend.get('environment',{}) for k in (*PATCH,'ENERGY_CONSUMER_PUBLIC_ORIGIN')),'operator_config_already_present')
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


def migration_sql():
    body=(HERE/'payload/db/consumer_constraint_drafts.sql').read_text()
    grants=(HERE/'payload/db/consumer_constraint_runtime_grant.sql').read_text()
    return "BEGIN;SET LOCAL lock_timeout='3s';SET LOCAL statement_timeout='10s';SELECT pg_advisory_xact_lock(764040);\n"+body+'\n'+grants+'\nCOMMIT;'


def database_state(engine):
    data=engine.sql(DATABASE_SQL)
    require(isinstance(data,dict),'database_state_unavailable')
    body=data.pop('function_body',None)
    data['function_sha256']=guard.digest(body.encode()) if isinstance(body,str) else None
    return data


def schema_acceptable(data,m,*,installed):
    require(data.get('version')==16,'postgres_version_changed')
    if not installed:
        require(data.get('table_present') is False and data.get('function_present') is False,'constraint_schema_already_present')
        return data
    require(data.get('table_present') is True and data.get('function_present') is True,'constraint_schema_missing')
    require(data.get('columns')==COLUMNS and data.get('types')==TYPES,'constraint_schema_shape_changed')
    require(data.get('checks')==6 and data.get('function_sha256')==m['immutable_function_sha256'],'constraint_schema_definition_changed')
    for key in ('all_not_null','primary_key','request_unique','entity_fk','trigger_valid',
                'function_not_definer','runtime_not_owner','runtime_append_only','public_revoked'):
        require(data.get(key) is True,'constraint_schema_guard_failed: '+key)
    return data


class Engine(previous.Engine):
    def backup_schema(self):
        raw=self.database(lambda u,d:['pg_dump','-U',u,'-d',d,'-Fc','--schema-only','--schema=hc'],timeout=120)
        require(len(raw)>0,'schema_backup_empty')
        self.database(lambda u,d:['pg_restore','--list'],data=raw)
        return raw

    def migrate(self):self.sql(migration_sql(),readonly=False)
    def utility(self):return previous.semantic_probe(self)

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
        if service=='backend':require(not any(key in actual for key in (*PATCH,'ENERGY_CONSUMER_PUBLIC_ORIGIN')),'operator_config_already_present')
    previous.verify_unrelated(m,engine)
    ingest=engine.inspect('homecontrol-ingest')
    require(ingest['Id']==m['ingest_container_id'] and ingest['Image']==m['ingest_image_id'],'ingest_changed')
    engine.sources('homecontrol-backend',m['previous_backend_sources'])
    engine.probes('homecontrol-backend');engine.site_disabled('homecontrol-backend')
    utility=engine.utility()  # Check the numeric Utility gate BEFORE touching production.
    database=schema_acceptable(database_state(engine),m,installed=False)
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
    utility=engine.utility();editor=engine.editor();previous.verify_unrelated(m,engine)
    return dict(ok=True,phase='semantic_acceptance_passed',database=schema,utility=utility,editor=editor,
        production_changed=False,longer_observation_complete=False)


def deploy(m,engine,state):
    require(not (state/'compose.before.json').exists(),'previous_attempt_exists_use_rollback')
    record=dict(ok=False,production_changed=False,database_changed=False,site_activation=False,
                schema_additive_retained_on_rollback=True)
    record['preflight']=preflight(m,engine)
    require(record['preflight']['can_deploy_now'] is True,'active_control_cycle')
    compose=Path(m['compose_file']);raw=compose.read_bytes();updated=promoted(raw,m);meta=compose.stat()
    metadata=dict(mode=stat.S_IMODE(meta.st_mode),uid=meta.st_uid,gid=meta.st_gid)
    before={name:engine.inspect(info['container']) for name,info in m['services'].items()}
    dump=engine.backup_schema()
    guard.atomic(state/'compose.before.json',raw);guard.atomic(state/'hc-schema.before.dump',dump)
    guard.write_json(state/'compose-meta.json',metadata);guard.write_json(state/'database.before.json',record['preflight']['database'])
    record['backup']=dict(scope='compose_and_hc_schema_only_no_existing_data_changed',sha256=guard.digest(dump),bytes=len(dump),
        compose_sha256=guard.digest(raw));guard.write_json(state/'transaction.json',record)
    engine.quiet();require(guard.digest(compose.read_bytes())==m['compose_sha256'],'compose_changed_during_backup')
    try:
        record.update(production_changed=True,phase='applying_additive_schema');guard.write_json(state/'transaction.json',record)
        engine.migrate();record['database_changed']=True
        schema_acceptable(database_state(engine),m,installed=True)
        engine.quiet();require(guard.digest(compose.read_bytes())==m['compose_sha256'],'compose_changed_during_migration')
        record['phase']='updating_two_services';guard.write_json(state/'transaction.json',record)
        guard.atomic(compose,updated,**metadata);engine.up(compose,['backend','frontend'])
        for service,info in m['services'].items():
            current=engine.inspect(info['container'])
            if service=='backend':compatible(before[service],current)
            else:previous.compatible(before[service],current)
        accepted=verify(m,engine)
        record.update(accepted);record.update(production_changed=True,database_changed=True)
        guard.write_json(state/'transaction.json',record);return record
    except Exception:
        record['phase']='failed'
        try:record['database_changed']=database_state(engine).get('table_present') is True
        except Exception:record['database_changed']=None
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
    guard.atomic(compose,raw,**metadata);engine.up(compose,['backend','frontend'])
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
