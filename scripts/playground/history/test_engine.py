import copy
from datetime import datetime, timezone
import unittest

from engine import ReplayEngine, validate_request


def snapshot(values, end=1200):
    return dict(start=1000, end=end, config=dict(fan_on_w=50, fan_off_w=20, fan_on_seconds=5, fan_off_seconds=20),
                method_sha256='a' * 64, raw_rows=len(values),
                points=[dict(sample=dict(measured_at=datetime.fromtimestamp(at, timezone.utc).isoformat(),
                                         metric='power_w', value=value, source_ref=f'{i:064x}', archive_sha256='b' * 64),
                             retained=False) for i, (at, value) in enumerate(values)])


def evaluate(value):
    engine = ReplayEngine(value)
    decisions = []
    for point in value['points']:
        decisions.extend(engine.step(point))
    decisions.extend(engine.finish())
    return engine.report(), decisions


class EngineTests(unittest.TestCase):
    def test_existing_hysteresis_and_confirm_delay_drive_different_relays(self):
        report, decisions = evaluate(snapshot([(1000, 60), (1010, 60), (1100, 10), (1130, 10)]))
        self.assertEqual(report['policies']['baseline']['on_seconds'], 120)
        self.assertEqual(report['policies']['higher_threshold']['on_seconds'], 0)
        self.assertEqual(report['policies']['baseline']['transitions'], 2)
        self.assertTrue(any(row['reason'] == 'hc_on' for row in decisions))
        self.assertTrue(all(row['physical_execution'] is False for row in decisions))

    def test_long_gap_is_unknown_and_turns_virtual_relay_off(self):
        report, decisions = evaluate(snapshot([(1000, 70), (1010, 70), (1500, 70), (1510, 70)], end=2000))
        self.assertEqual(report['known_seconds'], 650)
        self.assertEqual(report['unknown_seconds'], 350)
        self.assertEqual(report['policies']['baseline']['on_seconds'], 630)
        self.assertTrue(any(row['reason'] == 'gap' and row['at'] == 1325 for row in decisions))
        self.assertGreaterEqual(report['policies']['baseline']['transitions'], 0)

    def test_retained_input_cannot_switch_virtual_relay_on(self):
        value = snapshot([(1000, 100), (1010, 100), (1020, 100)])
        for point in value['points']:
            point['retained'] = True
        report, decisions = evaluate(value)
        self.assertEqual(report['policies']['baseline']['on_seconds'], 0)
        self.assertEqual(report['retained_points'], 3)
        self.assertFalse(any(row['desired'] for row in decisions))

    def test_unknown_metadata_is_reported_as_historical_uncertainty(self):
        value = snapshot([(1000, 0), (1010, 0)])
        value['points'][0]['retained'] = None
        report, _ = evaluate(value)
        self.assertEqual(report['unknown_metadata_points'], 1)
        self.assertFalse(report['control_eligible'])
        self.assertFalse(report['measured_savings_verified'])

    def test_duplicate_reordered_and_out_of_window_samples_rejected(self):
        value = snapshot([(1000, 0), (1010, 0)])
        engine = ReplayEngine(value)
        engine.step(value['points'][0])
        with self.assertRaises(ValueError):
            engine.step(value['points'][0])
        for changes in [[(1010, 0), (1000, 0)], [(999, 0), (1010, 0)], [(1000, 0), (1200, 0)]]:
            with self.assertRaises(ValueError):
                evaluate(snapshot(changes))

    def test_coverage_before_first_and_after_last_is_bounded(self):
        report, _ = evaluate(snapshot([(1050, 0), (1060, 0)], end=1600))
        self.assertEqual(report['known_seconds'], 325)
        self.assertEqual(report['unknown_seconds'], 275)

    def test_request_and_config_bounds(self):
        for start, end in [(True, 1200), (1000, 1000), (1000, 22601), (-1, 1200)]:
            with self.assertRaises(ValueError):
                validate_request(start, end)
        for changes in [dict(fan_on_w=True), dict(fan_off_w=50), dict(fan_on_seconds=1.5)]:
            value = snapshot([(1000, 0), (1010, 0)])
            value['config'].update(changes)
            with self.assertRaises(ValueError):
                ReplayEngine(value)

    def test_cleanup_is_not_a_historical_transition(self):
        report, decisions = evaluate(snapshot([(1000, 100), (1010, 100)]))
        self.assertEqual(report['policies']['baseline']['transitions'], 1)
        self.assertTrue(all(row['reason'] == 'cleanup' and row['desired'] is False for row in decisions[-2:]))
        self.assertTrue(all(p['final_off'] for p in report['policies'].values()))

    def test_input_and_configuration_unchanged(self):
        value = snapshot([(1000, 0), (1010, 100)])
        before = copy.deepcopy(value)
        evaluate(value)
        self.assertEqual(value, before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
