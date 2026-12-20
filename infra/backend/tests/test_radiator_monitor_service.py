import ast
import contextlib
import io
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from radiator_monitor_service import RadiatorMonitorService, build_decision

BINDING = dict(thermostat={'topic_base': 'zigbee/0x1111111111111111'},
               window={'topic_base': 'zigbee/0x2222222222222222'}, manual_control_enabled=False)


def sample(value, ts=1000, retained=False):
    return {'value': value, 'ts': ts, 'meta': {'retained': retained}}


class RadiatorDecisionTest(unittest.TestCase):
    def setUp(self):
        self.values = {k: sample(v) for k, v in dict(local_temperature=18.7, occupied_heating_setpoint=20,
            system_mode='heat', running_state='heat', fault_status='none', temporary_mode_mode='disabled',
            remote_temperature_linkage='OFF', battery=100).items()}

    def decision(self, contact=True, **kwargs):
        return build_decision(self.values, sample(contact), thermostat_online=True,
                              window_online=True, now=1001, **kwargs)

    def test_closed_window_allows_twenty_degree_shadow_only(self):
        data = self.decision()
        self.assertEqual(data['state'], 'normal')
        self.assertEqual(data['desired_target_temperature'], 20)
        self.assertTrue(data['monitor_only'])
        self.assertFalse(data['command_sent'])

    def test_open_window_blocks_even_when_thermostat_missing_or_extractor_running(self):
        self.values.clear()
        data = self.decision(False)
        self.assertEqual(data['state'], 'window_blocked')
        self.assertEqual(data['desired_mode'], 'off')
        self.assertIsNone(data['desired_target_temperature'])

    def test_old_contact_event_stays_known_with_confirmed_radio(self):
        data = build_decision(self.values, sample(True, 1), thermostat_online=True, window_online=True, now=1001)
        self.assertEqual(data['window_state'], 'closed')

    def test_unknown_retained_future_or_missing_meta_contact_cannot_allow(self):
        for row in (sample(None), sample(True, retained=True), sample(True, ts=1002),
                    {'value': True, 'ts': 1000}, sample('true')):
            with self.subTest(row=row):
                data = build_decision(self.values, row, thermostat_online=True, window_online=True, now=1001)
                self.assertEqual(data['state'], 'unknown')
                self.assertIsNone(data['desired_mode'])

    def test_window_radio_unknown_or_offline_cannot_allow(self):
        for radio in (None, False):
            data = build_decision(self.values, sample(True), thermostat_online=True, window_online=radio, now=1001)
            self.assertEqual(data['state'], 'unknown')

    def test_thermostat_stale_retained_or_future_cannot_allow(self):
        for row in (sample(18.7, ts=1), sample(18.7, retained=True), sample(18.7, ts=9002)):
            self.values['local_temperature'] = row
            data = build_decision(self.values, sample(True), thermostat_online=True, window_online=True, now=9001)
            self.assertEqual(data['state'], 'unknown')

    def test_invalid_measurement_and_fault_cannot_allow(self):
        for value in (True, '18.7', float('nan'), 100):
            self.values['local_temperature'] = sample(value)
            self.assertEqual(self.decision()['state'], 'unknown')
        self.values['local_temperature'] = sample(18.7)
        self.values['fault_status'] = sample('motor_fault')
        self.assertEqual(self.decision()['state'], 'unknown')

    def test_malformed_enum_payload_does_not_crash_or_allow(self):
        self.values['system_mode'] = sample({'bad': 'auto'})
        self.values['temporary_mode_mode'] = sample([])
        self.values['remote_temperature_linkage'] = sample({})
        self.assertEqual(self.decision()['state'], 'unknown')

    def test_overrides_and_deviating_target_are_visible(self):
        self.values.update({k: sample(v) for k, v in dict(system_mode='auto', temporary_mode_mode='boost',
            remote_temperature_linkage='ON', occupied_heating_setpoint=19).items()})
        codes = {w['code'] for w in self.decision()['warnings']}
        self.assertTrue({'weekly_schedule', 'temporary_override', 'remote_setpoint', 'target_differs'} <= codes)

    def test_disabled_temporary_target_thirty_is_not_active_override(self):
        self.values['temporary_mode_target_temperature'] = sample(30)
        self.assertNotIn('temporary_override', [w['code'] for w in self.decision()['warnings']])

    def test_heating_during_open_window_is_visible_without_claiming_physical_heat(self):
        codes = [w['code'] for w in self.decision(False)['warnings']]
        self.assertIn('heating_with_window_open', codes)


class RadiatorWorkerTest(unittest.TestCase):
    def setUp(self):
        self.config = dict(thermostat_entity_id=1, window_entity_id=2, target_temperature=20,
                           name='TRV', ext_id='0x1111111111111111', window_ext_id='0x2222222222222222',
                           model='TRV-ZBT', topic_base=BINDING['thermostat']['topic_base'],
                           window_name='Másik szoba ablaka', window_topic_base=BINDING['window']['topic_base'],
                           platform='zigbee', window_platform='zigbee', monitor_only=True)
        self.previous = None
        self.writes = []
        self.values = {k: sample(v) for k, v in dict(local_temperature=18.7, occupied_heating_setpoint=20,
            system_mode='heat', running_state='heat', fault_status='none').items()}
        def one(sql, params=None):
            if 'to_regclass' in sql: return {'relation': 'hc.radiator_monitor'}
            if 'from hc.radiator_monitor r' in sql: return self.config
            if "key='contact'" in sql: return {'v_bool': True, 'ts': 1000, 'meta': {'retained': False}}
            if 'select payload' in sql: return {'payload': self.previous} if self.previous else None
            raise AssertionError(sql)
        def all_rows(sql, params=None):
            if 'from hc.entity_state' in sql:
                return [{'key': k, 'v_bool': v['value'] if type(v['value']) is bool else None,
                         'v_num': v['value'] if type(v['value']) in (int, float) else None,
                         'v_text': v['value'] if type(v['value']) is str else None, **{x: v[x] for x in ('ts','meta')}}
                        for k, v in self.values.items()]
            return []
        def execute(sql, params):
            self.previous = json.loads(params[1])
            self.writes.append(self.previous)
            return {'id': len(self.writes)}
        self.service = RadiatorMonitorService(all_rows, one, execute, lambda ext: {'radio_online': True},
                                             binding_config=BINDING)
        self.addCleanup(patch.stopall)
        patch('radiator_monitor_service.time.time', return_value=1001).start()

    def test_worker_logs_changes_only_and_restart_does_not_duplicate(self):
        self.service.tick()
        self.service.tick()
        self.assertEqual(len(self.writes), 1)
        restarted = RadiatorMonitorService(self.service.fetch_all, self.service.fetch_one,
                                            self.service.execute_one, self.service.radio_status, binding_config=BINDING)
        restarted.tick()
        self.assertEqual(len(self.writes), 1)
        self.values['system_mode'] = sample('auto')
        restarted.tick()
        self.assertEqual(len(self.writes), 2)

    def test_get_is_independent_copy_and_has_no_io(self):
        self.service.tick()
        self.service.fetch_all = self.service.fetch_one = self.service.execute_one = Mock(side_effect=AssertionError('GET performed I/O'))
        result = self.service.state_payload()
        result['values'].clear()
        self.assertTrue(self.service.state_payload()['values'])

    def test_snapshot_expiry_clears_old_normal_decision(self):
        self.service.tick()
        with patch('radiator_monitor_service.time.monotonic', return_value=self.service._checked_at+31):
            result = self.service.state_payload()
        self.assertTrue(result['stale'])
        self.assertEqual(result['decision']['state'], 'unknown')
        self.assertIsNone(result['decision']['desired_mode'])

    def test_db_failure_marks_snapshot_failed_and_can_recover(self):
        self.service.tick()
        original = self.service.fetch_one
        self.service.fetch_one = Mock(side_effect=TimeoutError('DB timeout'))
        with self.assertRaises(TimeoutError): self.service.tick()
        self.assertFalse(self.service.state_payload()['ok'])
        self.assertEqual(self.service.state_payload()['decision']['state'], 'unknown')
        self.service.fetch_one = original
        self.service.tick()
        self.assertTrue(self.service.state_payload()['ok'])

    def test_missing_registration_has_no_schema_or_inventory_writes(self):
        self.service.fetch_one = lambda *a: None
        self.service.tick()
        self.assertFalse(self.service.state_payload()['registered'])
        self.assertEqual(self.writes, [])

    def test_removed_binding_clears_previous_decision_and_device_readings(self):
        self.service.tick()
        self.config = None
        self.service.tick()
        result = self.service.state_payload()
        self.assertFalse(result['registered'])
        self.assertNotIn('decision', result)
        self.assertNotIn('values', result)

    def test_wrong_device_or_window_topic_disables_monitor_without_writes(self):
        for field in ('ext_id', 'topic_base', 'window_ext_id', 'window_topic_base', 'model', 'platform'):
            before = len(self.writes)
            original = self.config[field]
            self.config[field] = 'wrong'
            self.service.tick()
            self.assertFalse(self.service.state_payload()['registered'])
            self.assertEqual(len(self.writes), before)
            self.config[field] = original

    def test_window_name_comes_from_inventory(self):
        self.service.tick()
        self.assertEqual(self.service.state_payload()['window']['name'], 'Másik szoba ablaka')

    def test_unconfigured_installation_performs_no_database_or_device_io(self):
        with patch('radiator_monitor_service.load_binding', return_value=None):
            forbidden = Mock(side_effect=AssertionError('Unconfigured I/O'))
            service = RadiatorMonitorService(forbidden, forbidden, forbidden, forbidden)
        service.tick()
        self.assertFalse(service.state_payload()['registered'])
        forbidden.assert_not_called()

    def test_module_and_route_have_no_device_command_path(self):
        module = Path(__file__).resolve().parents[1]/'radiator_monitor_service.py'
        source = module.read_text()
        self.assertNotIn('publish_mqtt', source)
        self.assertNotIn('/set', source)
        tree = ast.parse((module.parent/'app.py').read_text())
        route = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'radiator_monitor')
        self.assertIn('state_payload', ast.unparse(route))
        self.assertNotIn('.tick(', ast.unparse(route))

    def test_other_peripheral_failure_cannot_skip_radiator_supervision(self):
        from startup_service import run_guarded_callbacks
        tree = ast.parse((Path(__file__).resolve().parents[1]/'app.py').read_text())
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'peripheral_supervision_tick')
        calls = []
        def broken():
            calls.append('health')
            raise TimeoutError('other peripheral failed')
        namespace = {'run_guarded_callbacks': run_guarded_callbacks,
                     'get_peripheral_health_service': lambda: SimpleNamespace(tick=broken),
                     'get_radiator_monitor_service': lambda: SimpleNamespace(tick=lambda: calls.append('radiator')),
                     'get_radiator_manual_service': lambda: SimpleNamespace(tick=lambda: calls.append('feedback'))}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<peripheral wiring>', 'exec'), namespace)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(namespace['peripheral_supervision_tick'](), ['health'])
        self.assertEqual(calls, ['health', 'radiator', 'feedback'])
