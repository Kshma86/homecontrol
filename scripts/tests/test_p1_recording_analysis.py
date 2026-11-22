"""Validate observations used to choose future P1 retention rules."""
from datetime import datetime, timedelta, timezone
import csv
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('p1_recording_analysis', Path(__file__).parents[1] / 'p1_recording_analysis.py')
analysis = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analysis)


def field(key='voltage_phase_l1', value_type='number', version=1):
    return dict(contract_version=version, field_key=key, label=key, unit='V', obis='',
                field_group='test', value_type=value_type)


def sample(seconds, voltage='230', *, version=1, source=None, invalid=(), **extra):
    at = datetime(2026, 11, 16, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    return dict(received_at=at, source_time=source, contract_version=version,
                field_values=dict(voltage_phase_l1=voltage, **extra), invalid_fields=list(invalid))


class P1AnalysisTests(unittest.TestCase):
    def report(self, samples, **kwargs):
        return analysis.analyze_samples([field()], samples, **kwargs)

    def test_message_cadence_is_separate_from_field_changes(self):
        result = self.report([sample(0), sample(10, '230.0'), sample(30, '231'),
                              sample(40, '231'), sample(60, '232')])
        self.assertEqual(result['receipt_interval_seconds'], dict(count=4, min=10, p50=10, p95=20, max=20))
        row = result['fields'][0]
        self.assertEqual((row['valid'], row['comparable_pairs'], row['changed_pairs']), (5, 4, 2))
        self.assertEqual(row['changed_percent'], 50)
        self.assertEqual(row['between_observed_changes_seconds']['min'], 30)
        self.assertEqual(row['longest_observed_unchanged_run_seconds'], 10)
        self.assertEqual(analysis.Decimal(row['absolute_change_in_field_unit']['max']), analysis.Decimal('1'))
        self.assertFalse(result['recording_changes_applied'])

    def test_constant_field_has_no_invented_change_period(self):
        result = self.report([sample(0, '0'), sample(10, '0.000'), sample(20, '0')])
        row = result['fields'][0]
        self.assertEqual(row['changed_pairs'], 0)
        self.assertEqual(row['unchanged_pairs'], 2)
        self.assertEqual(row['longest_observed_unchanged_run_seconds'], 20)
        self.assertEqual(row['between_observed_changes_seconds']['count'], 0)

    def test_daily_projection_and_histogram_measure_packets_not_field_changes(self):
        result = self.report([sample(0), sample(10), sample(30), sample(40), sample(60)])
        cadence = result['receipt_cadence']
        self.assertEqual(cadence['mean_seconds'], 15)
        self.assertEqual(cadence['projected_messages_per_24h'], 5760)
        self.assertEqual(cadence['interval_histogram_rounded_seconds'],
                         [dict(seconds=10, pairs=2), dict(seconds=20, pairs=2)])
        self.assertEqual(result['fields'][0]['changed_pairs'], 0)
        self.assertIsNone(self.report([])['receipt_cadence']['projected_messages_per_24h'])
        tied = self.report([sample(0), sample(0)])
        self.assertIsNone(tied['receipt_cadence']['projected_messages_per_24h'])

    def test_constant_run_spans_include_boundary_runs_without_extending_to_change(self):
        result = self.report([sample(0), sample(10), sample(20, '231'), sample(30, '231'),
                              sample(40, '231'), sample(50, '232')])
        spans = result['fields'][0]['observed_constant_run_span_seconds']
        self.assertEqual(spans, dict(count=3, min=0, p50=10, p95=20, max=20))
        self.assertEqual(result['fields'][0]['longest_observed_unchanged_run_seconds'], 20)

    def test_constant_run_spans_split_at_missing_and_outage_not_bridge_them(self):
        result = self.report([sample(0), sample(10), sample(20, None), sample(30),
                              sample(1000), sample(1010)])
        self.assertEqual(result['fields'][0]['observed_constant_run_span_seconds'],
                         dict(count=3, min=0, p50=10, p95=10, max=10))

    def test_csv_and_hungarian_markdown_preserve_units_precision_and_privacy(self):
        result = analysis.analyze_samples([field(), field('meter_serial_number', 'text')],
                    [sample(0, '230.0000000000000000000', meter_serial_number='private-id'),
                     sample(10, '230.0000000000000000001', meter_serial_number='private-id')])
        exported = list(csv.DictReader(io.StringIO(analysis.format_report(result, 'csv')), delimiter=';'))
        self.assertEqual(len(exported), 2)
        self.assertEqual(exported[0]['smallest_absolute_change'], '1E-19')
        self.assertEqual(exported[0]['unit'], 'V')
        self.assertEqual(exported[0]['changes'], '1')
        markdown = analysis.format_report(result, 'markdown')
        self.assertIn('budapesti idő', markdown)
        self.assertIn('nem megmért napi darabszám', markdown)
        self.assertIn('mezőszintű változásstatisztika', markdown)
        self.assertNotIn('private-id', markdown)
        self.assertNotIn('private-id', analysis.format_report(result, 'csv'))

    def test_empty_reports_export_unknown_values_without_false_zero_changes_percent(self):
        result = self.report([])
        self.assertIn('— s', analysis.format_report(result, 'markdown'))
        exported = list(csv.DictReader(io.StringIO(analysis.format_report(result, 'csv')), delimiter=';'))
        self.assertEqual(exported[0]['changed_percent'], '')
        self.assertEqual(exported[0]['smallest_absolute_change'], '')

    def test_missing_and_invalid_reset_comparison_instead_of_becoming_zero(self):
        result = self.report([sample(0), sample(10, None), sample(20, '231'),
                              sample(30, None, invalid=('voltage_phase_l1',)), sample(40, '232')])
        row = result['fields'][0]
        self.assertEqual((row['valid'], row['missing'], row['invalid']), (3, 1, 1))
        self.assertEqual(row['comparable_pairs'], 0)

    def test_gap_does_not_claim_values_were_stable_or_changed_across_outage(self):
        result = self.report([sample(0), sample(10), sample(1000, '231'), sample(1010, '232')])
        row = result['fields'][0]
        self.assertEqual(result['continuity']['receipt_gaps'], 1)
        self.assertEqual(row['comparable_pairs'], 2)
        self.assertEqual(row['changed_pairs'], 1)
        self.assertEqual(row['longest_observed_unchanged_run_seconds'], 10)
        self.assertEqual(row['between_observed_changes_seconds']['count'], 0)

    def test_source_cadence_and_clock_reset_are_reported_separately(self):
        at = datetime(2026, 11, 16, tzinfo=timezone.utc)
        result = self.report([sample(0, source=at), sample(10, '231', source=at),
                              sample(20, '232', source=at - timedelta(seconds=10)),
                              sample(30, '233', source=at + timedelta(seconds=100))])
        continuity = result['continuity']
        self.assertEqual(continuity['repeated_source_time_pairs'], 1)
        self.assertEqual(continuity['backwards_source_time_pairs'], 1)
        self.assertEqual(continuity['source_gaps'], 1)
        self.assertEqual(result['positive_source_interval_seconds']['max'], 110)
        self.assertEqual(result['fields'][0]['comparable_pairs'], 1)

    def test_field_source_cadence_is_not_confused_with_burst_receipt(self):
        source = datetime(2026, 11, 16, tzinfo=timezone.utc)
        result = self.report([sample(0, '230', source=source),
                              sample(.01, '231', source=source + timedelta(seconds=10)),
                              sample(.02, '232', source=source + timedelta(seconds=30)),
                              sample(10, '233'), sample(20, '234', source=source + timedelta(seconds=40))])
        row = result['fields'][0]
        self.assertEqual(row['between_observed_changes_seconds']['min'], .01)
        self.assertEqual(row['between_observed_changes_source_seconds']['count'], 1)
        self.assertEqual(row['between_observed_changes_source_seconds']['min'], 20)

    def test_identity_changes_break_comparison_without_echoing_identity(self):
        result = self.report([sample(0, meter_serial_number='private-first'),
                              sample(10, '240', meter_serial_number='private-second')])
        self.assertEqual(result['continuity']['meter_identity_changes'], 1)
        self.assertEqual(result['fields'][0]['comparable_pairs'], 0)
        self.assertNotIn('private-first', json.dumps(result))

    def test_contracts_are_not_mixed_even_when_keys_match(self):
        result = analysis.analyze_samples([field(), field(version=2)],
                                         [sample(0), sample(10, '240', version=2)])
        self.assertEqual(result['continuity']['contract_changes'], 1)
        self.assertEqual(len(result['fields']), 2)
        self.assertEqual([row['valid'] for row in result['fields']], [1, 1])
        self.assertEqual([row['comparable_pairs'] for row in result['fields']], [0, 0])

    def test_boolean_false_is_valid_text_is_compared_without_leaking_values(self):
        catalog = [field('license_valid', 'boolean'), field('os_version', 'text')]
        result = analysis.analyze_samples(catalog, [
            sample(0, license_valid='false', os_version='private-firmware'),
            sample(10, license_valid='true', os_version='private-firmware'),
            sample(20, license_valid=False, os_version='private-new-firmware'),
        ])
        self.assertEqual((result['fields'][0]['valid'], result['fields'][0]['invalid']), (2, 1))
        self.assertEqual(result['fields'][0]['changed_pairs'], 1)
        self.assertEqual(result['fields'][1]['changed_pairs'], 1)
        self.assertNotIn('private-firmware', json.dumps(result))

    def test_decimal_precision_and_extreme_exponents_do_not_break_report(self):
        result = self.report([sample(0, '230.1234567890123456789'), sample(10, '230.1234567890123456790')])
        self.assertEqual(result['fields'][0]['absolute_change_in_field_unit']['min'], '1E-19')
        result = self.report([sample(0, 'NaN'), sample(10, '1e9999999'), sample(20, '2e9999999')])
        self.assertEqual(result['fields'][0]['invalid'], 1)
        self.assertEqual(result['fields'][0]['changed_pairs'], 1)
        self.assertEqual(result['fields'][0]['absolute_change_in_field_unit']['count'], 0)

    def test_empty_single_and_limited_results_are_explicit(self):
        empty = self.report([])
        self.assertEqual(empty['samples'], 0)
        self.assertIsNone(empty['fields'][0]['changed_percent'])
        limited = self.report([dict(sample(10), truncated=True)])
        self.assertEqual(limited['samples'], 1)
        self.assertTrue(limited['sample_limit_reached'])
        self.assertIsNone(limited['fields'][0]['changed_percent'])

    def test_receipt_ties_break_comparisons_and_out_of_order_is_rejected(self):
        result = self.report([sample(0), sample(0, '231')])
        self.assertEqual(result['continuity']['same_receipt_time_pairs'], 1)
        self.assertEqual(result['fields'][0]['comparable_pairs'], 0)
        with self.assertRaises(ValueError):
            self.report([sample(10), sample(0)])

    def test_sparse_patch_is_not_counted_as_missing_or_full_mqtt_capture(self):
        first = sample(0)
        patch = dict(sample(10), recording_mode='thinned', field_values={})
        result = self.report([first, patch])
        self.assertEqual(result['fields'][0]['missing'], 0)
        self.assertEqual(result['fields'][0]['not_selected_by_policy'], 1)
        self.assertFalse(result['is_full_mqtt_capture'])
        self.assertIsNone(result['receipt_cadence']['projected_messages_per_24h'])
        self.assertIn('nem teljes MQTT-változásstatisztika', analysis.format_report(result,'markdown'))

    def test_cli_has_no_restart_or_mutation_and_does_not_echo_driver_errors(self):
        from types import SimpleNamespace
        with patch.object(analysis.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='{}')) as run:
            with patch('builtins.print'):
                self.assertEqual(analysis.main(['--hours', '48', '--limit', '1000']), 0)
            command = run.call_args.args[0]
            self.assertEqual(command[:6], ['docker', 'exec', '-i', 'homecontrol-ingest', 'python', '-'])
            self.assertIn('--inside-container', command)
            self.assertIn('48.0', command)
        with patch.object(analysis.subprocess, 'run', side_effect=RuntimeError('private-password')):
            with patch('builtins.print') as output:
                self.assertEqual(analysis.main([]), 2)
            self.assertNotIn('private-password', str(output.call_args_list))

    def test_cli_rejects_unbounded_or_non_finite_queries(self):
        with patch('sys.stderr'):
            for args in (['--hours', '0'], ['--hours', '169'], ['--hours', 'nan'],
                         ['--limit', '50001'], ['--gap-seconds', 'inf']):
                with self.subTest(args=args), self.assertRaises(SystemExit):
                    analysis.main(args)


if __name__ == '__main__':
    unittest.main()
