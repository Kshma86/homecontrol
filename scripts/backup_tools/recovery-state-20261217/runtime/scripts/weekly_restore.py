"""Pinned router archive restore and database rehearsal, isolated entirely in RAM."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from backup_protocol import sha256
from restore_archive import prepare_database

GIB = 1024 ** 3

def database_probe(dump, run=subprocess.run):
    image = run(['docker', 'inspect', '--format', '{{.Image}}', 'homecontrol-postgres'],
                check=True, capture_output=True, text=True, timeout=30).stdout.strip()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}', image):
        raise ValueError('No pinned local PostgreSQL image')
    name = 'hc-weekly-restore-' + uuid.uuid4().hex
    command = """set -eu
initdb -D "$PGDATA/proof-db" -A trust >/dev/null
pg_ctl -D "$PGDATA/proof-db" -o '-h "" -k /tmp -p 55432' -w start >/dev/null
trap 'pg_ctl -D "$PGDATA/proof-db" -m immediate stop >/dev/null' EXIT
createdb -h /tmp -p 55432 restore_proof
pg_restore --exit-on-error --no-owner --no-privileges -h /tmp -p 55432 -d restore_proof
psql -h /tmp -p 55432 -d restore_proof -v ON_ERROR_STOP=1 -Atc "select json_build_object('hc_tables',(select count(*) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='hc' and c.relkind in ('r','p')),'entities',(select count(*) from hc.entity))"
"""
    try:
        with Path(dump).open('rb') as source:
            result = run(['docker', 'run', '--rm', '--pull', 'never', '--name', name,
                          '--label', 'org.homecontrol.purpose=weekly-restore',
                          '--network', 'none', '--read-only', '--user', 'postgres',
                          '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                          '--memory', '8g', '--memory-swap', '8g',
                          '--tmpfs', '/tmp:rw,size=64m',
                          '--tmpfs', '/var/lib/postgresql/data:rw,size=8g,mode=1777',
                          '-i', image, 'timeout', '1800', 'bash', '-c', command],
                         stdin=source, check=True, capture_output=True, text=True, timeout=1860)
        proof = json.loads(result.stdout.strip())
        if not isinstance(proof.get('hc_tables'), int) or proof['hc_tables'] < 1 or not isinstance(proof.get('entities'), int):
            raise ValueError('Restored database has no valid HC schema')
        return proof
    finally:
        run(['docker', 'rm', '-f', name], check=False, capture_output=True, timeout=30)

def restore_proof(repo, snapshot_id, archive, receipt, *, run=subprocess.run, work_root=Path('/dev/shm')):
    if not re.fullmatch(r'[0-9a-f]{64}', snapshot_id):
        raise ValueError('A pinned full snapshot ID is required')
    archive = Path(archive).resolve(strict=True)
    if receipt.get('completed') is not True or receipt.get('name') != archive.name or not re.fullmatch(r'[0-9a-f]{64}', str(receipt.get('sha256', ''))):
        raise ValueError('A verified archive receipt is required')
    needed = archive.stat().st_size * 3 + GIB // 2
    available = next((int(line.split()[1]) * 1024 for line in Path('/proc/meminfo').read_text().splitlines()
                      if line.startswith('MemAvailable:')), 0)
    if shutil.disk_usage(work_root).free < needed or available < needed + 9 * GIB:
        raise RuntimeError('Insufficient RAM for isolated restore proof')
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='hc-weekly-restore-', dir=work_root) as temporary:
        work = Path(temporary)
        restored_root = work / 'restored'; restored_root.mkdir()
        repo.restore(snapshot_id, restored_root, include=str(archive))
        restored = restored_root / archive.relative_to('/')
        if not restored.is_file() or restored.is_symlink() or sha256(restored) != receipt['sha256']:
            raise ValueError('Restored archive does not match the completed backup')
        selected = prepare_database(restored, work / 'database')
        if selected['archive_sha256'] != receipt['sha256']:
            raise ValueError('Selected database belongs to a different archive')
        from runtime_configs import stage_archive
        key=Path(os.environ.get('HC_RUNTIME_CONFIG_IDENTITY','/srv/docker/homecontrol/infra/ssh/homecontrol-secrets-age-key.txt'))
        configs=stage_archive(restored,key,work/'runtime-configs',required=bool(receipt.get('coverage',{}).get('include_runtime_configs')))
        from host_state import stage_archive as stage_host_state
        host_state=stage_host_state(restored,key,work/'host-state',required=bool(receipt.get('coverage',{}).get('include_host_state')))
        from recovery_state import stage_archive as stage_recovery_state
        recovery_state=stage_recovery_state(restored,key,work/'recovery-state',required=bool(receipt.get('coverage',{}).get('include_recovery_state')))
        database = database_probe(selected['dump'], run=run)
    return {'ok': True, 'snapshot_id': snapshot_id, 'archive_sha256': receipt['sha256'],
            'archive': archive.name, 'archive_checksums': 'verified',
            'database': 'restore_verified', 'database_counts': database,
            'runtime_configs': {k:v for k,v in configs.items() if k!='plan'},
            'host_state': {k:v for k,v in host_state.items() if k!='plan'},
            'recovery_state': recovery_state,
            'temporary_storage': 'ram', 'production_database_changed': False,
            'seconds': round(time.monotonic() - started, 3)}
