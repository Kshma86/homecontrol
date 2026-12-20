"""Backend/frontend-only Utility clock repair; preflight reads, deploy requires root."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
import stat
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.with_name('site-foundation-20261130')
spec = importlib.util.spec_from_file_location('foundation_guard', BASE / 'release.py')
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
STATE = Path('/srv/docker/homecontrol/maintenance/utility-clock-20261201-state')
require = guard.require


def manifest():
    guard.seal(BASE)
    guard.seal(HERE)
    return json.loads((HERE / 'release-manifest.json').read_text())


def preflight(m, engine):
    compose = Path(m['compose_file'])
    guard.promotion(compose.read_bytes(), m)
    model = engine.model(compose)
    for service, info in m['services'].items():
        current = engine.inspect(info['container'])
        require(current['Id'] == info['baseline_container_id'], 'runtime_baseline_changed')
        require(current['Image'] == info['previous_image_id'], 'baseline_image_changed')
        require(current['State'].get('Health', {}).get('Status') == 'healthy', 'unhealthy_baseline')
        old, new = engine.image(info['previous_image_id']), engine.image(info['candidate_image_id'])
        require(old['Config'] == new['Config'], 'image_config_changed')
        require(new['RootFS']['Layers'][:len(old['RootFS']['Layers'])] == old['RootFS']['Layers'], 'image_base_changed')
        expected = dict(v.split('=', 1) for v in old['Config'].get('Env', []) if '=' in v)
        for key, value in (model['services'][service].get('environment') or {}).items():
            if value is None:
                expected.pop(key, None)
            else:
                expected[key] = str(value)
        actual = dict(v.split('=', 1) for v in current['Config'].get('Env', []) if '=' in v)
        require(expected == actual, 'resolved_environment_drift: ' + service)
        require(not any(actual.get(k, '').lower() in ('true', '1', 'yes', 'on') for k in m['disabled_flags']), 'site_activation_out_of_scope')
    ingest = engine.inspect('homecontrol-ingest')
    require(ingest['Id'] == m['ingest_container_id'] and ingest['Image'] == m['ingest_image_id'], 'ingest_changed')
    engine.sources('homecontrol-backend', m['previous_backend_sources'])
    engine.probes('homecontrol-backend')
    engine.site_disabled('homecontrol-backend')
    quiet = engine.quiet()
    return dict(ok=True, scope='full_preflight', release=m['release'], release_ready=True,
                protected_env_resolved=True, quiet=quiet, checked_at=time.time(),
                manifest_sha256=guard.digest((HERE / 'release-manifest.json').read_bytes()), production_changed=False)


def acceptable(data):
    """HTTP success alone is insufficient: require real usable Utility numbers."""
    number = lambda v: type(v) in (float, int) and __import__('math').isfinite(v)
    require(number(data['daily_balance_kwh']), 'daily_saldo_missing')
    require(data['phase_covered_seconds'] > 0 and data['phase_valid_samples'] >= 2, 'phase_data_missing')
    require(len(data['grid_known_buckets']) == 2 and all(v > 0 for v in data['grid_known_buckets']), 'grid_history_missing')
    require(data['site_states'] == ['disabled'] * 3, 'site_not_disabled')
    return data


def semantic_probe(engine):
    code = """import json,urllib.request
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=20) as r:
  assert r.status==200
  return json.load(r)
s=get('/api/utility/saldo?refresh=1');p=get('/api/utility/p1/phases?period=day&refresh=1');h=get('/api/power-wall/energy-history?window=day&refresh=1')
states=[get('/api/power-wall/'+v)['state'] for v in ['energy-readiness','energy-power','energy-balance']]
print(json.dumps(dict(daily_balance_kwh=s.get('daily',{}).get('balance_kwh'),annual_balance_available=s.get('annual',{}).get('balance_kwh') is not None,annual_reason=s.get('annual',{}).get('reason'),phase_covered_seconds=p['covered_seconds'],phase_valid_samples=p['valid_samples'],grid_known_buckets=[sum(v is not None for v in row['values_kwh']) for row in h['series'] if row['role'] in ['grid_import','grid_export']],site_states=states,clock_estimated_samples=s.get('data_quality',{}).get('receipt_time_estimated_samples',0))))
"""
    return acceptable(json.loads(guard.command(['docker', 'exec', 'homecontrol-backend', 'python', '-B', '-c', code], timeout=100)))


def deploy(m, engine, state):
    require(not (state / 'compose.before.json').exists(), 'previous_attempt_exists_use_rollback')
    record = dict(ok=False, production_changed=False, database_changed=False, site_activation=False)
    record['preflight'] = preflight(m, engine)
    compose = Path(m['compose_file'])
    raw = compose.read_bytes()
    updated = guard.promotion(raw, m)
    meta = compose.stat()
    metadata = dict(mode=stat.S_IMODE(meta.st_mode), uid=meta.st_uid, gid=meta.st_gid)
    before = {s: engine.inspect(i['container']) for s, i in m['services'].items()}
    guard.atomic(state / 'compose.before.json', raw)
    guard.write_json(state / 'compose-meta.json', metadata)
    record['backup'] = dict(scope='compose_only_no_database_migration', sha256=guard.digest(raw), bytes=len(raw))
    guard.write_json(state / 'transaction.json', record)
    engine.quiet()
    require(guard.digest(compose.read_bytes()) == m['compose_sha256'], 'compose_changed_during_backup')
    try:
        record.update(production_changed=True, phase='updating_two_services')
        guard.write_json(state / 'transaction.json', record)
        guard.atomic(compose, updated, **metadata)
        engine.up(compose, ['backend', 'frontend'])
        for service, info in m['services'].items():
            current = engine.inspect(info['container'])
            require(current['Image'] == info['candidate_image_id'], 'wrong_image')
            require(current['State'].get('Health', {}).get('Status') == 'healthy', 'startup_unhealthy')
            guard.compatible(before[service], current)
        require(engine.inspect('homecontrol-ingest')['Id'] == m['ingest_container_id'], 'ingest_unexpectedly_recreated')
        engine.sources('homecontrol-backend', m['backend_sources'])
        engine.probes('homecontrol-backend')
        engine.frontend('homecontrol-frontend', m['frontend_index_sha256'])
        record['utility'] = semantic_probe(engine)
        record.update(ok=True, phase='semantic_acceptance_passed', longer_observation_complete=False)
        guard.write_json(state / 'transaction.json', record)
        return record
    except Exception:
        record['phase'] = 'failed'
        try:
            rollback(m, engine, state)
            record['rolled_back'] = True
        except Exception:
            record['rollback_failed'] = True
        guard.write_json(state / 'transaction.json', record)
        raise


def rollback(m, engine, state):
    compose = Path(m['compose_file'])
    require(guard.digest(compose.read_bytes()) in (m['compose_sha256'], m['promoted_compose_sha256']), 'concurrent_compose_edit_preserved')
    raw = (state / 'compose.before.json').read_bytes()
    require(guard.digest(raw) == m['compose_sha256'], 'backup_changed')
    metadata = json.loads((state / 'compose-meta.json').read_text())
    guard.atomic(compose, raw, **metadata)
    engine.up(compose, ['backend', 'frontend'])
    for info in m['services'].values():
        current = engine.inspect(info['container'])
        require(current['Image'] == info['previous_image_id'], 'rollback_image_mismatch')
        require(current['State'].get('Health', {}).get('Status') == 'healthy', 'rollback_unhealthy')
    engine.probes('homecontrol-backend')
    return dict(ok=True, rolled_back=True, production_changed=True, database_changed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['preflight', 'deploy', 'rollback'], nargs='?', default='preflight')
    parser.add_argument('--accept-maintenance-window', action='store_true')
    args = parser.parse_args()
    try:
        m, engine = manifest(), guard.Engine()
        if args.action == 'preflight':
            result = preflight(m, engine)
        else:
            require(os.geteuid() == 0, 'root_required_for_protected_env_backup_compose')
            require(args.accept_maintenance_window, 'maintenance_window_required')
            require(not STATE.is_symlink(), 'state_symlink')
            STATE.mkdir(mode=0o700, exist_ok=True)
            info = STATE.stat()
            require(info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o700, 'unsafe_state_permissions')
            fd = os.open(STATE / 'release.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = deploy(m, engine, STATE) if args.action == 'deploy' else rollback(m, engine, STATE)
            finally:
                os.close(fd)
        print(json.dumps(result))
        return 0
    except Exception as exc:
        # Never relay raw Compose/DB/driver messages or credentials.
        error = str(exc) if isinstance(exc, guard.ReleaseError) else type(exc).__name__
        print(json.dumps(dict(ok=False, action=args.action, error=error)))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
