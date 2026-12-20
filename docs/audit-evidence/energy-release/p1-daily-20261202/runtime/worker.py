"""Bounded daily P1 evidence worker. No tariff, site or device commands."""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE=Path(__file__).resolve().parent
STATE=Path('/var/lib/homecontrol-p1-daily')
ROLE='hc_p1_daily_once'
spec=importlib.util.spec_from_file_location('daily_schema_guard',HERE/'schema_guard.py')
schema=importlib.util.module_from_spec(spec);spec.loader.exec_module(schema)


class Failure(Exception):pass


def require(ok,reason):
    if not ok:raise Failure(reason)


def digest(raw):return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return digest(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())


def day(value):
    require(type(value) is str and re.fullmatch(r'\d{4}-\d{2}-\d{2}T00:00:00Z',value) is not None,'invalid_utc_day')
    return datetime.strptime(value,'%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def instant(value):return value.astimezone(timezone.utc).strftime('%Y-%m-%dT00:00:00Z')


def next_day(value):return instant(day(value)+timedelta(days=1))


def planned_days(start,now,config):
    require(now.tzinfo is not None,'aware_clock_required')
    cursor=day(start)
    require(cursor>=day(config['start']),'cursor_before_start')
    require(1<=config['max_days_per_run']<=7 and config['grace_seconds']==3600,'invalid_limits')
    days=[]
    for _ in range(config['max_days_per_run']):
        if cursor+timedelta(days=1,seconds=config['grace_seconds'])>now:break
        days.append(instant(cursor));cursor+=timedelta(days=1)
    return days


def literal(value):
    require(type(value) is str and '\0' not in value,'invalid_sql_text')
    index=0
    while True:
        marker='$hc_daily_'+str(index)+'$'
        if marker not in value:return marker+value+marker
        index+=1


def validate(report,bucket,config,pin=None):
    require(type(report) is dict and report.get('source_id')==config['source'],'wrong_source')
    require(report.get('bucket_start')==bucket and report.get('bucket_end')==next_day(bucket),'wrong_period')
    require(len(json.dumps(report,ensure_ascii=False).encode())<=250000,'document_limit')
    sha=canonical(report)
    require(pin is None or pin==sha,'artifact_integrity')
    if bucket==config['start']:require(sha==config['seed_sha256'],'seed_pin_changed')
    return sha


def append_sql(report,bucket,pin,config):
    validate(report,bucket,config,pin)
    source=literal(config['source']);date=literal(bucket);sha=literal(pin)
    document=literal(json.dumps(report,ensure_ascii=False))
    return f'''begin;
set local lock_timeout='1500ms';set local statement_timeout='5s';
select pg_advisory_xact_lock(20261202,1);
create role {ROLE} nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema hc to {ROLE};
grant select,insert on hc.energy_tariff_p1_day to {ROLE};
set local role {ROLE};
insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document)
values({source},{date}::timestamptz,{sha},{document}::jsonb)
on conflict(source_id,bucket_start,artifact_sha256) do nothing;
select json_build_object('document',document,'artifact_sha256',artifact_sha256)
from hc.energy_tariff_p1_day where source_id={source} and bucket_start={date}::timestamptz and artifact_sha256={sha};
reset role;
revoke select,insert on hc.energy_tariff_p1_day from {ROLE};
revoke usage on schema hc from {ROLE};drop role {ROLE};commit;
'''


def command(args,data=None,timeout=60):
    result=subprocess.run(args,input=data,capture_output=True,timeout=timeout)
    require(result.returncode==0,'command_failed:'+Path(args[0]).name)
    return result.stdout


BACKEND_CODE='''import json,os,sys,hashlib
from pathlib import Path
p=json.load(sys.stdin)
assert all(hashlib.sha256(Path('/app',n).read_bytes()).hexdigest()==sha for n,sha in p['sources'].items())
from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
from energy_tariff_annual_store import P1DayCollector,P1DayArtifacts
from energy_tariff_annual import make_manifest,validate_day
from energy_tariff_collection import DayCollection
from energy_tariff_model import _hash
conn=lambda:DatabaseRuntime(os.environ['DATABASE_URL']).conn(dict_row)
DayCollection(None,None).plan(p['source'],p['day'],p['end'])
def checked(report):
 report=validate_day(report)
 assert report['source_id']==p['source'] and report['bucket_start']==p['day'] and report['bucket_end']==p['end']
 return dict(report=report,sha256=_hash(report))
if p['action']=='snapshot':result=checked(P1DayCollector(conn).snapshot(p['source'],p['day']))
elif p['action']=='validate':result=checked(p['report'])
elif p['action']=='read':result=checked(P1DayArtifacts(conn).read(make_manifest(p['source'],p['day'],p['end'],{p['day']:p['pin']}))[0])
elif p['action']=='existing':
 with conn() as db:
  db.execute('set transaction read only')
  db.execute("set local statement_timeout='3s'")
  rows=db.execute('select document,artifact_sha256 from hc.energy_tariff_p1_day where source_id=%s and bucket_start=%s order by artifact_sha256 limit 2',(p['source'],p['day'])).fetchall()
 result=[]
 for row in rows:
  item=checked(row['document']);assert item['sha256']==row['artifact_sha256'];result.append(item)
else:raise AssertionError('unknown_action')
print(json.dumps(result))
'''


class Engine:
    def __init__(self,config):self.config=config

    def inspect(self,name):return json.loads(command(['docker','inspect',name]))[0]

    def sql(self,sql,*,readonly=True):
        pg=self.inspect('homecontrol-postgres')
        env=dict(value.split('=',1) for value in pg['Config']['Env'] if '=' in value)
        args=['docker','exec','-i','--user','postgres','homecontrol-postgres','psql','-XAt','-v','ON_ERROR_STOP=1',
              '-U',env.get('POSTGRES_USER','postgres'),'-d',env.get('POSTGRES_DB','homecontrol')]
        prefix="set default_transaction_read_only=on;set statement_timeout='7s';\n" if readonly else ''
        lines=command(args,(prefix+sql).encode()).decode().splitlines()
        rows=[json.loads(line) for line in lines if line.startswith('{')]
        return rows[-1] if rows else None

    def backend(self,action,bucket,**extra):
        payload=dict(action=action,source=self.config['source'],day=bucket,end=next_day(bucket),sources=self.config['backend_sources'],**extra)
        return json.loads(command(['docker','exec','-i','--user','1000','homecontrol-backend','python','-B','-c',BACKEND_CODE],json.dumps(payload).encode()))

    def preflight(self):
        current=self.inspect('homecontrol-backend')
        require(current['State'].get('Health',{}).get('Status')=='healthy','backend_unhealthy')
        code="import hashlib,json;from pathlib import Path;p="+repr(self.config['backend_sources'])+";assert all(hashlib.sha256(Path('/app',n).read_bytes()).hexdigest()==v for n,v in p.items());print('ok')"
        command(['docker','exec','--user','1000','homecontrol-backend','python','-B','-c',code])
        try:schema.validate(schema.state(self),True)
        except ValueError:raise Failure('tariff_schema_changed') from None
        state=self.sql("select json_build_object('role_absent',not exists(select 1 from pg_roles where rolname='"+ROLE+"'))")
        require(state['role_absent'],'temporary_role_collision')
        return dict(ok=True,source_files_verified=len(self.config['backend_sources']),schema_verified=True)


def atomic(path,value):
    require(not path.is_symlink(),'symlink_state_file')
    fd,name=tempfile.mkstemp(prefix='.'+path.name+'.',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write((json.dumps(value,indent=2)+'\n').encode());stream.flush();os.fsync(stream.fileno())
        os.chmod(name,0o600);os.replace(name,path)
        directory=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:
        if os.path.exists(name):os.unlink(name)


def read(path):
    require(not path.is_symlink(),'symlink_state_file')
    return json.loads(path.read_text()) if path.exists() else None


def process(engine,config,state,now):
    """Caller holds private state lock. Pending pin survives ambiguous commit."""
    progress=read(state/'progress.json') or dict(next_day=config['start'])
    pending=read(state/'pending.json')
    require(not pending or pending['day']==progress['next_day'],'pending_cursor_mismatch')
    done=[]
    for bucket in planned_days(progress['next_day'],now,config):
        pending=read(state/'pending.json')
        inserted=False
        if pending:
            require(pending['day']==bucket,'pending_day_mismatch')
            report=pending['report'];pin=validate(report,bucket,config,pending['sha256'])
            engine.backend('validate',bucket,report=report)
        else:
            existing=engine.backend('existing',bucket)
            require(len(existing)<=1,'ambiguous_existing_day')
            item=existing[0] if existing else engine.backend('snapshot',bucket)
            report=item['report'];pin=validate(report,bucket,config,item['sha256'])
            atomic(state/'pending.json',dict(day=bucket,report=report,sha256=pin))
        # Exact pending pin is reused even if raw input changes after a crash.
        existing=engine.backend('existing',bucket)
        require(all(item['sha256']==pin for item in existing),'existing_pin_conflict')
        if not existing:
            stored=engine.sql(append_sql(report,bucket,pin,config),readonly=False)
            require(stored and stored['artifact_sha256']==pin and canonical(stored['document'])==pin,'append_readback_failed')
            inserted=True
        verified=engine.backend('read',bucket,pin=pin)
        validate(verified['report'],bucket,config,pin)
        # A leading midnight-crossing counter edge cannot prove consumption
        # within this UTC day. Match the annual assembler's boundary rule.
        coverage=sum((datetime.fromisoformat(s['end'].replace('Z','+00:00'))-datetime.fromisoformat(s['start'].replace('Z','+00:00'))).total_seconds()
                     for s in report['segments'] if datetime.fromisoformat(s['start'].replace('Z','+00:00'))>=day(bucket))
        record=dict(day=bucket,sha256=pin,rows=report['rows_examined'],segments=len(report['segments']),
                    covered_seconds=coverage,partial=coverage<86400,issues=report['issues'],
                    physical_balance_verified=False,inserted=inserted,checked_at=now.isoformat())
        atomic(state/(bucket[:10]+'.json'),record)
        # If interrupted here, DB lookup recovers the already stored exact pin.
        (state/'pending.json').unlink()
        progress=dict(next_day=next_day(bucket));atomic(state/'progress.json',progress)
        done.append(record)
    result=dict(ok=True,completed=done,next_day=progress['next_day'],remaining_backlog=bool(planned_days(progress['next_day'],now,config)),
                automatic_daily_collection=True,tariff_written=False,energy_commands_issued=False)
    atomic(state/'last-success.json',result)
    return result


def seal(root_only=False):
    expected=json.loads((HERE/'runtime-manifest.json').read_text())
    require(set(expected)=={'worker.py','schema_guard.py','schema-expected.json','config.json'},'runtime_manifest_files')
    for name,sha in expected.items():
        path=HERE/name
        require(not path.is_symlink() and digest(path.read_bytes())==sha,'runtime_integrity:'+name)
        if root_only:require(path.stat().st_uid==0 and not path.stat().st_mode & 0o022,'unsafe_runtime_owner')
    if root_only:
        require(HERE.stat().st_uid==0 and not HERE.stat().st_mode & 0o022,'unsafe_runtime_directory')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','run'],nargs='?',default='check')
    args=parser.parse_args(argv)
    try:
        writing=args.action=='run'
        if writing:require(os.geteuid()==0,'root_required')
        seal(root_only=writing)
        config=json.loads((HERE/'config.json').read_text());engine=Engine(config)
        check=engine.preflight()
        if not writing:
            seed=engine.backend('read',config['start'],pin=config['seed_sha256'])
            validate(seed['report'],config['start'],config,config['seed_sha256'])
            result=dict(**check,seed_pin_verified=True,production_changed=False)
        else:
            STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
            require(not STATE.is_symlink() and STATE.stat().st_uid==0 and not STATE.stat().st_mode & 0o077,'unsafe_state_directory')
            fd=os.open(STATE/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=process(engine,config,STATE,datetime.now(timezone.utc))
            finally:os.close(fd)
        print(json.dumps(result));return 0
    except Exception as error:
        result=dict(ok=False,error=str(error) if isinstance(error,Failure) else type(error).__name__,retry_same_pending_pin=True)
        # Detailed errors/DSNs/SQL stderr never enter the journal.
        print(json.dumps(result));return 1


if __name__=='__main__':raise SystemExit(main())
