import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from ssd_status import ssd_snapshot, MAX_BYTES


class SsdStatusTest(unittest.TestCase):
    def test_missing_snapshot_is_unavailable_without_failing_performance(self):
        result = ssd_snapshot(Path('/missing-hc-ssd-snapshot'))
        self.assertFalse(result['available'])
        self.assertFalse(result['fresh'])

    def check(self, change=None, age=0):
        now = datetime.now(timezone.utc)
        payload = {'schema_version': 1, 'generated_at': (now-timedelta(seconds=age)).isoformat(),
                   'device': {}, 'smart': {}, 'filesystems': [], 'history_24h': [], 'writes_daily_30d': []}
        payload.update(change or {})
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'status.json'
            path.write_text(json.dumps(payload))
            return ssd_snapshot(path, now)

    def test_fresh_and_stale_snapshots_remain_distinct(self):
        self.assertTrue(self.check(age=300)['fresh'])
        stale = self.check(age=901)
        self.assertTrue(stale['available'])
        self.assertFalse(stale['fresh'])
        self.assertEqual(stale['error'], 'collector_stale')

    def test_future_naive_wrong_schema_and_nonfinite_are_rejected(self):
        self.assertFalse(self.check(age=-100)['available'])
        for change in [{'schema_version': 999}, {'smart': []}, {'generated_at': '2026-11-21T10:00:00'},
                       {'temperature_c': float('nan')}]:
            self.assertFalse(self.check(change)['available'])

    def test_oversized_or_broken_snapshot_is_bounded_and_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'status.json'
            for text in ['{', 'x' * (MAX_BYTES + 1)]:
                path.write_text(text)
                self.assertFalse(ssd_snapshot(path)['available'])


if __name__ == '__main__':
    unittest.main()
