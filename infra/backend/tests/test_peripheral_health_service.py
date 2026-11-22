import unittest
from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from peripheral_health_service import PeripheralHealthService


class PeripheralHealthTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000.
        self.addCleanup(patch.stopall)
        patch('peripheral_health_service.time.monotonic', side_effect=lambda: self.now).start()
        patch('peripheral_health_service.time.time', side_effect=lambda: self.now).start()
        self.rows = [dict(id=1, name='Lamp', topic_base='zigbee/lamp', ext_id='lamp', platform='zigbee',
                          status='online', live_state_ts=self.now)]
        self.definition = dict(ieee_address='lamp', power_source='Mains (single phase)',
                               definition={'exposes': [{'type': 'light', 'features': [
                                   {'property': 'state', 'access': 7}, {'property': 'brightness', 'access': 7},
                                   {'property': 'effect', 'access': 2}, {'property': 'linkquality', 'access': 1}]}]})
        self.metadata = dict(mqtt_connected=True, connection_generation=1, topics={
            'state': {'json': {'state': 'online'}, 'connection_generation': 1},
            'devices': {'json': [self.definition], 'connection_generation': 1}})
        self.published = []
        self.service = PeripheralHealthService(lambda sql: deepcopy(self.rows),
            lambda t, p: self.published.append((t, p)) or (True, 'published'),
            SimpleNamespace(snapshot=lambda: deepcopy(self.metadata)),
            lambda ext: {'radio_online': True})

    def test_startup_and_periodic_read_only_supported_properties(self):
        self.service.tick()
        self.assertEqual(self.published, [('zigbee/lamp/get', {'brightness': '', 'state': ''})])
        self.service.tick()
        self.assertEqual(len(self.published), 1)
        self.now += 300
        self.service.tick()
        self.assertEqual(len(self.published), 2)

    def test_sleeping_devices_are_not_polled_or_expired_like_mains(self):
        self.definition['power_source'] = 'Battery'
        self.rows[0]['live_state_ts'] = 1
        self.service.tick()
        self.assertEqual(self.published, [])
        self.assertTrue(self.service.state_payload()['devices'][0]['healthy'])

    def test_extractor_without_power_get_is_not_polled_for_cached_power(self):
        self.rows[0]['combustion_extractor'] = True
        self.service.tick()
        self.assertEqual(self.published, [])
        self.assertIn('power readback unsupported', self.service.state_payload()['devices'][0]['polling_note'])

    def test_nested_composite_get_reads_whole_color(self):
        props = self.service.readable_properties([{'features': [
            {'property': 'color', 'access': 7, 'features': [{'property': 'x', 'access': 7}]}]}])
        self.assertEqual(props, ['color'])

    def test_one_failed_device_does_not_starve_another(self):
        self.rows.append(dict(self.rows[0], id=2, ext_id='plug', topic_base='zigbee/plug'))
        self.metadata['topics']['devices']['json'].append(dict(self.definition, ieee_address='plug'))
        def fail(topic, payload):
            self.published.append((topic, payload))
            if topic == 'zigbee/lamp/get':
                raise TimeoutError('broker failure')
            return True, 'published'
        self.service.publish_mqtt = fail
        self.service.tick()
        self.now += 5
        self.service.tick()
        self.assertEqual([t for t, _ in self.published], ['zigbee/lamp/get', 'zigbee/plug/get'])
        self.assertFalse(self.service.state_payload()['devices'][0]['readback']['published'])

    def test_reconnect_waits_for_current_bridge_and_inventory_then_refreshes(self):
        self.service.tick()
        self.metadata['connection_generation'] = 2
        self.service.tick()
        self.assertEqual(len(self.published), 1)
        self.assertFalse(self.service.state_payload()['inventory_ready'])
        for item in self.metadata['topics'].values():
            item['connection_generation'] = 2
        self.service.tick()
        self.assertEqual(len(self.published), 2)

    def test_offline_bridge_does_not_send_requests(self):
        self.metadata['topics']['state']['json'] = {'state': 'offline'}
        self.service.tick()
        self.assertEqual(self.published, [])
        self.assertFalse(self.service.state_payload()['ok'])

    def test_inactive_entity_disappears_and_stops_polling(self):
        self.service.tick()
        self.rows.clear()
        self.now += 300
        self.service.tick()
        self.assertEqual(len(self.published), 1)
        self.assertEqual(self.service.state_payload()['devices'], [])

    def test_read_is_nonmutating_and_snapshot_expires(self):
        self.service.tick()
        result = self.service.state_payload()
        result['devices'].clear()
        self.now += 31
        self.assertFalse(self.service.state_payload()['ok'])
        self.assertTrue(self.service.state_payload()['stale'])
        self.assertEqual(len(self.service.state_payload()['devices']), 1)
        self.assertEqual(len(self.published), 1)

    def test_stale_or_future_live_state_is_not_healthy_even_after_publish(self):
        for stamp in (None, 1, 1001, float('nan')):
            with self.subTest(stamp=stamp):
                self.rows[0]['live_state_ts'] = stamp
                self.service.tick()
                self.assertFalse(self.service.state_payload()['devices'][0]['healthy'])

    def test_database_error_is_visible_and_next_tick_recovers(self):
        self.service.tick()
        self.service.fetch_all = lambda sql: (_ for _ in ()).throw(RuntimeError('DB offline'))
        with self.assertRaises(RuntimeError):
            self.service.tick()
        self.assertFalse(self.service.state_payload()['ok'])
        self.assertIn('DB offline', self.service.state_payload()['error'])
        self.service.fetch_all = lambda sql: deepcopy(self.rows)
        self.service.tick()
        self.assertTrue(self.service.state_payload()['ok'])

    def test_radio_failure_does_not_skip_other_devices(self):
        self.rows.append(dict(self.rows[0], id=2, platform='tuya'))
        self.service.radio_status = lambda ext: (_ for _ in ()).throw(OSError('unreadable'))
        self.service.tick()
        self.assertFalse(self.service.state_payload()['devices'][0]['healthy'])
        self.assertTrue(self.service.state_payload()['devices'][1]['healthy'])

    def test_untrusted_topic_cannot_address_group_or_wildcard(self):
        for topic in ('zigbee/+/set', 'zigbee/bridge/request', 'zigbee/#', 'homecontrol/cmd'):
            self.rows[0]['topic_base'] = topic
            self.service.tick()
        self.assertEqual(self.published, [])
