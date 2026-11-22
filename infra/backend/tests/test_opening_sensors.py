"""Fast current contacts stay independent of slow chart/history snapshots."""
import ast
from copy import deepcopy
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock

from admin_service import AdminService
from context_service import ContextService


class OpeningSensorsTest(unittest.TestCase):
    def setUp(self):
        self.row = {'entity_id': 7, 'entity_name': 'Ablak', 'location': 'Konyha',
                    'contact': True, 'contact_ts': '2026-11-08T12:00:00Z', 'rain_alert_enabled': True}
        self.rain = {'is_wet': True, 'ts': '2026-11-08T11:00:00Z'}
        self.service = AdminService.__new__(AdminService)
        self.service.ensure_opening_schema = Mock()
        self.queries = []
        def current_rows(sql):
            self.queries.append(sql)
            if 'hc.measurement' in sql: self.fail('Current contacts queried history')
            return [deepcopy(self.row)]
        self.service.fetch_all = current_rows
        self.service.latest_rain_sensor_snapshot = lambda: dict(self.rain)

    def context(self):
        # Execute the actual production factories without importing app.py's
        # process lifecycle or connecting any device/database.
        tree = ast.parse((Path(__file__).resolve().parents[1]/'app.py').read_text())
        factories = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name in ('context_builders', 'get_context_service')]
        namespace = dict(ContextService=ContextService, _context_service=None,
                         _context_service_lock=threading.Lock(),
                         HC_CONTEXT_REALTIME_TTL=30, HC_CONTEXT_STATISTICS_TTL=300,
                         IRRIGATION_SNAPSHOT_CACHE_TTL=10,
                         get_admin_service=lambda: self.service,
                         solar_state_payload=lambda: {}, tuya_state_payload=lambda: {},
                         context_invalidators=lambda: {})
        exec(compile(ast.Module(body=factories, type_ignores=[]), 'app_context_factories', 'exec'), namespace)
        context = namespace['get_context_service']()
        self.now = 0.0
        context._cache.clock = lambda: self.now
        return context

    def test_open_and_close_refresh_within_next_five_second_poll_while_charts_stay_cached(self):
        slow = Mock(return_value={'opening_sensors': [dict(self.row)], 'opening_events': []})
        self.service.homecontrol_statistics_payload = slow
        context = self.context()
        context.section('home_statistics')
        self.assertTrue(context.section('opening_sensors')['opening_sensors'][0]['contact'])
        for now, contact in [(5, False), (10, True)]:
            self.row.update(contact=contact, contact_ts=f'event-{now}')
            self.now = now
            current = context.section('opening_sensors')
            self.assertIs(current['opening_sensors'][0]['contact'], contact)
            self.assertEqual(current['opening_sensors'][0]['contact_ts'], f'event-{now}')
            self.assertTrue(context.section('home_statistics')['opening_sensors'][0]['contact'])
        self.assertEqual(slow.call_count, 1)
        self.assertEqual(len(self.queries), 3)

    def test_parallel_views_share_short_cache_and_policy_change_invalidates_it(self):
        context = self.context()
        context.section('opening_sensors')
        self.now = 1
        context.section('opening_sensors')
        self.assertEqual(len(self.queries), 1)
        self.row['contact'] = False
        context.invalidate('opening_sensors')
        self.assertFalse(context.section('opening_sensors')['opening_sensors'][0]['contact'])
        self.assertEqual(len(self.queries), 2)
        self.assertIn('opening_sensors', AdminService.CONTEXT_SECTIONS)

    def test_rain_warning_and_unknown_contact_preserve_sensor_event_timestamp(self):
        self.row['contact'] = False
        result = self.service.opening_sensors_payload()['opening_sensors'][0]
        self.assertTrue(result['rain_alert_active'])
        self.assertEqual(result['contact_ts'], self.row['contact_ts'])
        self.row['contact'] = None
        self.assertFalse(self.service.opening_sensors_payload()['opening_sensors'][0]['rain_alert_active'])
        self.row['contact'] = False; self.rain['is_wet'] = None
        self.assertFalse(self.service.opening_sensors_payload()['opening_sensors'][0]['rain_alert_active'])

    def test_empty_current_inventory_and_historical_payload_share_the_same_reader(self):
        self.service.fetch_all = Mock(return_value=[])
        self.service.fetch_one = Mock(return_value=None)
        self.assertEqual(self.service.opening_sensors_payload()['opening_sensors'], [])
        self.service.opening_sensors_payload = Mock(return_value={
            'opening_sensors': [dict(self.row)], 'rain_sensor': dict(self.rain)})
        result = self.service._build_homecontrol_statistics_payload('24h', ('24 hours', 'minute'))
        self.assertEqual(result['opening_sensors'], [self.row])
        self.assertEqual(result['rain_sensor'], self.rain)
        self.service.opening_sensors_payload.assert_called_once_with()

    def test_http_section_returns_current_state_without_waiting_for_statistics(self):
        from flask import Flask
        from api_route_modules import register_context_routes
        context = self.context()
        app = Flask(__name__)
        register_context_routes(app, get_context_service=lambda: context,
                                get_command_service=lambda: None,
                                parse_context_sections=lambda value: None,
                                json_ready=lambda value: value, default_context_sections=())
        client = app.test_client()
        first = client.get('/api/context/opening_sensors')
        self.assertEqual(first.status_code, 200)
        self.assertTrue(first.json['opening_sensors'][0]['contact'])
        self.row['contact'] = False; self.now = 5
        second = client.get('/api/context/opening_sensors')
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.json['opening_sensors'][0]['contact'])


if __name__ == '__main__': unittest.main()
