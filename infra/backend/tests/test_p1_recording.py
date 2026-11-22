"""P1 recording: original precision, source timestamps, retry identity, no secrets."""
from datetime import timedelta
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'apps/hc_ingest'))
from p1_ingest import P1_TOPIC, persist_p1, sample_from_message, source_time


class P1RecordingTests(unittest.TestCase):
    def message(self, **extra):
        return json.dumps(dict(voltage_phase_l1='238.200', timestamp='261116120930W',
                               password='secret-password', username='secret-account', **extra)).encode()

    def test_snapshot_keeps_display_values_without_credentials(self):
        sample = sample_from_message(P1_TOPIC, self.message(
            license_valid=False, plugins={'password': 'nested-secret'},
            quarter_hour={'valid': False, 'import': {'energy_kwh': 0.035, 'password': 'quarter-secret'}}), 1000)
        values = json.loads(sample['field_values'])
        self.assertEqual(len(values), 72)
        self.assertEqual(values['voltage_phase_l1'], '238.200')
        self.assertEqual(values['license_valid'], 'false')
        self.assertEqual(values['quarter_hour.valid'], 'false')
        self.assertEqual(values['quarter_hour.import.energy_kwh'], '0.035')
        self.assertIsNone(values['voltage_phase_l2'])
        for secret in ('secret-password', 'secret-account', 'nested-secret', 'quarter-secret'):
            self.assertNotIn(secret, str(sample))

    def test_decimal_precision_survives_json_decode(self):
        sample = sample_from_message(P1_TOPIC, b'{"voltage_phase_l1":238.1234567890123456789}', 1000)
        self.assertEqual(json.loads(sample['field_values'])['voltage_phase_l1'], '238.1234567890123456789')

    def test_same_admitted_message_is_idempotent_but_later_publication_is_saved(self):
        first = sample_from_message(P1_TOPIC, self.message(), 1000)
        retry = sample_from_message(P1_TOPIC, self.message(), 1000)
        later = sample_from_message(P1_TOPIC, self.message(), 1010)
        self.assertEqual(first['sample_id'], retry['sample_id'])
        self.assertNotEqual(first['sample_id'], later['sample_id'])
        self.assertEqual(first['payload_hash'], later['payload_hash'])

    def test_retained_malformed_and_non_meter_objects_never_write(self):
        cur = Mock()
        self.assertEqual(persist_p1(cur, P1_TOPIC, self.message(), True, 1000), 'retained_skipped')
        for raw in (b'{}', b'{"password":"secret"}', b'{"os_version":"V1"}',
                    b'{"voltage_phase_l1":1,"voltage_phase_l1":2}', b'x' * (128 * 1024 + 1)):
            self.assertEqual(persist_p1(cur, P1_TOPIC, raw, False, 1000), 'invalid_skipped')
        self.assertEqual(persist_p1(cur, P1_TOPIC + '/other', self.message(), False, 1000), 'unrelated')
        cur.execute.assert_not_called()

    def test_invalid_field_is_not_a_false_zero(self):
        sample = sample_from_message(P1_TOPIC, self.message(current_limit_l1=True), 1000)
        self.assertIn('current_limit_l1', sample['invalid_fields'])
        self.assertIsNone(json.loads(sample['field_values'])['current_limit_l1'])

    def test_source_clock_keeps_winter_summer_offset_and_bad_timestamp(self):
        self.assertEqual(source_time('261116120930W').utcoffset(), timedelta(hours=1))
        self.assertEqual(source_time('260716120930S').utcoffset(), timedelta(hours=2))
        for stamp in (None, 'bad', '261332999999W'):
            self.assertIsNone(source_time(stamp))
        sample = sample_from_message(P1_TOPIC, b'{"voltage_phase_l1":"230","timestamp":"bad"}', 1000)
        self.assertEqual(sample['source_timestamp'], 'bad')
        self.assertIsNone(sample['source_time'])

    def test_database_failure_propagates_to_existing_worker(self):
        cur = Mock()
        cur.execute.side_effect = RuntimeError('database unavailable')
        with self.assertRaises(RuntimeError):
            persist_p1(cur, P1_TOPIC, self.message(), False, 1000)

    def test_insert_retry_conflict_is_reported(self):
        cur = Mock(rowcount=1)
        self.assertEqual(persist_p1(cur, P1_TOPIC, self.message(), False, 1000), 'stored')
        cur.rowcount = 0
        self.assertEqual(persist_p1(cur, P1_TOPIC, self.message(), False, 1000), 'duplicate_skipped')
