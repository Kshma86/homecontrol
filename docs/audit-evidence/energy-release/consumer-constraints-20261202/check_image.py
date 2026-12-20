"""Disposable PostgreSQL integration tests. No production DB/ports/env access."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import uuid

KIT = Path(__file__).resolve().parent
ROOT = KIT.parents[3]
PG = 'sha256:f992505e18f114c1e5102ac4dcf00f791b44462f6a423d899320f0bbf80e386f'
BACKEND = json.loads((KIT / 'release-manifest.json').read_text())['services']['backend']['candidate_image_id']
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--payload', type=Path, default=KIT / 'payload')
args = parser.parse_args()
OUT = args.output.resolve()
PAYLOAD = args.payload.resolve()
OUT.mkdir(parents=True, exist_ok=False)
prefix = 'hc-constraints-lab-' + uuid.uuid4().hex[:8]
network, database = prefix + '-net', prefix + '-db'
containers = []
network_created = False
report = {'ok': False, 'production_changed': False, 'database': 'isolated PostgreSQL 16 tmpfs'}


def command(args, data=None, timeout=90):
    result = subprocess.run(list(map(str, args)), input=data, capture_output=True, timeout=timeout)
    if result.returncode:
        (OUT / 'last-error.log').write_bytes(result.stdout + result.stderr)
        raise RuntimeError('Command failed: ' + str(args[:2]))
    return result.stdout


def snapshot():
    # No environment/configuration is read or persisted.
    items = [json.loads(line) for line in command(['docker', 'ps', '-a', '--format', 'json']).splitlines()]
    ids = [row['ID'] for row in items if any(service in row['Names'] for service in ('backend', 'frontend', 'ingest', 'growatt'))
           and not row['Names'].startswith('hc-constraints-lab-')]
    result = json.loads(command(['docker', 'inspect', *ids])) if ids else []
    return {row['Name']: {key: value for key, value in (
        ('Id', row['Id']), ('Image', row['Image']), ('RestartCount', row['RestartCount']),
        ('StartedAt', row['State']['StartedAt']))} for row in result}


def originals():
    selection = json.loads((ROOT / 'docs/audit-evidence/energy-development/dev02-04-20261129/source-selection.json').read_text())
    failures = [name for name, metadata in selection['files'].items()
                if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != metadata['sha256']]
    if failures:
        raise RuntimeError('Original source changed: ' + ','.join(failures))
    return len(selection['files'])


try:
    payload_hashes = {str(path.relative_to(PAYLOAD)): hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in sorted(PAYLOAD.rglob('*')) if path.is_file()}
    if payload_hashes != json.loads((KIT / 'payload-manifest.json').read_text()):
        raise RuntimeError('Payload hash mismatch')
    before = snapshot()
    count = originals()
    command(['docker', 'network', 'create', '--internal', network]); network_created = True
    command(['docker', 'create', '--pull', 'never', '--name', database, '--network', network,
        '--network-alias', 'db', '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
        '--user', '999:999', '--memory', '384m', '--cpus', '.5', '--pids-limit', '96',
        '--tmpfs', '/var/lib/postgresql/data:rw,nosuid,nodev,uid=999,gid=999,size=256m',
        '--tmpfs', '/var/run/postgresql:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--tmpfs', '/tmp:rw,nosuid,nodev,uid=999,gid=999,size=8m',
        '--env', 'POSTGRES_HOST_AUTH_METHOD=trust', '--env', 'POSTGRES_DB=constraints', PG])
    containers.append(database); command(['docker', 'start', database])
    for _ in range(120):
        probe = subprocess.run(['docker', 'exec', database, 'pg_isready', '-h', '127.0.0.1',
                                '-U', 'postgres', '-d', 'constraints'], capture_output=True)
        if probe.returncode == 0: break
        time.sleep(.25)
    else: raise RuntimeError('PostgreSQL readiness timeout')
    sql = (KIT / 'fixture.sql').read_text()
    sql += (PAYLOAD / 'db/consumer_constraint_drafts.sql').read_text()
    sql += '''
create role constraint_reader login;
grant usage on schema hc to constraint_reader;
grant select on hc.entity, hc.energy_consumer_constraint_revision to constraint_reader;
create role hc_app login noinherit nosuperuser nocreatedb nocreaterole noreplication nobypassrls;
grant usage on schema hc to hc_app;
grant select on all tables in schema hc to hc_app;
'''
    sql += (PAYLOAD / 'db/consumer_constraint_runtime_grant.sql').read_text()
    command(['docker', 'exec', '-i', database, 'psql', '-X', '-v', 'ON_ERROR_STOP=1',
             '-U', 'postgres', '-d', 'constraints'], sql.encode())
    tester = prefix + '-tests'
    command(['docker', 'create', '--pull', 'never', '--name', tester, '--network', network,
        '--workdir', '/app',
        '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
        '--user', '1000:1000', '--memory', '256m', '--cpus', '1', '--pids-limit', '64',
        '--tmpfs', '/tmp:rw,nosuid,nodev,size=16m',
        '--mount', f'type=bind,src={PAYLOAD}/backend/tests,dst=/app/tests,readonly',
        '--env', 'PYTHONPATH=/app', '--env', 'PYTHONDONTWRITEBYTECODE=1',
        '--env', 'LAB_DSN=host=db dbname=constraints user=postgres connect_timeout=3',
        '--entrypoint', 'python', BACKEND, '-B', '-m', 'unittest', 'discover',
        '-s', '/app/tests', '-v'])
    containers.append(tester)
    result = subprocess.run(['docker', 'start', '-a', tester], capture_output=True, timeout=120)
    logs = result.stdout + result.stderr
    (OUT / 'tests.log').write_bytes(logs)
    status = json.loads(command(['docker', 'inspect', tester]))[0]['State']['ExitCode']
    if status or result.returncode or b'\nOK\n' not in logs or b'skipped=' in logs:
        raise RuntimeError('Constraint tests failed, see tests.log')
    tests = int(re.search(rb'Ran (\d+) tests?', logs).group(1))
    after = snapshot()
    if before != after: raise RuntimeError('Production container drift')
    assert originals() == count
    report.update(ok=True, tests=tests, skipped=0, original_sources_verified=count,
                  application_containers_unchanged=True, before=before, after=after,
                  payload_sha256=payload_hashes)
finally:
    for name in reversed(containers):
        command(['docker', 'rm', '-f', name])
    if network_created: command(['docker', 'network', 'rm', network])
    report['lab_removed'] = True
    (OUT / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({key: value for key, value in report.items() if key not in ('before', 'after')}))
