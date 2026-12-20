"""Run explicitly selected offline checks; socket/process creation is forbidden.

The report distinguishes selected pure tests from the unexecuted release gates.
"""
import argparse
import importlib
from importlib.metadata import version
import os
import signal
from unittest.mock import patch
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent


def deny_live_io(event, args):
    if event in ('socket.connect', 'socket.bind', 'socket.getaddrinfo', 'subprocess.Popen',
                 'os.system', 'os.posix_spawn', 'os.posix_spawnp'):
        raise RuntimeError('Offline verification forbids live I/O: ' + event)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = args.source.resolve()
    if root.parent != Path('/tmp') or not (root / '.hc-energy-input.json').is_file():
        parser.error('Use a restored DEV-02 workspace directly under /tmp')
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'offline-test-summary.json').exists():
        parser.error('Use a new verification output directory')
    sys.path[:0] = [str(root / 'scripts/tests'), str(root / 'scripts'),
                   str(root / 'infra/backend/tests'), str(root / 'infra/backend'),
                   str(root / 'apps/hc_ingest'), str(HERE), str(HERE.parent / 'dev02-04-20261129')]
    sys.path[:0] = [str(root / 'apps/ha-growatt-poller/tests'),
                   str(root / 'apps/ha-growatt-poller')]
    sys.addaudithook(deny_live_io)
    # Import the real producer without adopting ambient credentials or replacing
    # this verifier's signal handlers. Tests use synthetic HTTP/MQTT objects.
    with patch.dict(os.environ, {'HA_BASE_URL': 'http://127.0.0.1:8123',
                                'MQTT_CLIENT_ID': 'fixture-poller'}, clear=True), patch.object(signal, 'signal'):
        importlib.import_module('ha_growatt_poller')
    profiles = {
        'workspace_boundaries': ['test_workspace'],
        'runner_and_staging': ['test_energy_dev_tools'],
        'sample_contract': ['test_energy_sample_contract'],
        'adapter_contracts': ['test_energy_adapters'],
        'growatt_producer_wire': ['test_ha_growatt_poller'],
        'provenance_storage_boundaries': ['test_energy_provenance_storage'],
        'energy_readiness': ['test_energy_readiness'],
        'energy_storage': ['test_energy_storage'],
        'energy_power': ['test_energy_power'],
        'energy_site_aggregation': ['test_energy_site_aggregation'],
        'energy_site': ['test_energy_site'],
        'energy_balance': ['test_energy_balance'],
        'p1_pipeline': ['test_p1_provenance_pipeline'],
        'recording_and_thinning': ['test_p1_recording','test_p1_thinning'],
        'phase_calculations': ['test_p1_phase_service.PhaseStatisticsTest'],
        'live_history': ['test_ada_p1_history.AdaP1HistoryTests.'+name for name in (
          'test_every_live_message_is_collected_without_a_browser_or_http_poll',
          'test_delta_cursor_is_per_reader_and_repeated_reads_do_not_consume_points',
          'test_epoch_change_and_ahead_cursor_force_a_complete_replacement',
          'test_expiry_uses_monotonic_time_even_if_the_wall_clock_moves_back',
          'test_size_limit_and_cursor_that_missed_evicted_points_force_reset',
          'test_retained_messages_are_never_live_history',
          'test_unknown_topics_status_objects_and_invalid_json_do_not_add_points',
          'test_values_are_sanitized_and_cannot_mutate_shared_memory',
          'test_equal_receipt_times_still_have_distinct_sequence_numbers')],
        'existing_energy_calculations': [
            'test_energy_history_service.EnergyHistoryTest',
            'test_energy_history_service.P1EnergyHistoryTest',
            'test_energy_history_service.ReaderV2EnergyTest',
            'test_electricity_saldo.SaldoCalculationTest',
            'test_electricity_saldo.SaldoServiceTest',
            'test_electricity_saldo.SparseSaldoTest',
            'test_electricity_saldo.SaldoTrendTest',
            'test_p1_sources.ContractTests', 'test_p1_reader_units.ReaderUnitTests',
        ],
    }
    report = {'schema': 'hc.energy.offline-checks.v1',
              'started_at': datetime.now(timezone.utc).isoformat(),
              'host_dependencies': {name: version(name) for name in ('requests', 'paho-mqtt')},
              'python': sys.version, 'source': str(root), 'production_changed': False,
              'io_guard': 'Python audit hook denies socket connect/bind/DNS and child processes',
              'profiles': {}, 'not_run': [
                  'Docker/DB round trips and migrations', 'HTTP/API tests requiring Flask',
                  'frontend Node tests/build', 'full backend and other integration profiles',
                  'live runtime inventory, deployment and physical acceptance',
                  'Real 081 rollup PG/rebuild/locking/API/React/physical PV-origin acceptance',
                  'test_energy_provenance_postgres DB tests (not selected, not PASS)']}
    from hc_test_suite import flatten
    for name, selected in profiles.items():
        suite = unittest.defaultTestLoader.loadTestsFromNames(selected)
        test_ids = [test.id() for test in flatten(suite)]
        with (output / (name + '.log')).open('w') as log:
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        entry = {'tests': result.testsRun, 'failures': len(result.failures),
                 'errors': len(result.errors), 'skipped': len(result.skipped),
                 'test_ids': test_ids, 'log': name + '.log'}
        entry['ok'] = result.testsRun > 0 and result.wasSuccessful() and not result.skipped
        report['profiles'][name] = entry
        print(name, entry['tests'], entry['ok'], flush=True)
    selection = json.loads((root / '.hc-energy-input.json').read_text())
    import stage_hc_test_source
    names = set(selection['files']) | set(stage_hc_test_source.EXTRA_INPUTS)
    report['source_sha256'] = {n: hashlib.sha256((root / n).read_bytes()).hexdigest() for n in sorted(names)}
    report['ok'] = all(p['ok'] for p in report['profiles'].values())
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    (output / 'offline-test-summary.json').write_text(json.dumps(report, indent=2) + '\n')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
