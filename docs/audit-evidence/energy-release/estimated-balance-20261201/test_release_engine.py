import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('repair', Path(__file__).with_name('release.py'))
repair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repair)
repair=repair.engine


class ReleaseTests(unittest.TestCase):
    def data(self):
        return dict(daily_balance_kwh=0, phase_covered_seconds=20, phase_valid_samples=3,
                    grid_known_buckets=[1, 1], site_states=['disabled'] * 3)

    def test_numeric_zero_is_a_valid_result(self):
        self.assertEqual(repair.acceptable(self.data())['daily_balance_kwh'], 0)

    def test_http_success_with_missing_values_is_rejected(self):
        for key, value in [('daily_balance_kwh', None), ('daily_balance_kwh', float('nan')),
                           ('phase_covered_seconds', 0), ('phase_valid_samples', 0),
                           ('grid_known_buckets', [0, 0]), ('grid_known_buckets', []),
                           ('site_states', ['ready'] * 3)]:
            data = self.data()
            data[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(repair.guard.ReleaseError):
                repair.acceptable(data)

    def fixture(self, path):
        compose = path / 'compose.json'
        raw = json.dumps({'services': {'backend': {'image': 'old-b'}, 'frontend': {'image': 'old-f'},
                                       'hc_ingest': {'image': 'same'}}}).encode()
        compose.write_bytes(raw)
        m = dict(compose_file=str(compose), compose_sha256=repair.guard.digest(raw),
                 services={}, ingest_container_id='ingest-id', frontend_index_sha256='index', backend_sources={})
        for name, old, new in [('backend', 'old-b', 'new-b'), ('frontend', 'old-f', 'new-f')]:
            m['services'][name] = dict(container=name, previous_ref=old, previous_image_id=old, candidate_image_id=new)
        updated = raw.replace(b'old-b', b'new-b').replace(b'old-f', b'new-f')
        m['promoted_compose_sha256'] = repair.guard.digest(updated)

        class FakeEngine:
            def __init__(self):
                self.up_calls = []
                self.quiet_calls = 0
            def inspect(self, name):
                image = json.loads(compose.read_text())['services'].get(name, {}).get('image')
                return dict(Id='ingest-id' if name == 'homecontrol-ingest' else name,
                            Image=image, State={'Health': {'Status': 'healthy'}})
            def quiet(self):
                self.quiet_calls += 1
                return {}
            def up(self, file, services):
                self.up_calls.append(list(services))
            def sources(self, *args):
                pass
            def probes(self, *args):
                pass
            def frontend(self, *args):
                pass

        state = path / 'state'
        state.mkdir()
        return m, FakeEngine(), state, raw

    def test_promotion_changes_two_images_and_preserves_ingest(self):
        with tempfile.TemporaryDirectory() as name:
            m, engine, state, raw = self.fixture(Path(name))
            promoted = json.loads(repair.guard.promotion(raw, m))
            self.assertEqual(promoted['services']['hc_ingest']['image'], 'same')
            self.assertEqual(promoted['services']['backend']['image'], 'new-b')
            with self.assertRaises(repair.guard.ReleaseError):
                repair.guard.promotion(raw + b' ', m)

    def test_success_updates_only_two_services_after_backup(self):
        with tempfile.TemporaryDirectory() as name:
            m, engine, state, raw = self.fixture(Path(name))
            with patch.object(repair, 'preflight', return_value={'ok': True}), \
                 patch.object(repair.guard, 'compatible'), \
                 patch.object(repair, 'semantic_probe', return_value=self.data()):
                result = repair.deploy(m, engine, state)
            self.assertTrue(result['ok'])
            self.assertEqual((state / 'compose.before.json').read_bytes(), raw)
            self.assertEqual(engine.up_calls, [['backend', 'frontend']])
            self.assertFalse(result['database_changed'])

    def test_semantic_failure_rolls_back_original_images(self):
        with tempfile.TemporaryDirectory() as name:
            m, engine, state, raw = self.fixture(Path(name))
            with patch.object(repair, 'preflight', return_value={'ok': True}), \
                 patch.object(repair.guard, 'compatible'), \
                 patch.object(repair, 'semantic_probe', side_effect=repair.guard.ReleaseError('daily_saldo_missing')):
                with self.assertRaises(repair.guard.ReleaseError):
                    repair.deploy(m, engine, state)
            self.assertEqual(Path(m['compose_file']).read_bytes(), raw)
            self.assertTrue(json.loads((state / 'transaction.json').read_text())['rolled_back'])
            self.assertEqual(engine.up_calls, [['backend', 'frontend']] * 2)

    def test_concurrent_compose_edit_is_preserved(self):
        with tempfile.TemporaryDirectory() as name:
            m, engine, state, raw = self.fixture(Path(name))
            (state / 'compose.before.json').write_bytes(raw)
            edited = raw + b'\n'
            Path(m['compose_file']).write_bytes(edited)
            with self.assertRaises(repair.guard.ReleaseError):
                repair.rollback(m, engine, state)
            self.assertEqual(Path(m['compose_file']).read_bytes(), edited)

    def test_quiet_gate_failure_leaves_compose_unchanged(self):
        with tempfile.TemporaryDirectory() as name:
            m, engine, state, raw = self.fixture(Path(name))
            with patch.object(repair, 'preflight', return_value={'ok': True}), \
                 patch.object(engine, 'quiet', side_effect=repair.guard.ReleaseError('active_control_cycle')):
                with self.assertRaises(repair.guard.ReleaseError):
                    repair.deploy(m, engine, state)
            self.assertEqual(Path(m['compose_file']).read_bytes(), raw)
            self.assertEqual(engine.up_calls, [])

    def test_previous_attempt_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as name:
            m, engine, state, raw = self.fixture(Path(name))
            (state / 'compose.before.json').write_bytes(raw)
            with self.assertRaises(repair.guard.ReleaseError):
                repair.deploy(m, engine, state)


if __name__ == '__main__':
    unittest.main()
