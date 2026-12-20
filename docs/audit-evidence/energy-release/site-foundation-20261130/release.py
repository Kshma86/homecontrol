"""Explicit inactive Energy foundation release. Default preflight is read-only; deploy needs root and a window."""
import argparse,copy,fcntl,hashlib,io,json,os,re,stat,subprocess,tarfile,tempfile,time
from pathlib import Path

HERE=Path(__file__).resolve().parent
STATE=Path('/srv/docker/homecontrol/maintenance/site-foundation-20261130-state')
class ReleaseError(Exception):
    def __init__(self,message,*,details=None):
        super().__init__(message);self.details=details
def require(ok,message):
    if not ok:raise ReleaseError(message)
def digest(data):return hashlib.sha256(data).hexdigest()
def environment_difference(expected,actual):
    # Report names only, never credential values or their hashes.
    safe=lambda names:sorted({n if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',n) else '<nonstandard_name>' for n in names})
    return {'only_in_compose':safe(expected.keys()-actual.keys()),
            'only_in_runtime':safe(actual.keys()-expected.keys()),
            'different_values':safe(k for k in expected.keys()&actual.keys() if expected[k]!=actual[k])}
def command(args,*,data=None,timeout=120):
    p=subprocess.run(args,input=data,capture_output=True,timeout=timeout)
    if p.returncode:raise ReleaseError('command_failed: '+args[0])
    return p.stdout
def seal(here):
    for line in (here/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split('  ',1);relative=Path(name)
        require(not relative.is_absolute() and '..' not in relative.parts,'invalid_seal_path')
        p=here/relative;require(not p.is_symlink() and p.is_file() and digest(p.read_bytes())==expected,'package_changed: '+name)
def atomic(path,data,*,mode=0o600,uid=None,gid=None):
    require(not path.is_symlink(),'symlink_destination')
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb',closefd=False) as f:f.write(data);f.flush();os.fsync(fd)
        os.fchmod(fd,mode)
        if uid is not None:os.fchown(fd,uid,gid)
        os.replace(name,path)
        directory=os.open(path.parent,os.O_DIRECTORY);os.fsync(directory);os.close(directory)
    finally:
        os.close(fd)
        if os.path.exists(name):os.unlink(name)
def write_json(path,value):atomic(path,(json.dumps(value,indent=2)+'\n').encode())
def promotion(raw,manifest):
    require(digest(raw)==manifest['compose_sha256'],'compose_changed')
    updated=raw
    for svc,info in manifest['services'].items():
        old=('"image": "'+info['previous_ref']+'"').encode();new=('"image": "'+info['candidate_image_id']+'"').encode()
        require(updated.count(old)==1,'ambiguous_image: '+svc);updated=updated.replace(old,new,1)
    expected=json.loads(raw)
    for svc,info in manifest['services'].items():expected['services'][svc]['image']=info['candidate_image_id']
    require(json.loads(updated)==expected,'unexpected_compose_change')
    require(digest(updated)==manifest['promoted_compose_sha256'],'promotion_hash_mismatch')
    return updated
def public(container):
    return {k:container[k] for k in ('Id','Image','RestartCount')}
def compatible(before,after):
    for key in ('Cmd','Entrypoint','WorkingDir','User','Healthcheck'):
        require(before['Config'].get(key)==after['Config'].get(key),'container_config_drift: '+key)
    env=lambda v:dict(item.split('=',1) for item in v['Config'].get('Env',[]) if '=' in item)
    require(env(before)==env(after),'container_config_drift: Env')
    for key in ('NetworkMode','RestartPolicy','LogConfig'):
        require(before['HostConfig'].get(key)==after['HostConfig'].get(key),'host_config_drift: '+key)
    mounts=lambda v:sorted((m['Type'],m['Source'],m['Destination'],m['RW']) for m in v.get('Mounts',[]))
    require(mounts(before)==mounts(after),'mount_drift')

class Engine:
    def inspect(self,name):return json.loads(command(['docker','inspect',name]))[0]
    def image(self,name):return json.loads(command(['docker','image','inspect',name]))[0]
    def model(self,path,resolve=True):
        args=['docker','compose','-p','homecontrol','-f',str(path),'config','--format','json']
        if not resolve:args+=['--no-env-resolution','--no-interpolate']
        model=json.loads(command(args))
        if resolve:
            # `compose config` serializes literal $ as $$ for a Compose reload.
            # Docker inspect contains the actual values. Undo that serialization
            # once, after Compose has resolved raw/normal env files and overrides.
            for service in model['services'].values():
                for key,value in (service.get('environment') or {}).items():
                    if isinstance(value,str):service['environment'][key]=value.replace('$$','$')
        return model
    def database(self,args,*,data=None,timeout=120):
        row=self.inspect('homecontrol-postgres');env=dict(v.split('=',1) for v in row['Config']['Env'] if '=' in v)
        user=env.get('POSTGRES_USER','postgres');db=env.get('POSTGRES_DB','homecontrol')
        return command(['docker','exec','-i','--user','postgres','homecontrol-postgres',*args(user,db)],data=data,timeout=timeout)
    def sql(self,sql,*,readonly=True):
        text=('set default_transaction_read_only=on;set statement_timeout=7000;\n' if readonly else '')+sql
        raw=self.database(lambda u,d:['psql','-X','-A','-t','-v','ON_ERROR_STOP=1','-U',u,'-d',d],data=text.encode())
        lines=[line for line in raw.decode().splitlines() if line.startswith('{')]
        return json.loads(lines[-1]) if lines else None
    def quiet(self):
        value=self.sql("""select json_build_object('irrigation',(select count(*) from hc.irrigation_manual_session where status in ('running','starting','stop_failed')),
          'solar_pump',(select count(*) from hc.irrigation_solar_pump_run where stopped_at is null),
          'scheduler',(select count(*) from hc.scheduler_run where completed_at is null and status not in ('failed','cancelled','completed','skipped')),
          'power_sessions',(select count(*) from hc.power_wall_schedule_session where status='running'))""")
        require(value is not None and all(type(v) is int and v==0 for v in value.values()),'active_control_cycle')
        return value
    def up(self,path,services):
        command(['docker','compose','-p','homecontrol','-f',str(path),'up','-d','--no-deps','--no-build','--pull','never','--wait','--wait-timeout','120',*services],timeout=180)
    def stop(self,containers):command(['docker','stop','--time','25',*containers],timeout=90)
    def probes(self,container):
        code="import json,urllib.request;paths=['/health/ready','/health/workers'];print(json.dumps({p:urllib.request.urlopen('http://127.0.0.1:5000'+p,timeout=8).status for p in paths}))"
        result=json.loads(command(['docker','exec',container,'python','-B','-c',code]))
        require(all(v==200 for v in result.values()),'backend_not_ready')
    def sources(self,container,files):
        code='import hashlib,json;from pathlib import Path;files='+repr(files)+';print(json.dumps({n:hashlib.sha256(Path("/app",n).read_bytes()).hexdigest() for n in files}))'
        require(json.loads(command(['docker','exec',container,'python','-B','-c',code]))==files,'running_source_mismatch')
    def site_disabled(self,container):
        code="import json,urllib.request;paths=['energy-readiness','energy-power','energy-balance'];print(json.dumps({p:json.load(urllib.request.urlopen('http://127.0.0.1:5000/api/power-wall/'+p,timeout=8))['state'] for p in paths}))"
        states=json.loads(command(['docker','exec',container,'python','-B','-c',code]))
        require(set(states.values())=={'disabled'},'site_not_disabled')
    def frontend(self,container,expected):
        raw=command(['docker','exec',container,'wget','-q','-O','-','http://127.0.0.1:3000/index.html'])
        require(digest(raw)==expected,'served_frontend_index_mismatch')

def preflight(here=HERE,engine=None,structure_only=False):
    e=engine or Engine();m=json.loads((here/'release-manifest.json').read_text());seal(here)
    status=json.loads((here/'release-status.json').read_text());require(status.get('artifact_checks_passed') is True,'artifact_checks_not_passed')
    base=Path(m['compose_file']);promotion(base.read_bytes(),m)
    model=e.model(base,resolve=not structure_only);containers={};env_drift=[]
    for svc,info in m['services'].items():
        current=e.inspect(info['container']);containers[svc]=current
        require(current['Id']==info['baseline_container_id'] and current['Image']==info['previous_image_id'],'runtime_baseline_changed: '+svc)
        require(current['State'].get('Health',{}).get('Status')=='healthy','unhealthy_baseline: '+svc)
        require(e.image(info['previous_ref'])['Id']==info['previous_image_id'],'old_tag_moved')
        old=e.image(info['previous_image_id']);new=e.image(info['candidate_image_id'])
        require(old['Config']==new['Config'] and new['RootFS']['Layers'][:len(old['RootFS']['Layers'])]==old['RootFS']['Layers'],'image_config_changed')
        env=dict(x.split('=',1) for x in old['Config'].get('Env',[]) if '=' in x)
        for key,value in (model['services'][svc].get('environment') or {}).items():
            if value is None:env.pop(key,None)
            else:env[key]=str(value)
        actual=dict(x.split('=',1) for x in current['Config'].get('Env',[]) if '=' in x)
        require(not any(str(actual.get(k,'')).lower() in ('1','true','yes') for k in ('ENERGY_SITE_ENABLED','ENERGY_SITE_POWER_ENABLED','ENERGY_SITE_AGGREGATION_ENABLED','ENERGY_SITE_STORAGE_ENABLED')),'site_activation_requires_separate_release')
        if not structure_only and env!=actual:env_drift.append({'service':svc,**environment_difference(env,actual)})
        if info['role'] in m.get('previous_sources',{}):e.sources(info['container'],m['previous_sources'][info['role']])
    if env_drift:raise ReleaseError('resolved_environment_drift: '+','.join(v['service'] for v in env_drift),details={'environment_drift':env_drift})
    e.probes(m['services']['backend']['container'])
    database=e.sql("""select json_build_object('version',current_setting('server_version_num')::int/10000,
      'provenance_present',to_regclass('hc.utility_p1_provenance') is not null,
      'view_present',to_regclass('hc.utility_p1_sample_with_provenance') is not null,
      'site_absent',to_regclass('hc.energy_site_revision') is null and to_regclass('hc.energy_site_sample') is null
        and to_regclass('hc.energy_site_counter_rollup') is null and to_regclass('hc.energy_site_hour_rollup') is null,
      'parent_append_only',has_table_privilege('hc_app','hc.utility_p1_sample','SELECT,INSERT') and not has_table_privilege('hc_app','hc.utility_p1_sample','UPDATE,DELETE'),
      'source',(select source_id from hc.utility_p1_source where singleton),
      'samples',(select count(*) from hc.utility_p1_sample),'bytes',pg_total_relation_size('hc.utility_p1_sample'))""")
    require(database['version']==16 and database['provenance_present'] and database['view_present'] and database['site_absent'] and database['parent_append_only'],'unexpected_database_baseline')
    require(database['samples']<=250000,'database_exceeds_tested_rows')
    require(database['bytes']<=330956800,'database_exceeds_tested_storage')
    # Control-cycle status is returned separately; deploy must recheck immediately.
    try:quiet=e.quiet();can_deploy=True
    except ReleaseError:quiet=None;can_deploy=False
    return dict(ok=True,release=m['release'],manifest_sha256=digest((here/'release-manifest.json').read_bytes()),checked_at=time.time(),scope='structure_only' if structure_only else 'full_preflight',release_ready=not structure_only,protected_env_resolved=not structure_only,can_deploy_now=can_deploy and not structure_only,quiet=quiet,database=database,production_changed=False)

class Release:
    def __init__(self,here=HERE,state=STATE,engine=None,check=None):
        self.here=Path(here);self.state=Path(state);self.e=engine or Engine();self.m=json.loads((self.here/'release-manifest.json').read_text());self.compose=Path(self.m['compose_file']);self.check=check or (lambda:preflight(self.here,self.e));self.record={'ok':False,'production_changed':False,'schema_additive_retained_on_rollback':True}
    def save(self):write_json(self.state/'transaction.json',self.record)
    def replace(self,data):
        meta=json.loads((self.state/'compose-meta.json').read_text());atomic(self.compose,data,mode=meta['mode'],uid=meta['uid'],gid=meta['gid'])
    def verify(self,old=False):
        for svc,info in self.m['services'].items():
            c=self.e.inspect(info['container']);require(c['Image']==info['previous_image_id' if old else 'candidate_image_id'],'wrong_running_image')
            require(c['State'].get('Health',{}).get('Status')=='healthy','startup_not_healthy')
            compatible(self.before[svc],c)
            if not old and info['role'] in self.m['runtime_files']:self.e.sources(info['container'],self.m['runtime_files'][info['role']]['source'])
        self.e.probes(self.m['services']['backend']['container'])
        if not old:self.e.site_disabled(self.m['services']['backend']['container'])
        if not old and self.m.get('frontend_index_sha256'):self.e.frontend(self.m['services']['frontend']['container'],self.m['frontend_index_sha256'])
    def rollback(self):
        seal(self.here)
        require(digest(self.compose.read_bytes()) in (self.m['compose_sha256'],self.m['promoted_compose_sha256']),'compose_changed_during_release')
        old=(self.state/'compose.before.json').read_bytes();require(digest(old)==self.m['compose_sha256'],'backup_changed')
        for info in self.m['services'].values():require(self.e.image(info['previous_ref'])['Id']==info['previous_image_id'],'old_tag_moved')
        self.e.stop([i['container'] for i in self.m['services'].values() if i['role'] in ('backend','ingest')])
        self.replace(old);self.e.up(self.compose,['backend','hc_ingest','frontend']);self.verify(old=True)
        self.record.update(rolled_back=True,production_changed=True);self.save()
    def deploy(self):
        require(not (self.state/'compose.before.json').exists(),'previous_attempt_exists_use_rollback')
        self.record['preflight']=self.check();require(self.record['preflight'].get('release_ready') is True,'preflight_not_ready')
        self.e.quiet();self.before={svc:self.e.inspect(v['container']) for svc,v in self.m['services'].items()}
        raw=self.compose.read_bytes();updated=promotion(raw,self.m);info=self.compose.stat()
        write_json(self.state/'compose-meta.json',{'mode':stat.S_IMODE(info.st_mode),'uid':info.st_uid,'gid':info.st_gid})
        atomic(self.state/'compose.before.json',raw)
        # Store only runtime fields needed to verify rollback, without Env values.
        # Full before-state remains in memory for the automatic rollback below.
        dump=self.e.database(lambda u,d:['pg_dump','-U',u,'-d',d,'-Fc','--table=hc.utility_p1_*'],timeout=180)
        atomic(self.state/'p1.before.dump',dump)
        self.e.database(lambda u,d:['pg_restore','--list'],data=dump)
        self.record['backup']={'sha256':digest(dump),'bytes':len(dump),'scope':'hc.utility_p1_*'};self.save()
        self.e.quiet();require(digest(self.compose.read_bytes())==self.m['compose_sha256'],'compose_changed_during_backup')
        try:
            self.record['phase']='stopping';self.record['production_changed']=True;self.save()
            self.e.stop([self.m['services'][s]['container'] for s in ('backend','hc_ingest')])
            self.e.sql((self.here/self.m['migration']).read_text(),readonly=False)
            self.record['phase']='schema_applied';self.save()
            self.replace(updated)
            self.e.up(self.compose,['backend','hc_ingest','frontend']);self.verify()
            observed=self.e.sql("select json_build_object('newest',extract(epoch from max(received_at))) from hc.utility_p1_sample")['newest']
            confirmations=0;deadline=time.monotonic()+180
            while confirmations<3 and time.monotonic()<deadline:
                self.e.probes(self.m['services']['backend']['container'])
                value=self.e.sql("select json_build_object('newest',extract(epoch from max(s.received_at)),'with_sidecar',count(*)>0) from hc.utility_p1_sample s join hc.utility_p1_provenance p using(sample_id) where s.received_at>now()-interval '3 minutes'")
                if value['with_sidecar'] and value['newest'] is not None and float(value['newest'])>float(observed or 0):confirmations+=1;observed=value['newest']
                if confirmations<3:time.sleep(2)
            require(confirmations==3,'three_new_p1_records_not_observed')
            self.record.update(ok=True,phase='initial_acceptance_passed',p1_confirmations=confirmations,longer_observation_complete=False);self.save()
        except Exception:
            self.record['phase']='failed';self.save()
            try:self.rollback()
            except Exception:self.record['rollback_failed']=True;self.save()
            raise

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('preflight','deploy','rollback'),nargs='?',default='preflight');parser.add_argument('--accept-maintenance-window',action='store_true');parser.add_argument('--structure-only',action='store_true');args=parser.parse_args()
    try:
        require(args.action=='preflight' or not args.structure_only,'structure_only_is_read_only')
        if args.action=='preflight':print(json.dumps(preflight(structure_only=args.structure_only)));return 0
        require(os.geteuid()==0,'root_required_for_protected_backup_and_compose')
        require(args.accept_maintenance_window,'explicit_maintenance_window_required')
        require(not STATE.is_symlink(),'state_symlink');STATE.mkdir(mode=0o700,exist_ok=True)
        info=STATE.stat();require(info.st_uid==0 and stat.S_IMODE(info.st_mode)==0o700,'unsafe_state_permissions')
        fd=os.open(STATE/'release.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);r=Release()
            if args.action=='deploy':r.deploy()
            else:
                # Manual rollback uses the currently running runtime configuration;
                # comparisons remain exact, only the expected images differ.
                r.before={s:r.e.inspect(v['container']) for s,v in r.m['services'].items()};r.rollback()
            print(json.dumps(r.record));return 0
        finally:os.close(fd)
    except Exception as exc:
        # Raw Docker/Compose/driver output may contain credentials: never relay it.
        code=str(exc) if isinstance(exc,ReleaseError) else type(exc).__name__
        result={'ok':False,'release_ready':False,'error':code,'action':args.action}
        if isinstance(exc,ReleaseError) and exc.details is not None:result['details']=exc.details
        print(json.dumps(result));return 2
if __name__=='__main__':raise SystemExit(main())
