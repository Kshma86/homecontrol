from pathlib import Path
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ada_p1_service import AdaP1Service, MAX_BYTES

TOPIC = 'homecontrol/tele/p1/ada-1'


class AdaP1MqttTests(unittest.TestCase):
    def service(self):
        self.now = 100
        service = AdaP1Service(topic=TOPIC, clock=lambda: self.now, monotonic=lambda: self.now)
        service._on_connect(Mock(), None, {}, 0)
        return service

    def message(self, service, payload=None, *, retain=False, topic=TOPIC):
        raw = json.dumps({'voltage_phase_l1': '231.1'} if payload is None else payload).encode()
        service._on_message(None, None, SimpleNamespace(topic=topic, payload=raw, retain=retain))

    def test_exact_subscription_and_waiting_state(self):
        client = Mock()
        service = AdaP1Service(topic=TOPIC)
        service._on_connect(client, None, {}, 0)
        client.subscribe.assert_called_once_with(TOPIC, qos=0)
        self.assertEqual(service.snapshot()['status'], 'waiting')

    def test_live_sample_is_in_memory_only_and_keeps_units(self):
        service = self.service()
        self.message(service, {'voltage_phase_l1': '231.100', 'password': 'private', 'username': 'private-account'})
        result = service.snapshot()
        self.assertEqual(result['status'], 'received')
        self.assertEqual(result['transport'], 'mqtt')
        self.assertEqual(result['rows'][0]['value'], '231.100')
        self.assertEqual(service.raw_messages, [])
        self.assertEqual(service.topic_state, {})
        self.assertNotIn('private', str(result))
        self.assertEqual(result['source_freshness'], 'unverified')

    def test_retained_delivery_waits_for_live_publication(self):
        service = self.service()
        self.message(service, retain=True)
        self.assertEqual(service.snapshot()['status'], 'retained')
        self.message(service)
        self.assertEqual(service.snapshot()['status'], 'received')
        self.message(service, {'voltage_phase_l1': '1'}, retain=True)
        self.assertEqual(service.snapshot()['rows'][0]['value'], '231.1')

    def test_disconnect_reconnect_cannot_freshen_old_sample(self):
        service = self.service()
        self.message(service)
        original = service.snapshot()['received_at']
        service._on_disconnect(None, None, 1)
        self.assertEqual(service.snapshot()['status'], 'unavailable')
        service._on_connect(Mock(), None, {}, 0)
        self.assertEqual(service.snapshot()['status'], 'retained')
        self.assertEqual(service.snapshot()['received_at'], original)
        self.message(service)
        self.assertEqual(service.snapshot()['status'], 'received')

    def test_stale_after_forty_seconds_and_recovery(self):
        service = self.service()
        self.message(service)
        self.now = 141
        self.assertEqual(service.snapshot()['status'], 'stale')
        self.message(service)
        self.assertEqual(service.snapshot()['status'], 'received')

    def test_invalid_payload_retains_last_values_without_new_timestamp(self):
        service = self.service()
        self.message(service)
        original = service.snapshot()
        for raw in (b'<html>private</html>', b'{"a":1,"a":2}', b'x' * (MAX_BYTES + 1)):
            service._on_message(None, None, SimpleNamespace(topic=TOPIC, payload=raw, retain=False))
            result = service.snapshot()
            self.assertEqual(result['status'], 'unavailable')
            self.assertEqual(result['rows'], original['rows'])
            self.assertEqual(result['received_at'], original['received_at'])
            self.assertNotIn('private', str(result))
        self.message(service)
        self.assertEqual(service.snapshot()['status'], 'received')

    def test_other_topics_are_ignored_and_result_cannot_mutate_cache(self):
        service = self.service()
        self.message(service, topic=TOPIC + '/other')
        self.assertEqual(service.snapshot()['rows'], [])
        self.message(service)
        service.snapshot()['rows'][0]['value'] = 'changed'
        self.assertEqual(service.snapshot()['rows'][0]['value'], '231.1')

    def test_disabled_or_wildcard_configuration_does_not_start(self):
        for topic in ('', '#', 'homecontrol/tele/p1/+', 'zigbee/#'):
            service = AdaP1Service(topic=topic)
            self.assertIsNone(service.start())
            self.assertIn(service.snapshot()['status'], ('unconfigured', 'invalid_config'))

    def test_automatic_topic_is_accepted_only_under_this_adapter_namespace(self):
        prefix = 'homecontrol/tele/p1/ada-1/'
        service = AdaP1Service(topic=prefix + '#', clock=lambda: 100, monotonic=lambda: 100)
        client = Mock()
        service._on_connect(client, None, {}, 0)
        client.subscribe.assert_called_once_with(prefix + '#', qos=0)
        self.message(service, topic='ada/data/unknown_device_id')
        self.assertEqual(service.snapshot()['rows'], [])
        self.message(service, topic=prefix + 'ada/data/unknown_device_id')
        self.assertEqual(service.snapshot()['status'], 'received')
        self.assertEqual(service.snapshot()['topic'], prefix + 'ada/data/unknown_device_id')
        original = service.snapshot()
        self.message(service, {'ok': True, 'version': '1-2.4.5'}, topic=prefix + 'ada/ack/unknown_device_id')
        self.assertEqual(service.snapshot(), original)
        self.message(service, {'os_version': 'V1-2.4.5', 'license_valid': True}, topic=prefix + 'status')
        self.assertEqual(service.snapshot(), original)
        service._on_message(None, None, SimpleNamespace(topic=prefix + 'status', payload=b'not-json', retain=False))
        self.assertEqual(service.snapshot(), original)
