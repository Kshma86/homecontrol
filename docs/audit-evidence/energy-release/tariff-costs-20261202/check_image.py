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
BACKEND = json.loads((KIT/'release-manifest.json').read_text())['services']['backend']['candidate_image_id']
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--payload', type=Path, default=KIT / 'payload')
args = parser.parse_args()
OUT = args.output.resolve()
PAYLOAD = args.payload.resolve()
OUT.mkdir(parents=True, exist_ok=False)
prefix = 'hc-tariff-release-image-' + uuid.uuid4().hex[:8]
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
           and not row['Names'].startswith('hc-tariff-release-image-')]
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
    fixture_hashes = json.loads((KIT / 'fixture-manifest.json').read_text())
    for name, expected in fixture_hashes.items():
        if hashlib.sha256((KIT / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError('Fixture hash mismatch')
    report['fixture_sha256'] = fixture_hashes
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
    import schema_guard
    class SQL:
        def sql(self,sql):
            raw=command(['docker','exec','-i',database,'psql','-X','-At','-v','ON_ERROR_STOP=1','-U','postgres','-d','constraints'],sql.encode()).decode()
            return json.loads([line for line in raw.splitlines() if line.startswith('{')][-1])
    sql='create schema hc; create role tariff_writer login; create role tariff_reader login; create role hc_app login noinherit; revoke create on database constraints from public; grant usage on schema hc to tariff_writer,tariff_reader,hc_app;'
    sql+=(KIT/'p1-fixture.sql').read_text()
    sql+=schema_guard.migration_sql()
    sql+='grant select,insert on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day,hc.energy_tariff_cost_result to tariff_writer;\ngrant select on hc.energy_tariff_snapshot,hc.energy_tariff_p1_day,hc.energy_tariff_cost_result to tariff_reader;\ngrant select on hc.utility_p1_sample_with_provenance to hc_app;\ncreate role hc_energy_materializer login noinherit; grant usage on schema hc to hc_energy_materializer;\ngrant select on hc.utility_p1_sample_with_provenance to hc_energy_materializer;\ngrant select,insert on hc.energy_tariff_p1_day to hc_energy_materializer;'
    command(['docker','exec','-i',database,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','constraints'],sql.encode())
    shape=schema_guard.state(SQL())
    for row in shape['tables']:
        assert row['present'] and row['owner_not_runtime'] and row['public_revoked'] and not row['runtime_mutate']
        assert row['runtime_select'] and row['runtime_insert']==(row['name']!='energy_tariff_p1_day')
    for row in shape['functions']:assert row['present'] and row['not_definer'] and row['owner_not_runtime'] and row['public_revoked']
    path=KIT/'schema-expected.json'
    if path.exists():assert json.loads(path.read_text())==shape
    else:path.write_text(json.dumps(shape,indent=2)+'\n')
    tester = prefix + '-tests'
    command(['docker', 'create', '--pull', 'never', '--name', tester, '--network', network,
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
    if status == 0:
        scale = re.search(rb'ANNUAL_SCALE_JSON=([^\n]+)', logs)
        if scale:
            (OUT / 'annual-scale.json').write_bytes(scale.group(1)+b'\n')
    if status or result.returncode or b'\nOK\n' not in logs or b'skipped=' in logs:
        raise RuntimeError('Tariff store tests failed, see tests.log')
    tests = int(re.search(rb'Ran (\d+) tests?', logs).group(1))
    after = snapshot()
    if before != after: raise RuntimeError('Production container drift')
    assert originals() == count
    report.update(ok=True, tests=tests, skipped=0, original_sources_verified=count,
                  application_containers_unchanged=True, before=before, after=after,
                  payload_sha256=payload_hashes,immutable_image_tested=True,runtime_source_overlay=False)
finally:
    for name in reversed(containers):
        command(['docker', 'rm', '-f', name])
    if network_created: command(['docker', 'network', 'rm', network])
    report['lab_removed'] = True
    (OUT / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({key: value for key, value in report.items() if key not in ('before', 'after')}))
