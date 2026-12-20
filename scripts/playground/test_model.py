"""Safety and failure semantics, independent of MQTT transport mocks."""
import copy
import json
import unittest

from model import MAX_COMMANDS, SCHEMA, Simulator, encoded, namespace, replay_envelope


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.run_id = 'a' * 32
        self.sim = Simulator(self.run_id)
        self.topic = namespace(self.run_id) + '/command'
        self.value = dict(schema=SCHEMA, run_id=self.run_id, request_id='b' * 32,
                          origin='synthetic', device='sim-relay', action={'value': True},
                          issued_at=100, ttl_seconds=20, simulate='ok')

    def deliver(self, value=None, **changes):
        options = dict(topic=self.topic, raw=encoded(self.value if value is None else value), retained=False, now=101)
        options.update(changes)
        return self.sim.handle(**options)

    def rejected(self, value=None, **options):
        before = copy.deepcopy(self.sim.states)
        result, events = self.deliver(value, **options)
        self.assertFalse(result['ok'])
        self.assertFalse(result['applied'])
        self.assertFalse(events)
        self.assertEqual(self.sim.states, before)

    def test_exact_identity_topic_and_origin(self):
        for field, value in [('run_id', 'c' * 32), ('origin', 'backup-replay'),
                             ('device', 'real-household-plug'), ('request_id', '../device'),
                             ('schema', 'hc.command.v1')]:
            with self.subTest(field=field):
                self.rejected(dict(self.value, **{field: value}))
        self.rejected(topic='homecontrol/cmd/tuya/device/switch')
        self.rejected(dict(self.value, extra=True))

    def test_retained_commands_cannot_change_state(self):
        self.rejected(retained=True)
        self.assertEqual(self.sim.applied, 0)

    def test_stale_future_and_invalid_expiry(self):
        for changes in [dict(issued_at=0), dict(issued_at=110), dict(ttl_seconds=0),
                        dict(ttl_seconds=31), dict(ttl_seconds=True), dict(issued_at=False)]:
            with self.subTest(changes=changes):
                self.rejected(dict(self.value, **changes))
        self.rejected(now=120)

    def test_switch_does_not_coerce_unknown_values(self):
        for value in (1, 0, 'true', [], None, {'value': True}):
            self.rejected(dict(self.value, action={'value': value}))

    def test_climate_bounded_and_typed(self):
        value = dict(self.value, device='sim-climate', action={'power': True, 'setpoint_c': 23})
        result, states = self.deliver(value)
        self.assertTrue(result['applied'])
        self.assertEqual(states[0]['state']['setpoint_c'], 23)
        for action in ({'power': True, 'setpoint_c': 31}, {'power': 1, 'setpoint_c': 22},
                       {'power': True, 'setpoint_c': True}, {'power': True},
                       {'power': True, 'setpoint_c': 22, 'address': '192.168.1.72'}):
            self.rejected(dict(value, request_id='d' * 32, action=action))

    def test_duplicate_applies_once_and_conflict_is_rejected(self):
        first, _ = self.deliver()
        self.assertTrue(first['applied'])
        second, states = self.deliver()
        self.assertTrue(second['duplicate'])
        self.assertFalse(second['applied'])
        self.assertFalse(states)
        self.rejected(dict(self.value, action={'value': False}))
        self.assertEqual(self.sim.applied, 1)

    def test_lost_ack_retry_reports_without_reapplying(self):
        value = dict(self.value, simulate='ack_lost')
        first, states = self.deliver(value)
        self.assertTrue(first['ack_suppressed'])
        self.assertEqual(len(states), 1)
        second, states = self.deliver(value)
        self.assertTrue(second['duplicate'])
        self.assertFalse(second['ack_suppressed'])
        self.assertFalse(states)
        self.assertEqual(self.sim.applied, 1)

    def test_offline_and_rejection_do_not_apply_on_retry(self):
        for fault in ('reject', 'offline'):
            value = dict(self.value, request_id=('c' if fault == 'reject' else 'd') * 32, simulate=fault)
            self.rejected(value)
            result, _ = self.deliver(value)
            self.assertTrue(result['duplicate'])
            self.assertFalse(result['ok'])

    def test_invalid_json_and_oversize_payload(self):
        for raw in (b'', b'[]', b'null', b'\xff', b'{' + b'x' * 4096,
                    b'{"schema": "a", "schema": "b"}',
                    encoded(self.value).replace(b'100', b'NaN')):
            self.rejected(raw=raw)

    def test_ledger_never_evicts_earlier_command(self):
        for i in range(MAX_COMMANDS):
            self.deliver(dict(self.value, request_id=f'{i:032x}'))
        self.rejected(dict(self.value, request_id='f' * 32))
        result, _ = self.deliver(dict(self.value, request_id='0' * 32))
        self.assertTrue(result['duplicate'])
        self.assertEqual(self.sim.applied, MAX_COMMANDS)

    def test_emitted_state_cannot_mutate_internal_model(self):
        _, states = self.deliver()
        states[0]['state']['switch'] = False
        self.assertTrue(self.sim.states['sim-relay']['switch'])

    def test_output_is_explicitly_simulated(self):
        result, states = self.deliver()
        for value in [result, *states]:
            self.assertTrue(value['simulated'])
            self.assertFalse(value['physical_execution'])
            self.assertFalse(value['control_eligible'])

    def test_new_run_cannot_replay_previous_run_commands(self):
        new = Simulator('c' * 32)
        result, states = new.handle(namespace('c' * 32) + '/command', encoded(self.value), retained=False, now=101)
        self.assertFalse(result['ok'])
        self.assertFalse(states)

    def test_replay_preserves_time_and_provenance(self):
        record = dict(measured_at='2026-12-14T12:00:00+00:00', metric='power_w', value=42.5,
                      source_ref='b' * 64, archive_sha256='c' * 64)
        result = replay_envelope(record, self.run_id, 1800000000)
        self.assertEqual(result['measured_at'], record['measured_at'])
        self.assertEqual(result['value'], record['value'])
        self.assertEqual(result['source_ref'], record['source_ref'])
        self.assertFalse(result['control_eligible'])
        self.assertEqual(result['origin'], 'backup-replay')
        for changes in (dict(measured_at='2026-12-14T12:00:00'), dict(measured_at='2030-01-01T00:00:00+00:00'),
                        dict(metric='../command'), dict(metric=None), dict(value=True),
                        dict(archive_sha256='invalid'), dict(source_ref='invalid')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replay_envelope(dict(record, **changes), self.run_id, 1800000000)


if __name__ == '__main__':
    unittest.main(verbosity=2)
