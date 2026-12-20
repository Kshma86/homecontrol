"""Real loopback HTTP and filesystem admission tests; executor is an explicit fixture."""
import fcntl
import http.client
import http.server
import json
from pathlib import Path
import tempfile
import threading
import types
import unittest

from jobs import Busy, Jobs
from http_ui import PortalMixin


class Admission(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / 'jobs').mkdir()
        (self.base / 'runs').mkdir()
        self.release = threading.Event()
        self.started = threading.Event()
        self.finished = threading.Event()
        self.calls = 0
        def execute():
            self.calls += 1
            self.started.set()
            self.release.wait(3)
            return dict(verified=True)
        self.jobs = Jobs(self.base, types.SimpleNamespace(BASE=self.base), execute=execute)
        def cleanup():
            self.release.set()
            self.finished.wait(.01)
            for _ in range(100):
                if not self.jobs.active:
                    break
                __import__('time').sleep(.01)
        self.addCleanup(cleanup)
        self.value = dict(scenario='standard', request_id='a' * 32)

    def test_duplicate_nonce_is_one_job(self):
        first = self.jobs.submit(self.value)
        self.assertTrue(self.started.wait(1))
        second = self.jobs.submit(self.value)
        self.assertFalse(first['duplicate'])
        self.assertTrue(second['duplicate'])
        self.assertEqual(self.calls, 1)

    def test_parallel_different_nonce_is_busy(self):
        self.jobs.submit(self.value)
        with self.assertRaises(Busy):
            self.jobs.submit(dict(self.value, request_id='b' * 32))

    def test_unknown_scenario_fields_and_paths_rejected(self):
        for value in (dict(self.value, scenario='shell'), dict(self.value, host='192.168.1.133'),
                      dict(self.value, request_id='../run'), {}, []):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.jobs.submit(value)
        self.assertEqual(self.calls, 0)

    def test_maintenance_lock_blocks_admission(self):
        with (self.base / 'admission.lock').open('w') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(Busy):
                self.jobs.submit(self.value)
        self.assertEqual(self.calls, 0)

    def test_cli_lock_blocks_admission(self):
        with (self.base / 'controller.lock').open('w') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(Busy):
                self.jobs.submit(self.value)

    def test_interrupted_job_is_not_replayed(self):
        (self.base / 'jobs' / ('b' * 32 + '.json')).write_text(json.dumps(dict(request_id='b' * 32, state='running', started_at=1)))
        restored = Jobs(self.base, types.SimpleNamespace(BASE=self.base), execute=lambda: self.fail('No replay'))
        self.assertEqual(restored.status()['latest']['state'], 'interrupted')
        self.assertTrue(restored.submit(dict(self.value, request_id='b' * 32))['duplicate'])

    def test_failure_does_not_publish_verified_summary(self):
        def fail():
            raise RuntimeError('private failure details')
        self.jobs.execute = fail
        self.jobs.submit(self.value)
        for _ in range(100):
            if not self.jobs.active:
                break
            __import__('time').sleep(.01)
        latest = self.jobs.status()['latest']
        self.assertEqual(latest['state'], 'failed')
        self.assertNotIn('summary', latest)
        self.assertNotIn('private', json.dumps(latest))

    def test_history_window_bounds_and_exact_request_identity(self):
        class History:
            @staticmethod
            def public_catalog():
                return dict(min_start=1000, max_end=30000)
            @staticmethod
            def validate_window(start, end, catalog):
                if (type(start) is not int or type(end) is not int or
                    not catalog['min_start'] <= start < end <= catalog['max_end'] or end-start > 21600):
                    raise ValueError('Invalid window')
        self.jobs.history = History()
        self.jobs.history_catalog = History.public_catalog()
        value = dict(scenario='history', request_id='c' * 32, start=1000, end=2000)
        self.jobs.submit(value)
        self.assertTrue(self.jobs.submit(value)['duplicate'])
        with self.assertRaises(ValueError):
            self.jobs.submit(dict(value, end=2100))
        self.assertEqual(self.jobs.status()['latest']['request'], value)

    def test_history_missing_or_unexpected_fields_cannot_launch(self):
        class History:
            @staticmethod
            def validate_window(*args):
                raise ValueError('No valid window')
        self.jobs.history = History()
        for value in (dict(scenario='history', request_id='c'*32),
                      dict(scenario='history', request_id='c'*32, start=1, end=2, entity_id=1),
                      dict(scenario='history', request_id='c'*32, start=True, end=2)):
            with self.assertRaises(ValueError):
                self.jobs.submit(value)
        self.assertFalse(self.calls)

    def test_same_nonce_cannot_change_from_standard_to_history(self):
        self.jobs.submit(self.value)
        self.assertTrue(self.jobs.submit(self.value)['duplicate'])
        with self.assertRaises(ValueError):
            self.jobs.submit(dict(self.value, extra=True))

    def test_window_replay_has_distinct_window_and_scenario_identity(self):
        class Window:
            @staticmethod
            def validate_window(start, end, catalog):
                if type(start) is not int or type(end) is not int or not 1000 <= start < end <= 30000 or end-start > 21600:
                    raise ValueError('Invalid window')
        self.jobs.window = Window()
        self.jobs.window_catalog = dict(min_start=1000, max_end=30000)
        value = dict(scenario='window', request_id='d'*32, start=1000, end=2000)
        self.jobs.submit(value)
        self.assertTrue(self.jobs.submit(value)['duplicate'])
        for invalid in (dict(value,end=2100),dict(value,extra=True),dict(value,start=True)):
            with self.assertRaises(ValueError):self.jobs.submit(invalid)
        self.assertEqual(self.calls,1)

    def test_coupled_scenario_cannot_change_binding_or_nonce_payload(self):
        class Coupled:
            @staticmethod
            def validate_window(start, end, catalog):
                if type(start) is not int or type(end) is not int or not 1000 <= start < end <= 30000 or end-start > 21600:
                    raise ValueError('Invalid interval')
        self.jobs.coupled = Coupled()
        self.jobs.coupled_catalog = dict(min_start=1000,max_end=30000)
        value=dict(scenario='coupled',request_id='e'*32,start=1000,end=2000)
        self.jobs.submit(value);self.assertTrue(self.started.wait(1))
        self.assertTrue(self.jobs.submit(value)['duplicate'])
        for invalid in (dict(value,entity_id=1),dict(value,end=2100),dict(value,start=True)):
            with self.assertRaises(ValueError):self.jobs.submit(invalid)
        self.assertEqual(self.calls,1)


class Legacy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def deny(self, status=405):
        self.send_response(status)
        self.send_header('Content-Length', '0')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
    def do_GET(self):
        self.deny(204)
    do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_TRACE = do_CONNECT = deny


class Handler(PortalMixin, Legacy):
    pass


class HTTPBoundary(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.server.assets = Path(__file__).parent
        self.server.csrf_token = 't' * 43
        self.calls = []
        def submit(value):
            self.calls.append(value)
            if value.get('scenario') != 'standard' or set(value) != {'scenario', 'request_id'}:
                raise ValueError()
            return dict(duplicate=False)
        self.server.jobs = types.SimpleNamespace(status=lambda: dict(running=False), submit=submit)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.host = '127.0.0.1:' + str(self.server.server_port)
        self.body = json.dumps(dict(scenario='standard', request_id='a' * 32)).encode()

    def request(self, method='POST', path='/playground/api/run', headers=None, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        fields = {'Origin': 'http://' + self.host, 'X-HC-Playground-Token': self.server.csrf_token,
                  'Content-Type': 'application/json'}
        fields.update(headers or {})
        conn.request(method, path, body=self.body if body is None and method == 'POST' else body, headers=fields)
        response = conn.getresponse()
        result = response.status, response.read(), dict(response.getheaders())
        conn.close()
        return result

    def test_real_post_admits_only_reviewed_request(self):
        self.assertEqual(self.request()[0], 202)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.request(body=b'{"scenario":"shell","request_id":"a"}')[0], 400)

    def test_wrong_origin_host_token_or_upgrade_denied(self):
        for headers in ({'Origin': 'https://evil.example'}, {'Origin': 'null'},
                        {'Host': 'evil.example'}, {'X-HC-Playground-Token': 'wrong'}, {'Upgrade': 'websocket'}):
            with self.subTest(headers=headers):
                self.assertEqual(self.request(headers=headers)[0], 403)
        self.assertFalse(self.calls)

    def test_unknown_write_routes_and_methods_denied(self):
        for method, path in [('POST', '/api/backup/create'), ('POST', '/playground/api/run?extra=1'),
                             ('PUT', '/playground/api/run'), ('DELETE', '/playground/api/run')]:
            self.assertEqual(self.request(method, path)[0], 405)
        self.assertFalse(self.calls)

    def test_json_content_type_size_and_duplicates(self):
        self.assertEqual(self.request(headers={'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.request(body=b'x' * 257)[0], 413)
        self.assertEqual(self.request(body=b'{"scenario":"standard","scenario":"shell"}')[0], 400)
        self.assertFalse(self.calls)

    def test_get_head_assets_csp_no_cache_and_no_writes(self):
        status, body, headers = self.request('GET', '/playground/')
        self.assertEqual(status, 200)
        self.assertIn(self.server.csrf_token.encode(), body)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['X-Frame-Options'], 'DENY')
        self.assertIn("frame-ancestors 'none'", headers['Content-Security-Policy'])
        status, body, head_headers = self.request('HEAD', '/playground/')
        self.assertEqual(status, 200)
        self.assertFalse(body)
        self.assertEqual(head_headers['Content-Length'], headers['Content-Length'])
        self.assertEqual(self.request('GET', '/playground/../secret')[0], 404)
        self.assertEqual(self.request('GET', '/health/ready')[0], 204)
        self.assertFalse(self.calls)

    def test_duplicate_content_length_and_transfer_encoding_denied(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        conn.putrequest('POST', '/playground/api/run')
        for name, value in [('Origin', 'http://' + self.host), ('X-HC-Playground-Token', self.server.csrf_token),
                            ('Content-Type', 'application/json'), ('Content-Length', '2'), ('Content-Length', '2')]:
            conn.putheader(name, value)
        conn.endheaders(b'{}')
        response = conn.getresponse()
        self.assertEqual(response.status, 400)
        response.read()
        conn.close()
        self.assertEqual(self.request(headers={'Transfer-Encoding': 'chunked'})[0], 400)
        self.assertFalse(self.calls)


if __name__ == '__main__':
    unittest.main(verbosity=2)
