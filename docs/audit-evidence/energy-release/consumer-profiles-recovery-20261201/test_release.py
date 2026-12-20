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
                return dict(Config={}, HostConfig={}, Id='ingest-id' if name == 'homecontrol-ingest' else name,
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
            with patch.object(repair, 'preflight', return_value={'ok': True, 'can_deploy_now': True}), \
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
            with patch.object(repair, 'preflight', return_value={'ok': True, 'can_deploy_now': True}), \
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
            with patch.object(repair, 'preflight', return_value={'ok': True, 'can_deploy_now': True}), \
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

    def profiles(self):
        path=Path(__file__).parents[2]/'energy-development/consumer-profiles-ui-20261201/inventory-snapshot.json'
        return json.loads(path.read_text())

    def test_real_inventory_snapshot_has_coherent_summary(self):
        self.assertEqual(repair.acceptable_profiles(self.profiles())['total'],19)

    def test_any_energy_approval_promotion_is_rejected(self):
        for key in ('energy_control_approved','constraints_complete','can_issue_energy_commands'):
            data=self.profiles();data['profiles'][0][key]=True
            with self.subTest(key=key),self.assertRaises(repair.guard.ReleaseError):
                repair.acceptable_profiles(data)

    def test_boiler_cannot_be_promoted_to_switch_candidate(self):
        data=self.profiles();meter=next(p for p in data['profiles'] if p['entity_id']==866)
        meter.update(kind='switch_candidate',switch_mapping=True,switch_command_supported=True)
        with self.assertRaisesRegex(repair.guard.ReleaseError,'boiler_measurement_only_violated'):
            repair.acceptable_profiles(data)

    def test_duplicate_identity_and_inconsistent_summary_are_rejected(self):
        data=self.profiles();data['profiles'].append(data['profiles'][0])
        with self.assertRaises(repair.guard.ReleaseError):repair.acceptable_profiles(data)
        data=self.profiles();data['summary']['total']=999
        with self.assertRaises(repair.guard.ReleaseError):repair.acceptable_profiles(data)

    def test_incomplete_or_wrong_contract_is_rejected(self):
        for changes in ({'complete':False},{'schema':'v2'},{'read_only':False},{'profiles':[]}):
            data=self.profiles();data.update(changes)
            with self.subTest(changes=changes),self.assertRaises(repair.guard.ReleaseError):
                repair.acceptable_profiles(data)

    def test_unrelated_restart_is_a_release_failure(self):
        m={'unrelated_containers':{'poller':dict(Id='same',Image='same',RestartCount=0,StartedAt='same')}}
        engine=unittest.mock.Mock()
        engine.inspect.return_value=dict(Id='same',Image='same',RestartCount=1,State={'StartedAt':'same'})
        with self.assertRaisesRegex(repair.guard.ReleaseError,'unrelated_runtime_changed'):
            repair.verify_unrelated(m,engine)

    def test_container_security_changes_are_not_accepted(self):
        before={'Config':{'Env':[]},'HostConfig':{},'Mounts':[]}
        after=copy.deepcopy(before);after['HostConfig']['CapAdd']=['SYS_ADMIN']
        with self.assertRaisesRegex(repair.guard.ReleaseError,'container_security_drift'):
            repair.compatible(before,after)

    def test_preflight_structure_mode_never_claims_deploy_readiness(self):
        with tempfile.TemporaryDirectory() as name:
            m,e,state,raw=self.fixture(Path(name))
            m.update(previous_attempt_state=str(state),release='fixture',disabled_flags=[],previous_backend_sources={},ingest_image_id=None)
            (state/'transaction.json').write_text(json.dumps({'rolled_back':True}))
            (state/'compose.before.json').write_bytes(raw)
            for role in m['services']:m['services'][role]['baseline_container_id']=role
            e.model=lambda p,resolve=True:{'services':{r:{'environment':{'TOKEN':'expected-secret'}} for r in m['services']}}
            e.image=lambda n:{'Config':{'Env':[]},'RootFS':{'Layers':['base']}}
            original=e.inspect
            def inspect(n):
                result=original(n);result['Config']={'Env':['TOKEN=actual-secret']};return result
            e.inspect=inspect;e.site_disabled=lambda *a:None
            with self.assertRaises(repair.guard.ReleaseError) as raised:repair.preflight(m,e)
            self.assertIn('TOKEN',raised.exception.details['different_values'])
            self.assertNotIn('secret',str(raised.exception)+json.dumps(raised.exception.details))
            result=repair.preflight(m,e,structure_only=True)
            self.assertFalse(result['release_ready']);self.assertFalse(result['protected_env_resolved'])
            self.assertEqual(result['scope'],'structure_only')
            e.quiet=unittest.mock.Mock(side_effect=repair.guard.ReleaseError('active_control_cycle',details={'power_sessions':1}))
            result=repair.preflight(m,e,structure_only=True)
            self.assertFalse(result['can_deploy_now']);self.assertEqual(result['quiet'],{'power_sessions':1})

    def test_active_preflight_does_not_create_backup_or_change_production(self):
        with tempfile.TemporaryDirectory() as name:
            m,e,state,raw=self.fixture(Path(name))
            with patch.object(repair,'preflight',return_value={'ok':True,'can_deploy_now':False}):
                with self.assertRaisesRegex(repair.guard.ReleaseError,'active_control_cycle'):
                    repair.deploy(m,e,state)
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw)
            self.assertFalse((state/'compose.before.json').exists())
            self.assertEqual(e.up_calls,[])

    def test_retry_rejects_an_unconfirmed_previous_rollback(self):
        with tempfile.TemporaryDirectory() as name:
            m,e,state,raw=self.fixture(Path(name));m['previous_attempt_state']=str(state)
            (state/'transaction.json').write_text(json.dumps({'rolled_back':False}))
            with self.assertRaisesRegex(repair.guard.ReleaseError,'previous_attempt_not_rolled_back'):
                repair.preflight(m,e)
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw)

    def test_retry_rejects_a_mismatching_previous_compose_backup(self):
        with tempfile.TemporaryDirectory() as name:
            m,e,state,raw=self.fixture(Path(name));m['previous_attempt_state']=str(state)
            (state/'transaction.json').write_text(json.dumps({'rolled_back':True}))
            (state/'compose.before.json').write_bytes(raw+b'\n')
            with self.assertRaisesRegex(repair.guard.ReleaseError,'previous_backup_mismatch'):
                repair.preflight(m,e)
            self.assertEqual(Path(m['compose_file']).read_bytes(),raw)


if __name__ == '__main__':
    unittest.main()
