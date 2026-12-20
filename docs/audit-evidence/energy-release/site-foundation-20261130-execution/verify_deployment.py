"""Read-only deployment observation; print only public checks, never Docker Env."""
import hashlib
import importlib.util
import io
import json
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.with_name('site-foundation-20261130')
ROOT = HERE.parents[3]


def main():
    spec = importlib.util.spec_from_file_location('foundation_release', PACKAGE / 'release.py')
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
    release.seal(PACKAGE)
    manifest = json.loads((PACKAGE / 'release-manifest.json').read_text())
    receipt = json.loads((HERE / 'root-deploy-success.json').read_text())
    assert receipt['ok'] and receipt['phase'] == 'initial_acceptance_passed'
    assert receipt['preflight']['manifest_sha256'] == release.digest((PACKAGE / 'release-manifest.json').read_bytes())
    assert release.digest((ROOT / 'infra/docker-compose.yml').read_bytes()) == manifest['promoted_compose_sha256']
    engine = release.Engine()
    runtime = {}
    flags = ('ENERGY_SITE_ENABLED', 'ENERGY_SITE_POWER_ENABLED',
             'ENERGY_SITE_AGGREGATION_ENABLED', 'ENERGY_SITE_STORAGE_ENABLED')
    for service, info in manifest['services'].items():
        current = engine.inspect(info['container'])
        assert current['Image'] == info['candidate_image_id']
        assert current['Id'] != info['baseline_container_id']
        assert current['State']['Health']['Status'] == 'healthy'
        assert current['State']['Running'] and not current['State']['OOMKilled']
        assert current['RestartCount'] == 0
        env = dict(item.split('=', 1) for item in current['Config'].get('Env', []) if '=' in item)
        assert not any(env.get(k, '').lower() in ('true', '1', 'yes') for k in flags)
        image = engine.image(info['candidate_image_id'])
        for key in ('Cmd', 'Entrypoint', 'WorkingDir', 'User', 'Healthcheck'):
            assert current['Config'].get(key) == image['Config'].get(key)
        source = manifest['runtime_files'].get(info['role'], {}).get('source')
        if source:
            engine.sources(info['container'], source)
        runtime[service] = {
            'container_id': current['Id'], 'image': current['Image'],
            'healthy': True, 'restart_count': current['RestartCount'],
            'started_at': current['State']['StartedAt'], 'oom_killed': False,
            'site_activation_flags_off': True,
            'source_files_verified': len(source or {}),
        }
    backend = manifest['services']['backend']['container']
    engine.probes(backend)
    engine.site_disabled(backend)
    frontend = manifest['services']['frontend']['container']
    engine.frontend(frontend, manifest['frontend_index_sha256'])
    data = release.command(['docker', 'exec', frontend, 'tar', '-C', '/usr/share/nginx/html', '-cf', '-', '.'])
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as archive:
        actual = {m.name.removeprefix('./'): hashlib.sha256(archive.extractfile(m).read()).hexdigest()
                  for m in archive.getmembers() if m.isfile()}
    expected = json.loads((PACKAGE / 'frontend-dist-sha256.json').read_text())
    assert actual == expected
    sql = """select json_build_object(
      'checked_at',now(),
      'site_rows',json_build_object(
        'revision',(select count(*) from hc.energy_site_revision),
        'sample',(select count(*) from hc.energy_site_sample),
        'counter_rollup',(select count(*) from hc.energy_site_counter_rollup),
        'hour_rollup',(select count(*) from hc.energy_site_hour_rollup)),
      'revision_operator_only',has_table_privilege('hc_app','hc.energy_site_revision','SELECT')
        and not has_table_privilege('hc_app','hc.energy_site_revision','INSERT,UPDATE,DELETE'),
      'site_sample_append_only',has_table_privilege('hc_app','hc.energy_site_sample','SELECT,INSERT')
        and not has_table_privilege('hc_app','hc.energy_site_sample','UPDATE,DELETE'),
      'parent_append_only',has_table_privilege('hc_app','hc.utility_p1_sample','SELECT,INSERT')
        and not has_table_privilege('hc_app','hc.utility_p1_sample','UPDATE,DELETE'),
      'sidecar_append_only',has_table_privilege('hc_app','hc.utility_p1_provenance','SELECT,INSERT')
        and not has_table_privilege('hc_app','hc.utility_p1_provenance','UPDATE,DELETE'),
      'view_present',to_regclass('hc.utility_p1_sample_with_provenance') is not null,
      'site_marker_present',exists(select 1 from information_schema.columns where table_schema='hc'
        and table_name='energy_site_sample' and column_name='rollup_version'),
      'p1_samples',(select count(*) from hc.utility_p1_sample),
      'recent_sidecar_rows',(select count(*) from hc.utility_p1_sample s
        join hc.utility_p1_provenance p using(sample_id) where s.received_at>now()-interval '2 minutes'),
      'newest_sidecar_epoch',(select extract(epoch from max(s.received_at)) from hc.utility_p1_sample s
        join hc.utility_p1_provenance p using(sample_id)),
      'newest_sidecar_age_seconds',(select extract(epoch from now()-max(s.received_at)) from hc.utility_p1_sample s
        join hc.utility_p1_provenance p using(sample_id)))"""
    database = engine.sql(sql)
    assert all(v == 0 for v in database['site_rows'].values())
    for key in ('revision_operator_only', 'site_sample_append_only', 'parent_append_only',
                'sidecar_append_only', 'view_present', 'site_marker_present'):
        assert database[key] is True, key
    assert database['recent_sidecar_rows'] > 0
    assert 0 <= database['newest_sidecar_age_seconds'] < 60
    # Read a second snapshot after two normal source cycles; do not write/publish samples.
    time.sleep(22)
    second = engine.sql(sql)
    assert second['newest_sidecar_epoch'] > database['newest_sidecar_epoch']
    assert second['p1_samples'] > database['p1_samples']
    assert all(v == 0 for v in second['site_rows'].values())
    assert 0 <= second['newest_sidecar_age_seconds'] < 60
    for info in manifest['services'].values():
        current = engine.inspect(info['container'])
        assert current['State']['Health']['Status'] == 'healthy' and current['RestartCount'] == 0
    code = """import json,time,urllib.request
paths=['/api/power-wall/energy-history','/api/utility/p1/phases?period=24h','/api/utility/saldo']
rows=[]
for path in paths:
 start=time.monotonic()
 with urllib.request.urlopen('http://127.0.0.1:5000'+path,timeout=15) as response:
  data=json.load(response)
  rows.append(dict(path=path,status=response.status,seconds=round(time.monotonic()-start,3),json_object=isinstance(data,dict),explicit_failure=isinstance(data,dict) and data.get('ok') is False))
print(json.dumps(rows))
"""
    http = json.loads(release.command(['docker', 'exec', backend, 'python', '-B', '-c', code]))
    assert all(r['status'] == 200 and r['json_object'] and not r['explicit_failure'] for r in http)
    result = {
        'ok': True, 'scope': 'post_deploy_read_only_verification',
        'checks_changed_production': False, 'receipt_origin': 'user_supplied_root_terminal',
        'runtime': runtime, 'promoted_compose_matches': True,
        'backend_ready_and_workers_200': True, 'site_api_states': ['disabled'] * 3,
        'served_frontend_index_matches': True, 'frontend_dist_files_verified': len(actual),
        'database_initial': database, 'database_after_22_seconds': second,
        'p1_samples_added_during_observation': second['p1_samples'] - database['p1_samples'],
        'read_only_http_checks': http, 'longer_observation_complete': False,
        'growatt_runtime_recheck_performed': False,
    }
    destination = HERE / 'post-deploy-verification.json'
    assert not destination.exists(), 'Preserve prior observation; choose a new output for later runs'
    destination.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Docker/HTTP error text may include private data; report class only.
        print(json.dumps({'ok': False, 'error_type': type(exc).__name__}))
        raise SystemExit(2)
