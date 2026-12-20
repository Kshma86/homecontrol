import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import requests
from network_monitor_service import NetworkMonitorService, TARGETS


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.service = NetworkMonitorService(credential_path=Path(self.directory.name) / 'credentials.json')
        self.credentials = {'username': 'admin', 'password': 'test-only'}

    def tearDown(self):
        self.service.close()
        self.directory.cleanup()

    def expired(self, status):
        response = requests.Response();response.status_code = status
        try:
            raise requests.HTTPError('sensitive token=must-hide', response=response)
        except requests.HTTPError as cause:
            try:raise RuntimeError('SDK wrapper with sensitive-url') from cause
            except RuntimeError as exc:return exc

    def client(self, error=None):
        class Client:
            def __init__(self):self._session = Mock();self.logout = Mock()
            def request(self, *args):
                if error:raise error
                return {'model': 'RE315'}
            def get_firmware(self):return self.request('firmware')
        return Client()

    def test_only_safe_error_code_is_exposed_from_nested_http_failure(self):
        for status in (401, 403, 500):
            result = self.service.read_failure(self.expired(status))
            self.assertEqual(result['http_status'], status)
            self.assertEqual(result['error_code'], 'session_expired' if status in (401,403) else 'http_error')
            self.assertNotIn('sensitive', json.dumps(result))
        self.assertEqual(self.service.read_failure(requests.Timeout('secret'))['error_code'], 'timeout')

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_cached_session_expiry_recovers_same_collection_without_false_outage(self, supports, connection):
        old, new = self.client(self.expired(403)), self.client()
        self.service.sessions['living'] = old
        self.service.connect = Mock(return_value=new)
        result = self.service.inspect(TARGETS[1], self.credentials)
        self.assertEqual(result['state'], 'authenticated')
        self.assertEqual(result['session_renewals'], 1)
        self.service.connect.assert_called_once()
        old._session.close.assert_called_once();old.logout.assert_not_called()
        self.assertNotIn('living', self.service.auth_blocked)
        self.assertNotIn('sensitive', json.dumps(result))
        self.service.inspect(TARGETS[1], self.credentials)
        self.assertEqual(supports.call_count, 1)

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_failed_renewal_stops_and_does_not_retry_wrong_password(self, supports, connection):
        self.service.sessions['living'] = self.client(self.expired(401))
        self.service.connect = Mock(side_effect=RuntimeError('invalid password'))
        result = self.service.inspect(TARGETS[1], self.credentials)
        self.assertEqual(result['state'], 'auth_error')
        self.service.inspect(TARGETS[1], self.credentials)
        self.service.connect.assert_called_once()

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_timeout_does_not_trigger_immediate_authorization(self, supports, connection):
        self.service.sessions['living'] = self.client(requests.Timeout('private'))
        self.service.connect = Mock()
        result = self.service.inspect(TARGETS[1], self.credentials)
        self.assertEqual(result['state'], 'read_error')
        self.service.connect.assert_not_called()

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_denied_fresh_session_is_not_recursively_renewed(self, supports, connection):
        self.service.connect = Mock(return_value=self.client(self.expired(403)))
        result = self.service.inspect(TARGETS[1], self.credentials)
        self.assertEqual(result['state'], 'read_error')
        self.service.connect.assert_called_once()
