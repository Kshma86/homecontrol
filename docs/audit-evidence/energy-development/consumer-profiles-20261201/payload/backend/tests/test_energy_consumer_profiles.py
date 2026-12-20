import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask
from api_route_modules import register_energy_routes
from energy_consumer_profiles import build_consumer_profiles
from power_wall_service import PowerWallService


def row(**overrides):
    return dict(entity_id=866, device_id=879, device_name='Kazán fogyasztásmérő',
                entity_name='meter', platform='wifi', manufacturer='Shelly',
                metric_keys=['power', 'energy_kwh', 'current_a', 'voltage_v'],
                **overrides)


class ProfileTest(unittest.TestCase):
    def profile(self, source, blocked=False):
        return build_consumer_profiles(Mock(return_value=[source]),
                                       lambda r: blocked)['profiles'][0]

    def test_shelly_meter_has_no_switch_or_energy_permission(self):
        p = self.profile(row())
        self.assertEqual(p['kind'], 'measurement_only')
        self.assertTrue(p['power_mapping'])
        self.assertTrue(p['energy_mapping'])
        self.assertFalse(p['switch_mapping'])
        self.assertFalse(p['switch_command_supported'])
        self.assertFalse(p['can_issue_energy_commands'])

    def test_switch_mapping_and_supported_transport_are_both_required(self):
        for platform, keys, topic, name, expected in (
            ('tuya', ['switch_state'], None, 'socket', True),
            ('tuya', ['power'], None, 'socket', False),
            ('tuya', ['switch_state'], None, '', False),
            ('zigbee', ['switch_state'], 'zigbee/socket', 'socket', True),
            ('zigbee', ['switch_state'], None, 'socket', False),
            ('wifi', ['switch_state'], 'shelly/x', 'socket', False),
            ('unknown', ['switch_state'], 'x', 'socket', False),
        ):
            with self.subTest(platform=platform, keys=keys, topic=topic, name=name):
                r = row(); r.update(platform=platform, metric_keys=keys,
                                    topic_base=topic, entity_name=name)
                p = self.profile(r)
                self.assertEqual(p['switch_command_supported'], expected)
                self.assertFalse(p['energy_control_approved'])

    def test_release_policy_blocks_even_a_mapped_switch(self):
        r = row(); r.update(platform='tuya', metric_keys=['switch_state'])
        p = self.profile(r, blocked=True)
        self.assertFalse(p['switch_command_supported'])
        self.assertIn('deployment_restricted', p['exclusion_reasons'])

    def test_automation_conflicts_are_visible_without_being_changed(self):
        r = row(always_on=True, auto_climate=True, scheduler_enabled=True,
                min_on_minutes=12, max_on_minutes=35, window_start='20:00', window_end='06:00')
        original = dict(r)
        p = self.profile(r)
        self.assertEqual(p['existing_automation'], ['always_on', 'auto_climate', 'scheduler_enabled'])
        self.assertIn('existing_domain_automation', p['exclusion_reasons'])
        self.assertEqual(p['existing_policy']['window_end'], '06:00')
        self.assertEqual(p['existing_policy']['min_on_minutes'], 12)
        self.assertEqual(r, original)

    def test_missing_limits_remain_unknown(self):
        p = self.profile(row())
        self.assertTrue(all(v is None for v in p['existing_policy'].values()))
        self.assertFalse(p['constraints_complete'])

    def test_no_live_power_is_invented_from_a_mapping(self):
        p = self.profile(row())
        self.assertNotIn('power_w', p)
        self.assertNotIn('online', p)
        self.assertEqual(p['capability_basis'], 'configured_metric_inventory')

    def test_unknown_metrics_do_not_infer_capability(self):
        r = row(); r['metric_keys'] = None
        p = self.profile(r)
        self.assertEqual(p['kind'], 'unknown')
        self.assertFalse(p['electrical_measurement_mapping'])

    def test_empty_inventory_is_complete_and_empty(self):
        result = build_consumer_profiles(Mock(return_value=[]), lambda r: False)
        self.assertEqual(result['summary']['total'], 0)
        self.assertEqual(result['profiles'], [])
        self.assertTrue(result['complete'])

    def test_oversize_inventory_fails_without_partial_success(self):
        with self.assertRaisesRegex(ValueError, 'consumer_profile_inventory_limit'):
            build_consumer_profiles(Mock(return_value=[row()] * 1001), lambda r: False)

    def test_service_calls_only_select_not_schema_commands_or_cache(self):
        service = PowerWallService.__new__(PowerWallService)
        service.fetch_all = Mock(return_value=[row()])
        for name in ('ensure_schema', 'execute_one', 'publish_mqtt', 'api_cache_set'):
            setattr(service, name, Mock(side_effect=AssertionError(name)))
        with patch('power_wall_service.entity_blocked', return_value=False):
            result = service.consumer_profiles_payload()
        self.assertEqual(result['summary']['measurement_only'], 1)
        service.fetch_all.assert_called_once()


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.service = SimpleNamespace(consumer_profiles_payload=Mock(
            return_value=build_consumer_profiles(Mock(return_value=[row()]), lambda r: False)))
        app = Flask(__name__)
        register_energy_routes(app, get_context_service=lambda: None,
                               get_power_wall_service=lambda: self.service,
                               invalidate_context_sections=Mock(side_effect=AssertionError('write')),
                               context_command_meta=lambda *a: None,
                               normalize_text=str, json_ready=lambda v: v)
        self.client = app.test_client()

    def test_get_returns_contract_without_cache(self):
        response = self.client.get('/api/power-wall/consumer-profiles')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.json['schema'], 'hc.energy.consumer.inventory.v1')
        self.assertFalse(response.json['profiles'][0]['can_issue_energy_commands'])

    def test_no_mutating_http_methods_are_registered(self):
        for method in ('post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, method)(
                '/api/power-wall/consumer-profiles').status_code, 405)
        self.service.consumer_profiles_payload.assert_not_called()

    def test_limit_has_explicit_incomplete_503_and_no_cache(self):
        self.service.consumer_profiles_payload.side_effect = ValueError('consumer_profile_inventory_limit')
        response = self.client.get('/api/power-wall/consumer-profiles')
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json['complete'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')


if __name__ == '__main__':
    unittest.main()
