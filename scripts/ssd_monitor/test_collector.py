import copy
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
import collector as c


def sample(ts=1000, written=1024, boot='a', device='ssd-a'):
    return {'ts': ts, 'written_bytes': written, 'boot_id': boot, 'device_id': device,
            'device': '/dev/sda', 'model': 'Synthetic SSD', 'capacity_bytes': 480000000000,
            'temperature_c': 31, 'smart': {'state': 'passed', 'errors': {'ata_error_log_entries': 0}},
            'filesystems': [{'path': '/', 'used_percent': 24}, {'path': c.MOUNTS[1], 'used_percent': 84}]}


def epoch(stamp):
    return datetime.fromisoformat(stamp).replace(tzinfo=c.TZ).timestamp()


class CollectorTest(unittest.TestCase):
    def test_smart_nonzero_error_log_exit_preserves_measurements_and_warns(self):
        result = c.smart_summary({'smart_status': {'passed': True}, 'temperature': {'current': 36},
                                  'ata_smart_error_log': {'summary': {'count': 2}}}, 64)
        self.assertTrue(result['available'])
        self.assertEqual(result['state'], 'warning')
        self.assertEqual(result['temperature_c'], 36)
        self.assertEqual(result['errors']['ata_error_log_entries'], 2)

    def test_failing_smart_is_not_lost_as_a_command_failure(self):
        result = c.smart_summary({'smart_status': {'passed': False}}, 8)
        self.assertTrue(result['available'])
        self.assertEqual(result['state'], 'failed')

    def test_partial_smart_query_does_not_claim_passed(self):
        self.assertEqual(c.smart_summary({'smart_status': {'passed': True}}, 4)['state'], 'unknown')
        self.assertEqual(c.smart_summary({}, 2)['available'], False)

    def test_unknown_counters_and_temperature_are_not_zero(self):
        result = c.smart_summary({'smart_status': {'passed': True}, 'temperature': {'current': 999}})
        self.assertIsNone(result['temperature_c'])
        self.assertIsNone(result['errors']['pending_sectors'])
        self.assertEqual(result['state'], 'passed')

    def test_crc_and_sector_counters_trigger_warning(self):
        for ident in [5, 197, 198, 199]:
            result = c.smart_summary({'smart_status': {'passed': True}, 'ata_smart_attributes': {
                'table': [{'id': ident, 'raw': {'value': 1}}]}})
            self.assertEqual(result['state'], 'warning')

    def test_reboot_replacement_and_counter_reset_do_not_invent_writes(self):
        for current in [sample(1300, 2000, boot='b'), sample(1300, 2000, device='ssd-b'), sample(1300, 1)]:
            self.assertEqual(c.write_interval(sample(), current), [])

    def test_same_boot_difference_and_measured_zero(self):
        self.assertEqual(sum(x['written_bytes'] for x in c.write_interval(sample(), sample(1300, 3072))), 2048)
        self.assertEqual(c.write_interval(sample(), sample(1300, 1024))[0]['written_bytes'], 0)

    def test_local_midnight_is_split_and_marked_estimated(self):
        a = sample(epoch('2026-11-21T23:55:00'), 0)
        b = sample(epoch('2026-11-22T00:05:00'), 1000)
        parts = c.write_interval(a, b)
        self.assertEqual([p['day'] for p in parts], ['2026-11-21', '2026-11-22'])
        self.assertEqual([p['written_bytes'] for p in parts], [500, 500])
        self.assertTrue(all(p['estimated_split'] for p in parts))

    def test_dst_day_has_actual_23_or_25_hour_coverage(self):
        for start, end, hours in [('2026-03-29T00:00:00', '2026-03-30T00:00:00', 23),
                                   ('2026-10-25T00:00:00', '2026-10-26T00:00:00', 25)]:
            parts = c.write_interval(sample(epoch(start), 0), sample(epoch(end), 1000))
            self.assertEqual(parts[0]['coverage_seconds'], hours * 3600)
            self.assertEqual(parts[0]['written_bytes'], 1000)

    def test_multiday_rounding_preserves_small_totals_without_negative_buckets(self):
        parts = c.write_interval(sample(epoch('2026-11-01T00:00:00'), 0), sample(epoch('2026-11-06T00:00:00'), 3))
        self.assertEqual(sum(p['written_bytes'] for p in parts), 3)
        self.assertTrue(all(p['written_bytes'] >= 0 for p in parts))

    def test_persistent_history_baseline_then_zero_then_difference(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'history.db'
            ts = epoch('2026-11-21T10:00:00')
            first = c.store_and_build(path, sample(ts, 1000))
            self.assertIsNone(first['writes_today']['written_bytes'])
            second = c.store_and_build(path, sample(ts+300, 1000))
            self.assertEqual(second['writes_today']['written_bytes'], 0)
            third = c.store_and_build(path, sample(ts+600, 2500))
            self.assertEqual(third['writes_today']['written_bytes'], 1500)
            self.assertTrue(third['writes_today']['partial'])
            self.assertEqual(len(third['history_24h']), 3)
            self.assertEqual(len(third['writes_daily_30d']), 30)
            self.assertIsNone(third['writes_daily_30d'][0]['written_bytes'])

    def test_replacement_gets_a_new_baseline_and_history(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'history.db'
            c.store_and_build(path, sample(1000))
            result = c.store_and_build(path, sample(1300, 5000, device='ssd-b'))
            self.assertIsNone(result['writes_today']['written_bytes'])
            self.assertEqual(len(result['history_24h']), 1)
            self.assertEqual(result['first_sample_at'], c.utc_stamp(1300))

    def test_backwards_clock_rejects_sample_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'history.db'
            c.store_and_build(path, sample(1000))
            with self.assertRaisesRegex(RuntimeError, 'Clock'):
                c.store_and_build(path, sample(900))
            self.assertEqual(len(c.store_and_build(path, sample(1300))['history_24h']), 2)

    def test_atomic_snapshot_is_public_metrics_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'status.json'
            c.atomic_snapshot(path, {'ok': True})
            self.assertEqual(json.loads(path.read_text()), {'ok': True})
            self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            self.assertEqual(len(list(Path(temp).iterdir())), 1)


if __name__ == '__main__':
    unittest.main()
