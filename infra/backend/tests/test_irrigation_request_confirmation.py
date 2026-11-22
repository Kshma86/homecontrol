import time
import unittest
from irrigation_request_confirmation import request_sample_reason
import test_irrigation_service as fixtures


class RequestConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.sample = {
            'state_valid': True, 'gateway_boot_id': 'gw-1', 'nano_boot_id': 4,
            'request_protocol': 3, 'sample_request_session': 8, 'sample_request_id': 20,
            'request_session': 8, 'request_session_ready': True,
            'online': True, 'valve': 'OPEN', 'last_status_sec_ago': 0,
        }
        self.ack = {
            'client_request_id': 'client-1', 'channel': 'valve', 'command': 'VALVE',
            'argument': 'OPEN', 'stage': 'accepted', 'accepted': True, 'request_protocol': 3,
            'gateway_boot_id': 'gw-1', 'nano_boot_id': 4, 'request_session': 8, 'request_id': 20,
            'physical_confirmed': False,
        }
        meta = {'retain': False, 'timestamp': time.time(), 'received_monotonic': time.monotonic(), 'connection_generation': 1}
        self.live = {'mqtt_connected': True, 'connection_generation': 1,
                     'topics': {'esp_nano_status': {**meta, 'json': self.sample}, 'cmd_ack': {**meta, 'json': self.ack}}}

    def reason(self):
        return request_sample_reason(self.live, self.sample, 'client-1', 'OPEN')

    def test_exact_acceptance_and_sample_match(self):
        self.assertIsNone(self.reason())
        self.sample['sample_request_id'] = 21
        self.assertIsNone(self.reason())

    def test_sent_is_not_accepted(self):
        self.ack.update(stage='sent', accepted=None)
        self.assertEqual(self.reason(), 'nano_acceptance_not_observed')

    def test_ack_alone_cannot_confirm_physical_open(self):
        self.sample['valve'] = 'MOVING_OPEN'
        service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda: self.live)
        state = service.live_valve_state(after_monotonic=time.monotonic(), client_request_id='client-1', expected_argument='OPEN')
        self.assertFalse(state['motor_fully_open'])
        self.sample['valve'] = 'OPEN'
        self.assertTrue(service.live_valve_state(after_monotonic=time.monotonic(), client_request_id='client-1', expected_argument='OPEN')['motor_fully_open'])

    def test_other_client_or_other_action_does_not_match(self):
        self.ack['client_request_id'] = 'older-client'
        self.assertEqual(self.reason(), 'nano_acceptance_not_observed')
        self.ack['client_request_id'] = 'client-1'
        self.ack['argument'] = 'CLOSE'
        self.assertEqual(self.reason(), 'nano_acceptance_not_observed')

    def test_other_boot_or_session_is_rejected(self):
        for field, value in [('gateway_boot_id','gw-2'),('nano_boot_id',5)]:
            original=self.sample[field];self.sample[field]=value
            self.assertEqual(self.reason(),'different_controller_boot');self.sample[field]=original
        self.sample['sample_request_session']=9
        self.assertEqual(self.reason(),'sample_precedes_request')

    def test_older_sample_and_non_integer_ids_rejected(self):
        for value in (19, True, '20', 0, None):
            self.sample['sample_request_id']=value
            self.assertEqual(self.reason(),'sample_precedes_request')

    def test_retained_ack_rejected_but_raw_history_can_match(self):
        self.live['topics']['cmd_ack']['retain']=True
        self.assertEqual(self.reason(),'nano_acceptance_not_observed')
        self.live['raw']=[{'retain':False,'timestamp':time.time(),'json':self.ack}]
        self.assertIsNone(self.reason())

    def test_invalidated_sample_rejected(self):
        self.sample['state_valid']=False
        self.assertEqual(self.reason(),'invalidated_sample')

    def test_legacy_keeps_existing_temporal_checks(self):
        self.sample['request_protocol']=1
        self.assertIsNone(self.reason())

    def test_stale_sample_still_rejected_even_with_matching_ack(self):
        self.sample['last_status_sec_ago']=1000
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:self.live)
        self.assertFalse(service.live_valve_state(client_request_id='client-1',expected_argument='OPEN')['motor_fully_open'])

    def test_attempts_get_distinct_client_ids(self):
        seen=[]
        service=fixtures.IrrigationServiceTest().service(publish_mqtt=lambda topic,payload:(seen.append(payload) or (False,'fixture rejected')))
        service.open_confirm_attempts=2
        service.publish_open_with_confirmation({'value':'open','source':'manual'})
        self.assertEqual(len(seen),2)
        self.assertNotEqual(seen[0]['request_id'],seen[1]['request_id'])

    def test_old_metrics_cannot_match_an_old_ack_after_new_status_boot(self):
        from copy import deepcopy
        metrics=deepcopy(self.sample)
        metrics.update(last_tele_sec_ago=0,valve='OPEN')
        self.live['topics']['pump_metrics']={**self.live['topics']['esp_nano_status'],'json':metrics}
        self.sample.update(nano_boot_id=5, sample_request_session=1, request_session=1, valve='CLOSED')
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:self.live)
        state=service.live_valve_state(client_request_id='client-1',expected_argument='OPEN')
        self.assertFalse(state['motor_fully_open'])
        self.assertEqual(state['sources']['pump_metrics']['rejected_reason'],'different_controller_boot')

    def test_unready_session_never_confirms_physical_reading(self):
        self.sample['request_session_ready']=False
        service=fixtures.IrrigationServiceTest().service(mqtt_snapshot=lambda:self.live)
        state=service.live_valve_state()
        self.assertFalse(state['motor_fully_open'])
        self.assertEqual(state['sources']['esp_nano_status']['rejected_reason'],'nano_session_not_ready')
