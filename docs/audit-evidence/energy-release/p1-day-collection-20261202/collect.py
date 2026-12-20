"""One reviewed UTC day, append only; root-operated, no credential or scheduler."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
from datetime import datetime

HERE = Path(__file__).resolve().parent
PARENT = HERE.with_name('tariff-costs-20261202')
spec = importlib.util.spec_from_file_location('accepted_tariff_release', PARENT/'release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
guard = release.guard
require = guard.require
ROLE = 'hc_p1_day_once_20261202'
STATE = Path('/srv/docker/homecontrol/maintenance/p1-day-collection-20261202-state')
IMAGE = 'sha256:45b265689ceddf0bc94bc8d46d17a7ff4a34984a28e77763241e8d96c219ace8'
PIN = 'fb9b0304df026356040e049e770da336f6499c7d5b20f7fe8073c5b9d9c4ba23'
PLAN = '22462a2b67d7e7e884c28aafe723cd1f94809a1aacd5737ac117f1836dd82f47'
SOURCE = 'esp-p1-1'
START = '2026-12-01T00:00:00Z'
END = '2026-12-02T00:00:00Z'


def canonical(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def literal(value):
    """Dollar-quoted SQL text; input never becomes executable SQL."""
    require(isinstance(value, str) and '\0' not in value, 'invalid_sql_text')
    index = 0
    while True:
        delimiter = '$hc_text_' + str(index) + '$'
        if delimiter not in value:
            return delimiter + value + delimiter
        index += 1


def validate(snapshot):
    require(snapshot.get('ok') is True, 'snapshot_failed')
    require(snapshot['plan']['plan_sha256'] == PLAN, 'plan_changed')
    require(canonical(snapshot['plan']['plan']) == PLAN, 'plan_integrity')
    report = snapshot['report']
    require((report['source_id'], report['bucket_start'], report['bucket_end']) == (SOURCE, START, END), 'day_changed')
    require(snapshot['artifact_sha256'] == PIN and canonical(report) == PIN, 'reviewed_artifact_changed')
    require(len(json.dumps(report).encode()) <= 250000, 'document_limit')
    return report


def append_sql(report):
    """CREATE/GRANT/SET ROLE/INSERT/REVOKE/DROP all share one transaction.

    The NOLOGIN role has no lifetime outside the transaction. Existing roles
    are never reused; collision or any failure rolls back the complete operation.
    """
    validate(dict(ok=True, plan=json.loads((HERE/'readonly-preview.json').read_text())['plan'], report=report, artifact_sha256=PIN))
    return f"""begin;
set local lock_timeout='1500ms'; set local statement_timeout='5s';
select pg_advisory_xact_lock(20261202, 1);
create role {ROLE} nologin noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema hc to {ROLE};
grant select,insert on hc.energy_tariff_p1_day to {ROLE};
set local role {ROLE};
do $$ begin
 if current_user <> '{ROLE}' then raise exception 'writer_role_mismatch'; end if;
end $$;
insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document)
values ({literal(SOURCE)}, {literal(START)}::timestamptz, {literal(PIN)}, {literal(json.dumps(report, ensure_ascii=False))}::jsonb)
on conflict(source_id,bucket_start,artifact_sha256) do nothing;
select json_build_object('document',document,'artifact_sha256',artifact_sha256)
from hc.energy_tariff_p1_day where source_id={literal(SOURCE)}
and bucket_start={literal(START)}::timestamptz and artifact_sha256={literal(PIN)};
reset role;
revoke select,insert on hc.energy_tariff_p1_day from {ROLE};
revoke usage on schema hc from {ROLE};
drop role {ROLE};
commit;
"""


class Engine(release.Engine):
    def snapshot(self, *, stored=False):
        code = """import json,os
from psycopg.rows import dict_row
from db_runtime import DatabaseRuntime
from energy_tariff_collection import DayCollection
from energy_tariff_annual_store import P1DayCollector,P1DayArtifacts
from energy_tariff_annual import make_manifest
from energy_tariff_model import _hash
conn=lambda:DatabaseRuntime(os.environ['DATABASE_URL']).conn(dict_row)
plan=DayCollection(None,None).plan(%r,%r,%r)
report=P1DayCollector(conn).snapshot(%r,%r)
""" % (SOURCE, START, END, SOURCE, START)
        if stored:
            code += "\nreport=P1DayArtifacts(conn).read(make_manifest(%r,%r,%r,{%r:%r}))[0]\n" % (SOURCE, START, END, START, PIN)
        code += "\nprint(json.dumps(dict(ok=True,plan=plan,report=report,artifact_sha256=_hash(report),production_changed=False)))"
        return json.loads(guard.command(['docker','exec','--user','1000','homecontrol-backend','python','-B','-c',code],timeout=30))

    def runtime(self):
        rows = guard.command(['docker','ps','-q']).decode().split()
        require(bool(rows), 'containers_missing')
        data=json.loads(guard.command(['docker','inspect',*rows]))
        return {r['Name']:dict(id=r['Id'],image=r['Image'],started=r['State']['StartedAt'],restarts=r['RestartCount']) for r in data}


def preflight(engine):
    for package in (guard.HERE, release.BASE, PARENT):
        guard.seal(package)
    require(engine.inspect('homecontrol-backend')['Image'] == IMAGE, 'backend_image_changed')
    require(engine.inspect('homecontrol-backend')['State'].get('Health',{}).get('Status') == 'healthy', 'backend_unhealthy')
    # Sealed release schema and all deployed backend file hashes, no app import.
    manifest=json.loads((PARENT/'release-manifest.json').read_text())
    engine.sources('homecontrol-backend', manifest['backend_sources'])
    release.schema_guard.validate(release.database_state(engine), True)
    state=engine.sql("select json_build_object('temporary_role_exists',exists(select 1 from pg_roles where rolname='"+ROLE+"'))")
    require(state['temporary_role_exists'] is False, 'temporary_role_collision')
    report=validate(engine.snapshot())
    return dict(ok=True,plan_sha256=PLAN,artifact_sha256=PIN,source=SOURCE,start=START,end=END,
                rows=report['rows_examined'],segments=len(report['segments']),issues=report['issues'],
                production_changed=False,requires_root_for_apply=True)


def state_lock():
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not STATE.is_symlink() and STATE.stat().st_uid == 0 and STATE.stat().st_mode & 0o077 == 0, 'unsafe_state_directory')
    return os.open(STATE/'lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)


def apply(engine, *, accepted, expected_plan):
    require(os.geteuid() == 0, 'root_required')
    require(accepted and expected_plan == PLAN, 'explicit_reviewed_plan_required')
    guard.seal(HERE)
    fd=state_lock()
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        check=preflight(engine)
        before=engine.runtime()
        compose=Path(json.loads((PARENT/'release-manifest.json').read_text())['compose_file'])
        compose_hash=guard.digest(compose.read_bytes())
        report=validate(engine.snapshot())
        # Durable reviewed intent is written BEFORE the atomic append. A crash
        # after commit is reconciled by idempotent retry of the exact same pin.
        guard.write_json(STATE/'intent.json',dict(preflight=check,artifact_sha256=PIN))
        stored=engine.sql(append_sql(report),readonly=False)
        require(stored and stored['artifact_sha256']==PIN and canonical(stored['document'])==PIN, 'write_readback_failed')
        guard.write_json(STATE/'append-committed.json',dict(artifact_sha256=PIN,post_verification_complete=False))
        validate(engine.snapshot(stored=True))
        require(before == engine.runtime(), 'containers_changed')
        require(compose_hash == guard.digest(compose.read_bytes()), 'compose_changed')
        role=engine.sql("select json_build_object('absent',not exists(select 1 from pg_roles where rolname='"+ROLE+"'))")
        require(role['absent'] is True, 'temporary_role_remains')
        receipt=dict(ok=True,phase='pinned_day_readback_passed',production_changed=True,
                     append_only=True,idempotent=True,artifact_sha256=PIN,plan_sha256=PLAN,
                     source=SOURCE,start=START,end=END,partial=True,rows=report['rows_examined'],
                     covered_seconds=sum((datetime.fromisoformat(s['end'].replace('Z','+00:00'))-datetime.fromisoformat(s['start'].replace('Z','+00:00'))).total_seconds() for s in report['segments']),
                     segments=len(report['segments']),issues=report['issues'],temporary_role_removed=True,
                     containers_unchanged=True,compose_unchanged=True,automatic_collection_enabled=False,
                     tariff_written=False,energy_commands_issued=False)
        guard.write_json(STATE/'receipt.json',receipt)
        return receipt
    finally:
        os.close(fd)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','apply'],nargs='?',default='preflight')
    parser.add_argument('--accept-write',action='store_true')
    parser.add_argument('--plan-sha256')
    args=parser.parse_args(argv)
    try:
        if args.action=='apply':
            result=apply(Engine(),accepted=args.accept_write,expected_plan=args.plan_sha256)
        else:
            guard.seal(HERE)
            result=preflight(Engine())
        print(json.dumps(result));return 0
    except Exception as error:
        # No SQL, DB connection parameters or command stderr is exposed.
        print(json.dumps(dict(ok=False,action=args.action,error=str(error) if isinstance(error,guard.ReleaseError) else type(error).__name__,retry_same_pin_safe=True)))
        return 1


if __name__=='__main__':
    sys.exit(main())
