"""Telemetry bursts must not starve DB reads or freeze safety observations."""
import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flask import Flask
from api_route_modules import register_context_routes
from command_service import CommandService
from context_service import ContextService
import test_irrigation_service as fixtures
from test_irrigation_rain import sample as rain_sample
from test_irrigation_solar_policy import policy_live
from tests.test_read_model_cache import production_function


class IrrigationContextLiveTest(unittest.TestCase):
    def context(self, builder, projector):
        return ContextService({'irrigation': builder}, section_ttls={'irrigation': 10},
                              live_projectors={'irrigation': projector})

    def test_mqtt_burst_during_slow_build_completes_once_with_latest_live(self):
        started, release = threading.Event(), threading.Event()
        observation = [0]
        def build():
            started.set()
            self.assertTrue(release.wait(3))
            return {'history': [1], 'live': 'old'}
        builder = Mock(side_effect=build)
        context = self.context(builder, lambda data: {**data, 'live': observation[0]})
        command = CommandService(lambda: context)
        with ThreadPoolExecutor(max_workers=1) as pool:
            reading = pool.submit(context.section, 'irrigation')
            try:
                self.assertTrue(started.wait(3))
                for i in range(100):
                    observation[0] = i
                    command.observe_mqtt_topic('homecontrol/tele/irrigation/esp-irrigation-1/pump_metrics')
            finally:
                release.set()
            data = reading.result(3)
        self.assertTrue(data['ok'])
        self.assertEqual(data['live'], 99)
        self.assertEqual(builder.call_count, 1)
        observation[0] = 100
        self.assertEqual(context.section('irrigation')['live'], 100)
        self.assertEqual(builder.call_count, 1)

    def test_explicit_command_still_rejects_superseded_inflight_build(self):
        started, release = threading.Event(), threading.Event()
        version, builds = [0], []
        def build():
            captured = version[0]
            builds.append(captured)
            if captured == 0:
                started.set()
                self.assertTrue(release.wait(3))
            return {'history': captured}
        context = self.context(build, lambda data: data)
        with ThreadPoolExecutor(max_workers=1) as pool:
            reading = pool.submit(context.section, 'irrigation')
            try:
                self.assertTrue(started.wait(3))
                version[0] = 1
                CommandService(lambda: context).invalidate('irrigation')
            finally:
                release.set()
            self.assertEqual(reading.result(3)['history'], 1)
        self.assertEqual(builds, [0, 1])
        context.invalidate()
        context.section('irrigation')
        self.assertEqual(builds, [0, 1, 1])

    def test_projection_failure_never_returns_cached_live_and_recovers(self):
        projector = Mock(side_effect=[{'ok': True, 'live': 'fresh'},
                                      ValueError('monitor unavailable'),
                                      {'ok': True, 'live': 'recovered'}])
        builder = Mock(return_value={'live': 'old'})
        context = self.context(builder, projector)
        self.assertEqual(context.section('irrigation')['live'], 'fresh')
        error = context.section('irrigation')
        self.assertFalse(error['ok'])
        self.assertNotIn('live', error)
        self.assertEqual(context.section('irrigation')['live'], 'recovered')
        self.assertEqual(builder.call_count, 1)

    def test_live_projection_uses_one_receipt_preserves_history_and_never_queries_db(self):
        live = policy_live()
        for name, item in live['topics'].items():
            item['received_monotonic'] = 999
            if name == 'esp_diag':
                item['json']['boot_id'] = '12345678'
            else:
                item['json']['gateway_boot_id'] = '12345678'
        for name in ('esp_nano_status', 'pump_metrics'):
            live['topics'][name]['json'].update(manual_valve='CLOSED', valve='CLOSED')
        live['topics']['rain'] = dict(json=rain_sample(), retain=False, timestamp=999,
                                     received_monotonic=999, connection_generation=3)
        monitor = Mock(side_effect=lambda: copy.deepcopy(live))
        service = fixtures.IrrigationServiceTest().service(mqtt_snapshot=monitor)
        service.fetch_all = Mock(side_effect=AssertionError('live projection queried DB'))
        service.fetch_one = Mock(side_effect=AssertionError('live projection queried DB'))
        base = {'rain': {'history': {'total_observed_mm': 17}},
                'solar_pump_scheduler': {'runs': [1], 'decision': {'config': {'enabled': False}}},
                'live': {'cached': True}}
        builder = Mock(return_value=base)
        context = self.context(builder, service.refresh_live_snapshot)
        with patch('time.time', return_value=1000), patch('time.monotonic', return_value=1000):
            first = context.section('irrigation')
            self.assertTrue(first['rain']['live']['known'])
            self.assertTrue(first['solar_pump_scheduler']['decision']['policy']['known'])
            self.assertFalse(first['scheduler_guard']['blocked'])
            self.assertEqual(monitor.call_count, 1)
            # No callback arrives on a disconnect. A cache hit MUST still
            # revoke every derived live claim, retaining DB history only.
            live['mqtt_connected'] = False
            second = context.section('irrigation')
            self.assertFalse(second['live']['mqtt_connected'])
            self.assertFalse(second['rain']['live']['known'])
            self.assertFalse(second['solar_pump_scheduler']['decision']['policy']['known'])
            self.assertTrue(second['scheduler_guard']['blocked'])
            self.assertEqual(second['rain']['history']['total_observed_mm'], 17)
            self.assertEqual(second['solar_pump_scheduler']['runs'], [1])
            self.assertEqual(monitor.call_count, 2)
            self.assertEqual(builder.call_count, 1)
            self.assertEqual(base['live'], {'cached': True})
            live['mqtt_connected'] = True
            live['connection_generation'] += 1
            self.assertFalse(context.section('irrigation')['rain']['live']['known'])
            live['connection_generation'] -= 1
            with patch('time.time', return_value=1041), patch('time.monotonic', return_value=1041):
                expired = context.section('irrigation')
            self.assertFalse(expired['rain']['live']['known'])
            self.assertFalse(expired['solar_pump_scheduler']['decision']['policy']['known'])
            self.assertTrue(expired['scheduler_guard']['blocked'])
        self.assertEqual(service.published, [])

    def test_direct_state_snapshot_refreshes_live_on_cache_hit_too(self):
        service = fixtures.IrrigationServiceTest().service()
        service.build_snapshot = Mock(return_value={'live': {'old': True}})
        service.mqtt_snapshot = Mock(return_value={'mqtt_connected': True, 'topics': {}})
        self.assertTrue(service.snapshot()['live']['mqtt_connected'])
        service.mqtt_snapshot.return_value = {'mqtt_connected': False, 'topics': {}}
        self.assertFalse(service.snapshot()['live']['mqtt_connected'])
        self.assertEqual(service.build_snapshot.call_count, 1)

    def test_production_wiring_enables_irrigation_projection_only(self):
        domain = Mock()
        domain.refresh_live_snapshot.side_effect = lambda data: {**data, 'live': 'now'}
        namespace = dict(_context_service=None, _context_service_lock=threading.Lock(),
                         ContextService=ContextService, context_builders=lambda: {'irrigation': lambda: {}},
                         context_invalidators=lambda: {}, HC_CONTEXT_REALTIME_TTL=5,
                         HC_CONTEXT_STATISTICS_TTL=60, IRRIGATION_SNAPSHOT_CACHE_TTL=10,
                         get_irrigation_service=lambda: domain)
        context = production_function('get_context_service', namespace)()
        self.assertEqual(context.section('irrigation')['live'], 'now')
        self.assertEqual(set(context._live_projectors), {'irrigation'})

    def test_retryable_build_race_is_503_unknown_section_remains_404(self):
        context = ContextService({'busy': lambda: {}})
        context.builders['busy'] = lambda: (context.invalidate('busy'), {})[-1]
        app = Flask(__name__)
        register_context_routes(app, get_context_service=lambda: context,
                                get_command_service=lambda: None,
                                parse_context_sections=lambda value: None,
                                json_ready=lambda value: value, default_context_sections=[])
        client = app.test_client()
        reply = client.get('/api/context/busy')
        self.assertEqual(reply.status_code, 503)
        self.assertEqual(reply.headers['Retry-After'], '1')
        self.assertEqual(reply.json['error'], 'read_model_changed_during_build')
        self.assertNotIn('Retry-After', client.get('/api/context/missing').headers)
        self.assertEqual(client.get('/api/context/missing').status_code, 404)
