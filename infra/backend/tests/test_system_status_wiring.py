"""Use the production lazy factory and HTTP routes without starting workers or I/O."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from flask import Flask
from api_route_modules import register_context_routes
from context_service import ContextService
import system_status_service as system


class SystemStatusWiringTest(unittest.TestCase):
    def factory(self):
        self.settings = {'backup_target': 'router_ftp'}
        self.backup = SimpleNamespace(settings=Mock(side_effect=lambda: dict(self.settings)))
        namespace = {
            '_system_status_service': None,
            'SystemStatusService': system.SystemStatusService,
            'fetch_all': Mock(return_value=[]), 'fetch_one': Mock(return_value={}),
            'mqtt_monitor': SimpleNamespace(snapshot=lambda: {'mqtt_connected': True}),
            'api_performance_log': lambda: {'slow_endpoints': []},
            'cached_api_payload': lambda key, ttl, build: build(),
            'get_energy_device_service': lambda: SimpleNamespace(server_power_history_payload=lambda: {}),
            'latest_backup_info': lambda: {'ok': True}, 'SAFETY_WORKER_ENABLED': False,
            'backend_worker_status': lambda: {'workers': []},
            'get_backup_service': lambda: self.backup,
        }
        tree = ast.parse((Path(__file__).parents[1] / 'app.py').read_text())
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'get_system_status_service')
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app.py', 'exec'), namespace)
        return namespace['get_system_status_service']

    def test_production_factory_constructs_once_and_reads_current_backup_settings_lazily(self):
        get_service = self.factory()
        service = get_service()
        self.assertIs(service, get_service())
        self.backup.settings.assert_not_called()
        self.assertEqual(service.backup_settings()['backup_target'], 'router_ftp')
        self.settings['backup_target'] = 'local'
        self.assertEqual(service.backup_settings()['backup_target'], 'local')

    def test_performance_http_first_read_and_refresh_use_the_real_factory_and_snapshot(self):
        get_service = self.factory()
        context = ContextService({'performance': lambda: get_service().performance_snapshot()})
        app = Flask(__name__)
        register_context_routes(app, get_context_service=lambda: context,
                                get_command_service=Mock(), parse_context_sections=lambda value: None,
                                json_ready=lambda value: value, default_context_sections=['performance'])
        with patch.multiple(system,
                            system_cpu_percent=Mock(return_value={'ok': True, 'percent': 12}),
                            system_memory=Mock(return_value={'ok': True, 'percent': 25}),
                            system_temperature_sensors=Mock(return_value={}),
                            docker_container_status=Mock(return_value={'ok': True, 'containers': []})), \
             patch.object(system.SystemStatusService, 'postgres_connection_stats', return_value={'ok': True}), \
             patch.object(system.SystemStatusService, 'entity_heartbeats', return_value=[]), \
             patch.object(system.SystemStatusService, 'background_worker_status', return_value={'workers': [], 'thread_count': 1}):
            for url in ['/api/context/performance', '/api/context/performance?force=1']:
                with self.subTest(url=url):
                    response = app.test_client().get(url)
                    self.assertEqual(response.status_code, 200, response.get_json())
                    payload = response.get_json()
                    self.assertTrue(payload['ok'])
                    self.assertTrue(payload['mqtt']['connected'])
                    self.assertEqual(payload['cpu']['percent'], 12)
                    self.assertIn('server_power', payload)
                    self.assertIn('summary', payload)


if __name__ == '__main__':
    unittest.main()
