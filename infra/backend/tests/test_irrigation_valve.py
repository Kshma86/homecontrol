import copy
import time
import unittest
import test_irrigation_service as fixtures


class ValveGuardTests(unittest.TestCase):
    def live(self, state='CLOSED'):
        item = {'json': {'online': True, 'state_valid': True, 'manual_valve': state, 'last_status_sec_ago': 0},
                'retain': False, 'timestamp': time.time(), 'received_monotonic': time.monotonic(), 'connection_generation': 1}
        return {'mqtt_connected': True, 'connection_generation': 1, 'topics': {'esp_nano_status': item}}

    def test_only_fresh_exact_closed_enables_scheduler(self):
        for state in ('CLOSED', 'OPEN', 'BETWEEN', 'CONFLICT', 'UNKNOWN', 'OPEN CLOSED', None):
            live = self.live(state)
            service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda: live)
            guard = service.manual_valve_scheduler_guard()
            self.assertEqual(guard['blocked'], state != 'CLOSED', state)

    def test_historical_closed_never_authorizes_without_live_evidence(self):
        service = fixtures.IrrigationServiceTest().service(fetch_one=lambda *args: {'v_text': 'CLOSED', 'ts': time.time()})
        self.assertTrue(service.manual_valve_scheduler_guard()['blocked'])

    def test_stale_retained_offline_and_prior_connection_closed_are_blocked(self):
        for mutate in (lambda x: x.update(mqtt_connected=False),
                       lambda x: x['topics']['esp_nano_status'].update(retain=True),
                       lambda x: x['topics']['esp_nano_status'].update(connection_generation=0),
                       lambda x: x['topics']['esp_nano_status']['json'].update(last_status_sec_ago=10000),
                       lambda x: x['topics']['esp_nano_status']['json'].update(state_valid=False)):
            live = self.live(); mutate(live)
            service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda: live)
            self.assertTrue(service.manual_valve_scheduler_guard()['blocked'])

    def test_new_policy_set_uses_existing_correlated_config_channel(self):
        service = fixtures.IrrigationServiceTest().service()
        result, status = service.nano_config({'key': 'valve_manual_auto_close', 'value': '0'})
        self.assertEqual(status, 200); self.assertEqual(result['stage'], 'sent')
        self.assertEqual(service.published[-1][1]['request_id'], result['request_id'])
        self.assertNotIn('saved', result)
