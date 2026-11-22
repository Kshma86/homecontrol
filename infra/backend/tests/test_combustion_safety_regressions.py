"""Exercise the failures found in the 2026-11-17 extractor audit, without I/O."""
import ast
import contextlib
from copy import deepcopy
import io
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch

from tests import test_combustion_safety_service as fixtures
from tests import test_power_wall_service as power_wall_fixtures


class CombustionRegressionTest(unittest.TestCase):
    def setUp(self):
        fixtures.CombustionSafetyServiceTest.setUp(self)
        self.wall, self.mono = 1200., 500.
        self.addCleanup(patch.stopall)
        patch('combustion_safety_service.time.time', side_effect=lambda: self.wall).start()
        patch('combustion_safety_service.time.monotonic', side_effect=lambda: self.mono).start()
        self.service.tick()
        self.transport = Mock(return_value=(True, 'sent'))

    def advance(self, seconds):
        self.wall += seconds
        self.mono += seconds

    def send(self, topic='zigbee/extractor/set', payload=None, retain=False):
        return self.service.command(topic, {'state': 'ON'} if payload is None else payload,
                                    self.transport, retain=retain)

    def latch(self):
        self.states[3]['carbon_monoxide'] = True
        self.service.tick()
        self.states[3]['carbon_monoxide'] = False
        self.advance(1)
        return self.service.tick()

    def sample(self, key, value, *, retained=False):
        self.states[1][key] = value
        self.sample_ts[1, key] = self.wall
        self.sample_meta[1, key] = {'retained': retained}

    def test_healthy_start_and_unconditional_off_are_allowed(self):
        self.assertTrue(self.send()[0])
        self.latch()
        self.assertTrue(self.send(payload={'state': 'OFF'})[0])
        self.assertTrue(self.send('zigbee/extractor/set/state', 'OFF')[0])

    def test_latch_blocks_manual_toggle_countdown_and_serialized_on(self):
        self.latch()
        for topic, payload in [('zigbee/extractor/set', {'state': 'ON'}),
                               ('zigbee/extractor/set', {'state': 'TOGGLE'}),
                               ('zigbee/extractor/set/state', 'ON'),
                               ('zigbee/extractor/set', '{"state":"ON"}'),
                               ('zigbee/extractor/set/countdown', 60),
                               ('zigbee/extractor/set', {'state': 'OFF', 'countdown': 10})]:
            with self.subTest(payload=payload):
                self.assertFalse(self.send(topic, payload)[0])
        self.transport.assert_not_called()

    def test_only_durable_ack_releases_start_inhibit(self):
        self.latch()
        self.assertFalse(self.send()[0])
        self.service.acknowledge()
        self.assertTrue(self.send()[0])

    def test_failed_ack_cannot_release_start_inhibit(self):
        self.latch()
        self.runtime_store.fail_save = True
        with self.assertRaises(RuntimeError):
            self.service.acknowledge()
        self.assertFalse(self.send()[0])
        self.transport.assert_not_called()

    def test_stale_or_unknown_snapshot_blocks_start_but_off_is_allowed(self):
        self.advance(6)
        self.assertFalse(self.send()[0])
        self.assertTrue(self.send(payload={'state': 'OFF'})[0])
        self.sample_ts[1, 'power'] = self.wall-400
        self.service.tick()
        self.assertFalse(self.send()[0])

    def test_alarm_arriving_since_last_tick_blocks_start(self):
        for key, value in [('carbon_monoxide', True), ('carbon_monoxide_value', 30), ('fault', True)]:
            with self.subTest(key=key):
                old = deepcopy(self.states[3])
                self.states[3][key] = value
                self.assertFalse(self.send()[0])
                self.states[3] = old
        self.transport.assert_not_called()

    def test_smoke_fault_arriving_since_last_tick_blocks_start(self):
        self.states[4]['trouble'] = True
        self.assertFalse(self.send()[0])
        self.transport.assert_not_called()

    def test_retained_start_is_always_rejected(self):
        self.assertFalse(self.send(retain=True)[0])
        self.transport.assert_not_called()

    def test_missing_runtime_and_changed_binding_block_start(self):
        self.service._runtime_loaded = False
        self.assertFalse(self.send()[0])
        self.service._runtime_loaded = True
        original = self.service.binding_entity_id
        self.service.binding_entity_id = lambda k: 4 if k == 'combustion_co_sensor' else original(k)
        self.assertFalse(self.send()[0])

    def test_lookup_failure_does_not_authorize_start(self):
        self.service.fetch_one = Mock(side_effect=RuntimeError('DB unavailable'))
        self.assertFalse(self.send()[0])
        self.transport.assert_not_called()

    def test_missing_config_is_not_treated_as_intentionally_disabled(self):
        original = self.service.fetch_one
        self.service.fetch_one = lambda sql, params=None: None if 'combustion_safety_config' in sql else original(sql, params)
        self.assertFalse(self.send()[0])
        self.assertTrue(self.service.tick()['latched'])
        self.transport.assert_not_called()

    def test_unrelated_devices_and_read_requests_are_unaffected(self):
        self.latch()
        self.assertTrue(self.send('zigbee/other/set', {'state': 'ON'})[0])
        self.assertTrue(self.send('zigbee/extractor/get', {'state': ''})[0])
        self.assertEqual(self.transport.call_count, 2)

    def test_public_light_commands_cannot_override_enabled_guard(self):
        for payload in ({'state': 'OFF'}, {'color': {'x': .2, 'y': .3}}, {'effect': 'blink'}):
            self.assertFalse(self.send('zigbee/light/set', payload)[0])
        self.transport.assert_not_called()

    def test_always_on_and_manual_power_wall_respect_latch(self):
        self.latch()
        service = power_wall_fixtures.PowerWallServiceTest().service()
        row = dict(entity_id=1, entity_name='Extractor', platform='zigbee', topic_base='zigbee/extractor')
        service.climate_delay_tick = lambda: None
        service.fetch_all = lambda *args: [row]
        service.publish_mqtt = lambda topic, payload: self.service.command(topic, payload, self.transport)
        service.command_entity = lambda _: row
        service.cancel_climate_start = lambda _: None
        with contextlib.redirect_stdout(io.StringIO()):
            service.guard_tick()
        self.assertFalse(service.switch_command(1, True)[1]['ok'])
        self.transport.assert_not_called()

    def test_latched_alarm_stops_even_before_motor_debounce(self):
        snapshot = self.latch()
        self.assertFalse(snapshot['danger'])
        self.assertFalse(snapshot['fan_active'])
        self.assertIsNotNone(self.service.shutdown_command)
        self.assertEqual(self.service.shutdown_command.payload, {'state': 'OFF'})

    def test_low_power_without_relay_off_cannot_confirm_shutdown(self):
        self.latch()
        self.sample('power', 0)
        self.sample('switch_state', True)
        self.service.tick()
        self.assertIsNone(self.service.shutdown_command.observed_at)
        self.sample('switch_state', False)
        self.service.tick()
        self.assertIsNotNone(self.service.shutdown_command.observed_at)

    def test_later_relay_on_rearms_while_motor_is_still_idle(self):
        self.latch()
        self.sample('power', 0)
        self.sample('switch_state', False)
        self.service.tick()
        old = self.service.shutdown_command
        self.advance(1)
        self.sample('switch_state', True)
        self.service.tick()
        self.assertIsNot(self.service.shutdown_command, old)
        self.assertEqual(self.service.shutdown_command.attempts, 1)
        self.assertFalse(self.service.fan_active)

    def test_retained_relay_on_does_not_reset_retry_budget(self):
        self.latch()
        self.sample('power', 0)
        self.sample('switch_state', False)
        self.service.tick()
        old = self.service.shutdown_command
        self.advance(1)
        self.sample('switch_state', True, retained=True)
        self.service.tick()
        self.assertIs(self.service.shutdown_command, old)

    def test_jitter_margin_is_bounded_and_unknown_has_purple_signal(self):
        self.sample_ts[1, 'power'] = self.wall-301
        self.assertEqual(self.service.tick()['level'], 'idle')
        self.sample_ts[1, 'power'] = self.wall-316
        snapshot = self.service.tick()
        self.assertEqual(snapshot['level'], 'unknown')
        desired = snapshot['actuation']['indicator']['desired']
        self.assertEqual(desired['state'], 'ON')
        self.assertEqual(desired['color'], self.service._hex_to_xy('#8000ff'))
        self.assertFalse(self.send()[0])

    def test_explicit_shorter_input_age_is_respected(self):
        self.service.input_max_age_seconds = 30
        self.sample_ts[1, 'power'] = self.wall-31
        self.assertEqual(self.service.tick()['level'], 'unknown')

    def test_smoke_faults_block_health_and_ack_without_false_fire_alarm(self):
        self.latch()
        for key in ('trouble', 'battery_defect', 'fault'):
            with self.subTest(key=key):
                self.states[4][key] = True
                state = self.service.tick()
                self.assertFalse(state['input_health']['smoke'])
                self.assertTrue(state['input_health']['smoke_fault'])
                self.assertFalse(state['danger'])
                with self.assertRaises(ValueError):
                    self.service.acknowledge()
                self.states[4].pop(key)

    def test_invalid_or_retained_smoke_fault_clear_is_untrusted(self):
        for value, retained in [('unknown', False), (False, True)]:
            self.states[4]['trouble'] = value
            self.sample_meta[4, 'trouble'] = {'retained': retained}
            self.assertFalse(self.service.tick()['input_health']['smoke'])

    def test_fault_only_sensor_cannot_substitute_for_smoke_state(self):
        self.states[4] = {'trouble': False}
        self.assertFalse(self.service.tick()['input_health']['smoke'])

    def test_real_smoke_alarm_still_latches_and_shutdowns_with_fault(self):
        self.states[4].update(smoke=True, trouble=True)
        state = self.service.tick()
        self.assertTrue(state['danger'])
        self.assertTrue(state['latched'])
        self.assertEqual(state['actuation']['shutdown']['desired'], {'state': 'OFF'})

    def test_idle_wire_command_is_plain_off_without_effects_or_device_config(self):
        payloads = [p for t, p in self.all_published if t == 'zigbee/light/set']
        self.assertEqual(payloads, [{'state': 'OFF', 'transition': 0}])
        self.assertFalse(self.service.state_payload()['actuation']['automatic_effect_commands'])
        self.assertFalse(self.service.state_payload()['actuation']['effect_state_readable'])

    def test_no_periodic_effect_or_device_config_even_after_minutes_and_live_off_reports(self):
        for _ in range(8):
            self.advance(60)
            self.states.setdefault(2, {})['switch_state'] = False
            self.sample_ts[2, 'switch_state'] = self.wall
            self.sample_meta[2, 'switch_state'] = {'retained': False}
            self.service.tick()
        payloads = [p for t, p in self.all_published if t == 'zigbee/light/set']
        self.assertEqual(payloads, [{'state': 'OFF', 'transition': 0}])

    def test_alarm_wire_command_contains_only_state_color_brightness_and_transition(self):
        self.states[3]['carbon_monoxide'] = True
        self.service.tick()
        wire = self.all_published[-1][1]
        self.assertEqual(set(wire), {'state', 'color', 'brightness', 'transition'})
        self.assertEqual(wire['state'], 'ON')
        self.assertEqual(wire['color'], self.service._hex_to_xy('#ff0000'))

    def test_off_preview_cannot_extinguish_enabled_alarm(self):
        self.latch()
        before = len(self.all_published)
        with self.assertRaises(ValueError):
            self.service.preview_indicator('off')
        self.assertEqual(len(self.all_published), before)

    def test_delayed_preview_worker_cannot_start_after_reenable(self):
        self.config['enabled'] = False
        self.service.tick()
        workers = []
        class DelayedThread:
            def __init__(self, *, target, **kwargs): self.target = target
            def start(self): workers.append(self.target)
        with patch('combustion_safety_service.threading.Thread', DelayedThread):
            self.service.preview_indicator('green')
        self.config['enabled'] = True
        self.states[3]['carbon_monoxide'] = True
        self.service.tick()
        before = len(self.all_published)
        workers[0]()
        self.assertEqual(len(self.all_published), before)
        self.assertEqual(self.published[-1][1]['color'], self.service._hex_to_xy('#ff0000'))

    def test_running_preview_is_cancelled_before_alarm_red_and_sends_no_late_off(self):
        self.config['enabled'] = False
        self.service.tick()
        entered = threading.Event()
        raw = self.service.publish_mqtt
        def publish(topic, payload):
            result = raw(topic, payload)
            if payload.get('brightness') == 50:
                entered.set()
            return result
        self.service.publish_mqtt = publish
        self.service.preview_indicator('green')
        self.assertTrue(entered.wait(2))
        workers = [t for t in threading.enumerate() if t.name == 'combustion-light-preview-green']
        self.config['enabled'] = True
        self.states[3]['carbon_monoxide'] = True
        self.service.tick()
        for worker in workers:
            worker.join(1)
            self.assertFalse(worker.is_alive())
        self.assertEqual(self.published[-1][1]['color'], self.service._hex_to_xy('#ff0000'))

    def test_failed_preview_worker_releases_lamp_for_normal_cleanup(self):
        self.config['enabled'] = False
        self.service.tick()
        workers = []
        class DelayedThread:
            def __init__(self, *, target, **kwargs): self.target = target
            def start(self): workers.append(self.target)
        with patch('combustion_safety_service.threading.Thread', DelayedThread):
            self.service.preview_indicator('green')
        with patch.object(self.service, 'config', side_effect=RuntimeError('DB unavailable')):
            with contextlib.redirect_stdout(io.StringIO()):
                workers[0]()
        self.assertEqual(self.service.preview_until, 0)
        self.assertTrue(self.service._preview_cancel.is_set())

    def test_config_rejects_invalid_timing_and_ambiguous_booleans(self):
        for change in ({'pulse_seconds': 0}, {'pulse_seconds': 10}, {'fan_on_seconds': -1},
                       {'green_interval_seconds': 1.5}, {'co_shutdown_ppm': float('nan')},
                       {'enabled': 'false'}, {'auto_shutdown': 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.service.update_config(change)

    def test_public_app_publisher_invokes_guard_before_transport(self):
        source = Path(__file__).resolve().parents[1].joinpath('app.py').read_text()
        fn = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'publish_mqtt')
        module = ast.Module(body=[fn], type_ignores=[])
        transport = Mock()
        namespace = dict(Any=object, Tuple=tuple, CLIMATE_BASE_TOPIC='climate',
                         get_combustion_safety_service=lambda: self.service,
                         get_mqtt_client_service=lambda: transport)
        # Runtime annotation subscripting needs typing.Tuple, not built-in tuple.
        from typing import Tuple
        namespace['Tuple'] = Tuple
        exec(compile(module, 'app.py', 'exec'), namespace)
        self.latch()
        self.assertFalse(namespace['publish_mqtt']('zigbee/extractor/set', {'state': 'ON'})[0])
        transport.publish.assert_not_called()

    def test_start_waits_for_inflight_alarm_decision_and_is_then_rejected(self):
        evaluating, release, finished = threading.Event(), threading.Event(), threading.Event()
        original = self.service._evaluate
        def evaluate(now):
            evaluating.set()
            if not release.wait(2):
                raise RuntimeError('test evaluation timed out')
            return original(now)
        self.service._evaluate = evaluate
        self.states[3]['carbon_monoxide'] = True
        worker = threading.Thread(target=self.service.tick)
        command = threading.Thread(target=lambda: (self.send(), finished.set()))
        worker.start()
        try:
            self.assertTrue(evaluating.wait(1))
            command.start()
            self.assertFalse(finished.wait(.05))
        finally:
            release.set()
            worker.join(2)
            if command.ident:
                command.join(2)
        self.assertFalse(worker.is_alive())
        self.assertFalse(command.is_alive())
        self.transport.assert_not_called()


if __name__ == '__main__':
    unittest.main()
