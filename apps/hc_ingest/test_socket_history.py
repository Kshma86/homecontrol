"""Socket histories contain transitions; latest observations remain fresh."""
import unittest
from unittest.mock import patch

import mqtt_ingest_multi as ingest


class SocketHistoryTest(unittest.TestCase):
    def setUp(self):
        ingest.last_saved.clear()
        ingest.last_saved_retained.clear()
        ingest.pending_measurements.clear()
        self.addCleanup(ingest.last_saved.clear)
        self.addCleanup(ingest.last_saved_retained.clear)
        self.addCleanup(ingest.pending_measurements.clear)
        self.history = []
        def insert(cur, rows, page_size):
            self.history.extend(rows)
            return {m.sample_id for m in rows}
        p = patch.object(ingest.MeasurementQueue, '_insert', side_effect=insert)
        p.start(); self.addCleanup(p.stop)
        class Cursor:
            def execute(self, sql): pass
        self.cur = Cursor()
        p = patch.object(ingest, 'upsert_entity_state')
        self.state = p.start(); self.addCleanup(p.stop)
        self.rule = ingest.Rule('both', None, 1, None, True)

    def emit(self, value, at, **kwargs):
        return ingest.persist_metric(self.cur, 1, 'switch_state', 'bool', value,
                                     self.rule, at, {'retained': False, 'recv_ts': at}, **kwargs)

    def test_two_tuya_formats_do_not_invent_switch_transitions(self):
        for at, value in enumerate([True, 'True', 'true', 'ON', 1, '1', True], 1000):
            self.assertTrue(self.emit(value, at))
        self.assertEqual(len(self.history), 1)
        self.assertIs(self.history[0].value, True)
        self.assertEqual(self.state.call_count, 7)
        self.assertIs(self.state.call_args.args[4], True)

    def test_same_state_after_long_idle_refreshes_only_latest_observation(self):
        self.emit(False, 1000)
        self.emit('False', 100000)
        self.assertEqual(len(self.history), 1)
        self.assertEqual(self.state.call_args.args[5]['recv_ts'], 100000)

    def test_rapid_real_transitions_bypass_the_history_minimum(self):
        for value, at in [(True, 1000), ('False', 1000.1), ('OFF', 1000.2), ('ON', 1000.3)]:
            self.emit(value, at)
        self.assertEqual([m.value for m in self.history], [True, False, True])

    def test_queued_and_restart_warmed_values_use_the_same_comparison(self):
        ingest.last_saved[1, 'switch_state'] = (True, 900)
        self.emit('True', 1000, defer_flush=True)
        self.assertEqual(len(ingest.pending_measurements), 0)
        self.emit('False', 1001, defer_flush=True)
        self.emit(False, 1002, defer_flush=True)
        self.assertEqual(len(self.history), 1)
        self.assertEqual([m.value for m in self.history], [False])

    def test_state_only_numeric_rules_keep_latest_but_never_append_history(self):
        for key, before, after in [('current_a', 0, .1), ('voltage_v', 230, 233)]:
            rule = ingest.Rule('state', .01, 5, 300, True)
            for at, value in [(1000, before), (1010, after)]:
                self.assertTrue(ingest.persist_metric(self.cur, 2, key, 'num', value,
                    rule, at, {'retained': False, 'recv_ts': at}))
        self.assertEqual(self.history, [])
        self.assertEqual(self.state.call_count, 4)

    def test_invalid_or_retained_unchanged_values_cannot_refresh_live_observation(self):
        self.emit(True, 1000)
        with self.assertRaises(ValueError): self.emit('unknown', 1001)
        self.assertFalse(ingest.persist_metric(self.cur, 1, 'switch_state', 'bool', 'True',
            self.rule, 2000, {'retained': True, 'recv_ts': 2000}))
        self.assertEqual(self.state.call_count, 1)
        self.assertEqual(len(self.history), 1)


if __name__ == '__main__':
    unittest.main()
