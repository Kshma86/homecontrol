import copy
import json
import logging
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from flask import Flask
from macaddress import EUI48
from network_monitor_service import NetworkMonitorService, TARGETS, public_data
from network_monitor_routes import register_network_monitor_routes


class NetworkMonitorTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'private' / 'credentials.json'
        self.service = NetworkMonitorService(credential_path=self.path)

    def tearDown(self):
        self.directory.cleanup()

    def test_credentials_private_write_only_and_removable(self):
        self.service.save_credentials('router', {'password': 'never-show-this'})
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)
        self.service.busy = True
        self.service.p1_snapshot = lambda: {'status': 'received', 'rows': [1], 'live_history': [2], 'device_diagnostics': {'wifi_rssi_dbm': -61}}
        state = self.service.payload()
        self.assertNotIn('never-show-this', json.dumps(state))
        self.assertTrue(state['targets'][0]['credentials_configured'])
        self.assertNotIn('live_history', state['p1'])
        self.assertEqual(state['p1']['device_diagnostics']['wifi_rssi_dbm'], -61)
        self.service.remove_credentials('router')
        self.assertEqual(self.service.credentials(), {})

    def test_invalid_or_public_secret_file_refused(self):
        for target, data in [('unknown', {'password': 'x'}), ('router', []), ('router', {'password': ''}), ('router', {'password': True}), ('router', {'password': 'x', 'username': 1})]:
            with self.subTest(target=target, data=data), self.assertRaises(ValueError):
                self.service.save_credentials(target, data)
        self.service.save_credentials('router', {'password': 'x'})
        self.path.chmod(0o644)
        with self.assertRaises(ValueError):self.service.credentials()
        self.path.unlink()
        other = Path(self.directory.name) / 'other'
        other.write_text('{}')
        self.path.symlink_to(other)
        with self.assertRaises(ValueError):self.service.credentials()

    def test_redacts_secrets_preserves_absent_and_false_fields_and_addresses(self):
        value = {'password': 'secret', 'wifi_psk_key': 'wifi', 'stok': 'session',
                 'nested': {'raw': 'known-password tail;stok=abc123', 'missing': None, 'disabled': False},
                 'mac': EUI48('00:11:22:33:44:55')}
        result = public_data(value, ('known-password',))
        text = json.dumps(result)
        for secret in ('secret', 'wifi"', 'session', 'known-password', 'abc123'):
            self.assertNotIn(secret, text)
        self.assertIsNone(result['nested']['missing'])
        self.assertIs(result['nested']['disabled'], False)
        self.assertEqual(result['mac'], '00-11-22-33-44-55')

    @patch('network_monitor_service.socket.create_connection')
    @patch('network_monitor_service.requests.post')
    def test_no_login_without_credentials_and_probe_failure_not_mesh_failure(self, post, connection):
        post.return_value.json.return_value = {'success': True, 'data': {'supportMesh': True}}
        with patch('tplinkrouterc6u.TplinkRouterProvider.discover', return_value=SimpleNamespace(client_name='TplinkRouterSG', confidence='high')):
            self.service.connect = Mock()
            result = self.service.inspect(TARGETS[0])
        self.service.connect.assert_not_called()
        self.assertEqual(result['state'], 'login_required')
        self.assertTrue(result['queries'][0]['data']['data']['supportMesh'])
        self.assertNotIn('mesh_online', result)
        connection.side_effect = TimeoutError()
        result = self.service.inspect(TARGETS[0])
        self.assertEqual(result['state'], 'unreachable')

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_failed_authentication_is_not_automatically_retried(self, supports, connection):
        self.service.connect = Mock(side_effect=RuntimeError('secret material'))
        first = self.service.inspect(TARGETS[1], {'username': 'admin', 'password': 'test-password'})
        second = self.service.inspect(TARGETS[1], {'username': 'admin', 'password': 'test-password'})
        self.assertEqual(self.service.connect.call_count, 1)
        self.assertEqual(first['state'], 'auth_error')
        self.assertEqual(second['state'], 'auth_error')
        self.assertNotIn('secret material', json.dumps(first))
        self.service.save_credentials('living', {'password': 'corrected'})
        self.assertNotIn('living', self.service.auth_blocked)

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_read_results_partial_errors_raw_redaction_and_session_reuse(self, supports, connection):
        class Client:
            def request(self, path, data):
                self.sent.append((path, data))
                return {'online': False, 'token': 'hide-me'}
            def get_firmware(self):return SimpleNamespace(model='RE315', hardware_version='v1', firmware_version='test')
            def get_status(self):return self.request('status', 'operation=read')
            def get_ipv4_status(self):raise RuntimeError('unsafe response password=abc')
            def get_mesh_nodes(self):raise NotImplementedError()
        client = Client();client.sent = []
        self.service.connect = Mock(return_value=client)
        credentials = {'username': 'admin', 'password': 'test-password'}
        result = self.service.inspect(TARGETS[1], credentials)
        again = self.service.inspect(TARGETS[1], credentials)
        self.assertEqual(self.service.connect.call_count, 1)
        self.assertEqual(result['state'], 'authenticated')
        self.assertTrue(any(q['state'] == 'unsupported' for q in result['queries']))
        self.assertTrue(any(q['state'] == 'error' for q in result['queries']))
        self.assertNotIn('hide-me', json.dumps(result))
        self.assertNotIn('unsafe response', json.dumps(result))
        self.assertTrue(all(data == 'operation=read' for _, data in client.sent))
        self.assertEqual(result['raw_reads'], again['raw_reads'])

    def test_old_collection_cannot_republish_data_after_credentials_removed(self):
        self.service.save_credentials('router', {'password': 'test-password'})
        old = self.service.generation
        self.service.remove_credentials('router')
        self.service.inspect = Mock(return_value={'stale': True})
        self.service._collect(old)
        self.assertIsNone(self.service.snapshot)

    def test_credential_routes_require_same_origin_and_never_echo_password(self):
        app = Flask(__name__)
        register_network_monitor_routes(app, lambda: self.service)
        self.service.busy = True
        client = app.test_client()
        url = '/api/debug/network/credentials/router'
        for headers in [{}, {'Origin': 'http://evil.example'}]:
            self.assertEqual(client.post(url, json={'password': 'secret'}, headers=headers).status_code, 403)
        response = client.post(url, json={'password': 'secret'}, headers={'Origin': 'http://localhost'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('secret', response.get_data(as_text=True))
        self.assertNotIn('secret', client.get('/api/debug/network').get_data(as_text=True))
        response = client.delete(url, headers={'Origin': 'http://localhost'})
        self.assertEqual(response.status_code, 200)

    def test_p1_sidecar_reuses_both_existing_observers(self):
        import ast, threading
        import network_monitor_service as module
        child = SimpleNamespace(topic='p1-test', received_at=12, received_mono=90,
            monotonic=lambda:100, retained=False, payload_error=False, sample_generation=2)
        observer = SimpleNamespace(snapshot=lambda:{'rows':[1],'live_history':[2],'source_id':'ada-1'},
            lock=threading.RLock(),connected=True,connection_generation=2,
            monitors={'ada-1':child,'esp-p1-1':child},diagnostics=({'wifi_rssi_dbm':-65},80,2))
        source=ast.parse(Path(module.__file__).with_name('app.py').read_text())
        function=next(node for node in source.body if isinstance(node,ast.FunctionDef) and node.name=='network_p1_snapshot')
        namespace={'p1_service':observer,'time':SimpleNamespace(time=lambda:100)}
        exec(compile(ast.Module(body=[function],type_ignores=[]),'p1-sidecar','exec'),namespace)
        result=namespace['network_p1_snapshot']()
        self.assertNotIn('rows',result)
        self.assertEqual(set(result['readers']),{'ada-1','esp-p1-1'})
        self.assertEqual(result['readers']['esp-p1-1']['receipt_age_sec'],10)
        self.assertEqual(result['hc_reader_diagnostics']['wifi_rssi_dbm'],-65)
        self.assertTrue(result['hc_reader_diagnostics_current_connection'])

    def test_router_login_does_not_force_existing_admin_session(self):
        class Client:
            def __init__(self,*args,**kwargs):self.authorized=0
            def _get_login_payload(self,value):return 'operation=login&password='+value+'&confirm=true'
            def authorize(self):self.authorized+=1;self.sent=self._get_login_payload('encrypted')
        with patch('tplinkrouterc6u.TplinkRouterProvider.discover',return_value=SimpleNamespace(client_name='TplinkRouterSG')), patch('tplinkrouterc6u.TplinkRouterSG',Client):
            client=self.service.connect(TARGETS[0],{'username':'admin','password':'test-password'})
        self.assertEqual(client.authorized,1)
        self.assertIn('confirm=false',client.sent)
        self.assertFalse(client._retry_login_on_403)

    def test_user_conflict_is_specific_and_does_not_expose_response(self):
        result=self.service.auth_failure(Exception('TplinkRouterSG - Login failed: user conflict sensitive-value'))
        self.assertEqual(result['error_code'],'session_conflict')
        self.assertIn('Kijelentkezés',result['error'])
        self.assertNotIn('sensitive-value',str(result))
        self.assertEqual(self.service.auth_failure(Exception('exceeded max attempts'))['error_code'],'login_locked')

    def test_retry_reuses_saved_password_without_rewriting_it_and_closes_own_session(self):
        self.service.save_credentials('router',{'password':'test-password'})
        before=self.path.read_bytes()
        self.service.auth_blocked.add('router')
        self.service.auth_errors['router']={'error_code':'session_conflict'}
        client=Mock();self.service.sessions['router']=client
        self.service.retry('router')
        self.assertEqual(self.path.read_bytes(),before)
        self.assertNotIn('router',self.service.auth_blocked)
        self.assertNotIn('router',self.service.auth_errors)
        client.logout.assert_called_once()
        with self.assertRaises(ValueError):self.service.retry('living')
        with self.assertRaises(ValueError):self.service.retry('unknown')

    def test_inflight_session_is_closed_after_collection_and_shutdown_closes_cached_session(self):
        self.service.save_credentials('router',{'password':'test-password'})
        client=Mock();self.service.sessions['router']=client;self.service.busy=True
        self.service.retry('router');client.logout.assert_not_called()
        self.service._finish_collection();client.logout.assert_called_once()
        self.assertFalse(self.service.busy)
        other=Mock();self.service.sessions['router']=other
        self.service.close();other.logout.assert_called_once()
        self.assertTrue(self.service.stopped)

    def test_retry_endpoint_has_origin_protection(self):
        self.service.save_credentials('router',{'password':'test-password'})
        self.service.auth_blocked.add('router')
        app=Flask(__name__);register_network_monitor_routes(app,lambda:self.service)
        client=app.test_client();url='/api/debug/network/retry/router'
        self.assertEqual(client.post(url,json={}).status_code,403)
        self.assertIn('router',self.service.auth_blocked)
        self.assertEqual(client.post(url,json={},headers={'Origin':'http://localhost'}).status_code,200)
        self.assertNotIn('router',self.service.auth_blocked)
