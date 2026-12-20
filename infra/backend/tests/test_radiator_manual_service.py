import ast
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from radiator_manual_service import (ManualCommandError, RadiatorManualService,
                                     command_payload, readback_matches)

ID = '4d5d6edb-65bb-4447-81c7-7fce750ebae4'
ID2 = '4d5d6edb-65bb-4447-81c7-7fce750ebae5'
BODY = dict(request_id=ID, system_mode='heat', occupied_heating_setpoint=20)
BINDING = dict(thermostat={'topic_base': 'zigbee/0xa4c1385b77eef48c'},
               window={'topic_base': 'zigbee/0x2222222222222222'}, manual_control_enabled=True)


class ValidationTest(unittest.TestCase):
    def test_only_documented_modes_and_half_degree_targets(self):
        self.assertEqual(command_payload(BODY)[1], dict(temporary_mode_mode='disabled', system_mode='heat', occupied_heating_setpoint=20))
        for mode in ('auto', 'off'):
            self.assertNotIn('occupied_heating_setpoint', command_payload(dict(request_id=ID, system_mode=mode))[1])
        for target in (5, 30, 20.5):
            self.assertEqual(command_payload({**BODY, 'occupied_heating_setpoint': target})[1]['occupied_heating_setpoint'], target)

    def test_invalid_payloads_cannot_control_hardware(self):
        for body in (None, [], {}, {**BODY, 'topic': 'other/set'}, {**BODY, 'retain': True},
                     {**BODY, 'request_id': 'bad'}, {**BODY, 'system_mode': []},
                     {**BODY, 'system_mode': 'off'}, {**BODY, 'system_mode': 'boost'}):
            with self.subTest(body=body), self.assertRaises(ManualCommandError): command_payload(body)
        for target in (True, None, '20', float('nan'), float('inf'), 4, 31, 20.1):
            with self.subTest(target=target), self.assertRaises(ManualCommandError):
                command_payload({**BODY, 'occupied_heating_setpoint': target})

    def test_readback_must_be_later_nonretained_fresh_and_complete(self):
        command = dict(created_at=1000, payload=command_payload(BODY)[1])
        values = {k: dict(value=v, ts=1001, meta={'retained': False}) for k, v in command['payload'].items()}
        self.assertTrue(readback_matches(command, values, 1002))
        for changed in ({'ts': 999}, {'ts': 1000}, {'ts': 1100}, {'meta': {'retained': True}}, {'meta': {}}, {'value': False}, {'value': 'auto'}):
            bad = deepcopy(values); bad['system_mode'].update(changed)
            with self.subTest(changed=changed): self.assertFalse(readback_matches(command, bad, 1002))
        self.assertFalse(readback_matches(command, values, 1202))
        values.pop('temporary_mode_mode')
        self.assertFalse(readback_matches(command, values, 1002))


class ManualServiceTest(unittest.TestCase):
    def setUp(self):
        self.rows = {}
        self.states = []
        self.binding = dict(entity_id=2, thermostat_entity_id=2, window_entity_id=3,
                            monitor_only=True, target_temperature=20, platform='zigbee',
                            ext_id='0xa4c1385b77eef48c', model='TRV-ZBT', topic_base='zigbee/0xa4c1385b77eef48c',
                            window_ext_id='0x2222222222222222', window_platform='zigbee',
                            window_topic_base=BINDING['window']['topic_base'])
        self.publisher = Mock(return_value=(True, 'published'))
        self.service = RadiatorManualService(self.all, self.one, self.execute, self.publisher, binding_config=BINDING)
        clock = patch('radiator_manual_service.time.time', return_value=1001); clock.start(); self.addCleanup(clock.stop)

    def one(self, sql, params=()):
        if 'to_regclass' in sql: return {'relation': 'hc.radiator_manual_command'}
        if 'from hc.radiator_monitor r' in sql: return self.binding
        if 'where id=' in sql: return deepcopy(self.rows.get(params[0]))
        return deepcopy(list(self.rows.values())[-1]) if self.rows else None

    def all(self, sql, params=()):
        return deepcopy(self.states if 'hc.entity_state' in sql else list(self.rows.values())[::-1])

    def execute(self, sql, params=()):
        if 'insert into' in sql:
            request_id, entity, topic, payload = params
            if request_id in self.rows: return None
            row = dict(id=request_id, entity_id=entity, topic=topic, payload=json.loads(payload), status='pending', created_at=1000)
            self.rows[request_id] = row
        elif "status='superseded'" in sql:
            for key, row in self.rows.items():
                if key != params[0] and row['status'] in {'pending','published','unconfirmed'}: row['status'] = 'superseded'
            return None
        elif 'publish_ok=' in sql:
            row = self.rows[params[2]]; row.update(status=params[0], publish_ok=params[1])
        else:
            row = self.rows[params[0]]
            row['status'] = 'observed' if "status='observed'" in sql else 'unconfirmed'
        return deepcopy(row)

    def test_explicit_command_publishes_exact_bound_topic_nonretained_qos_one(self):
        def publish(topic, payload, **kwargs):
            self.assertEqual(self.rows[ID]['status'], 'pending')
            self.assertEqual(topic, 'zigbee/0xa4c1385b77eef48c/set')
            self.assertEqual(kwargs, dict(qos=1, retain=False))
            self.assertEqual(json.loads(payload), command_payload(BODY)[1])
            return True, 'published'
        self.publisher.side_effect = publish
        self.assertEqual(self.service.submit(BODY)['status'], 'published')
        self.publisher.assert_called_once()

    def test_duplicate_id_never_resends_including_restart_and_pending_crash(self):
        self.service.submit(BODY)
        for status in ('pending', 'published', 'unconfirmed', 'observed'):
            self.rows[ID]['status'] = status
            restarted = RadiatorManualService(self.all, self.one, self.execute, self.publisher, binding_config=BINDING)
            self.assertEqual(restarted.submit(BODY)['status'], status)
        self.publisher.assert_called_once()

    def test_id_reuse_with_other_settings_is_conflict(self):
        self.service.submit(BODY)
        with self.assertRaises(ManualCommandError) as context: self.service.submit({**BODY, 'occupied_heating_setpoint': 21})
        self.assertEqual(context.exception.status, 409)
        self.publisher.assert_called_once()

    def test_missing_schema_wrong_topic_and_disabled_binding_never_publish(self):
        for binding in (None, {**self.binding, 'topic_base': 'zigbee/other'}, {**self.binding, 'model': 'other'}):
            self.binding = binding
            with self.assertRaises(ManualCommandError): self.service.submit(BODY)
        self.service.fetch_one = lambda *args: None
        with self.assertRaises(ManualCommandError): self.service.submit(BODY)
        self.publisher.assert_not_called()

    def test_claim_failure_never_publishes(self):
        self.service.execute_one = Mock(side_effect=TimeoutError('database unavailable'))
        with self.assertRaises(TimeoutError): self.service.submit(BODY)
        self.publisher.assert_not_called()

    def test_manual_opt_in_required_and_unconfigured_tick_does_no_io(self):
        for binding in (None, {**BINDING, 'manual_control_enabled': False}):
            forbidden = Mock(side_effect=AssertionError('Disabled I/O'))
            with patch('radiator_manual_service.load_binding', return_value=binding):
                service = RadiatorManualService(forbidden, forbidden, forbidden, forbidden)
            service.tick()
            self.assertFalse(service.state_payload()['available'])
            with self.assertRaises(ManualCommandError):
                service.submit(BODY)
            forbidden.assert_not_called()

    def test_another_explicit_installation_uses_its_own_exact_topic(self):
        other = deepcopy(BINDING)
        other['thermostat']['topic_base'] = 'zigbee/0x1111111111111111'
        self.binding.update(ext_id='0x1111111111111111', topic_base=other['thermostat']['topic_base'])
        service = RadiatorManualService(self.all, self.one, self.execute, self.publisher, binding_config=other)
        service.submit(BODY)
        self.assertEqual(self.publisher.call_args.args[0], 'zigbee/0x1111111111111111/set')

    def test_transport_failure_is_uncertain_and_never_retried(self):
        for result in (False, RuntimeError('socket timeout')):
            self.rows.clear(); self.publisher.reset_mock()
            self.publisher.side_effect = result if isinstance(result, Exception) else None
            self.publisher.return_value = False, 'timeout'
            self.assertEqual(self.service.submit(BODY)['status'], 'unconfirmed')
            self.service.submit(BODY); self.service.tick()
            self.publisher.assert_called_once()

    def test_post_publish_database_failure_does_not_replay_claim(self):
        execute = self.service.execute_one
        def fails(sql, params=()):
            if 'publish_ok=' in sql: raise TimeoutError('receipt DB update failed')
            return execute(sql, params)
        self.service.execute_one = fails
        with self.assertRaises(TimeoutError): self.service.submit(BODY)
        self.assertEqual(self.rows[ID]['status'], 'pending')
        self.service.submit(BODY)
        self.publisher.assert_called_once()

    def test_worker_observes_later_agreement_without_publishing(self):
        self.service.submit(BODY)
        self.states = [dict(key=k, v_num=v if type(v) is int else None, v_text=v if isinstance(v,str) else None,
                            ts=1001, meta={'retained':False}) for k,v in command_payload(BODY)[1].items()]
        self.service.tick()
        self.assertEqual(self.rows[ID]['status'], 'observed')
        self.publisher.assert_called_once()

    def test_timeout_unknown_can_later_observe_and_old_values_do_not_confirm(self):
        self.service.submit(BODY)
        with patch('radiator_manual_service.time.time', return_value=1121): self.service.tick()
        self.assertEqual(self.rows[ID]['status'], 'unconfirmed')
        self.states = [dict(key=k, v_num=v if type(v) is int else None, v_text=v if isinstance(v,str) else None,
                            ts=1121, meta={'retained':False}) for k,v in command_payload(BODY)[1].items()]
        with patch('radiator_manual_service.time.time', return_value=1122): self.service.tick()
        self.assertEqual(self.rows[ID]['status'], 'observed')

    def test_new_click_supersedes_earlier_waiting_command(self):
        self.service.submit(BODY)
        self.service.submit(dict(request_id=ID2,system_mode='off'))
        self.assertEqual(self.rows[ID]['status'], 'superseded')
        self.assertEqual(self.publisher.call_count, 2)

    def test_get_copy_has_no_io_and_stale_worker_disables_controls(self):
        self.service.tick()
        self.service.fetch_all = self.service.fetch_one = self.service.execute_one = Mock(side_effect=AssertionError('GET I/O'))
        self.assertTrue(self.service.state_payload()['available'])
        result = self.service.state_payload(); result['commands'].append({})
        self.assertFalse(self.service.state_payload()['commands'])
        with patch('radiator_manual_service.time.monotonic',return_value=self.service._checked+31):
            self.assertFalse(self.service.state_payload()['available'])
        self.publisher.assert_not_called()

    def test_read_and_worker_routes_do_not_call_submit(self):
        source = Path(__file__).resolve().parents[1]/'app.py'
        tree = ast.parse(source.read_text())
        for node in tree.body:
            if isinstance(node,ast.FunctionDef) and node.name in ('radiator_monitor','peripheral_supervision_tick'):
                self.assertNotIn('.submit(', ast.unparse(node))


if __name__ == '__main__': unittest.main()
