"""Concurrent cached network reads must not occupy the long diagnostic slot."""
import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import tempfile
import unittest
from flask import Flask, g, jsonify, request
import worker_runtime
from worker_runtime import RequestCapacity
from network_monitor_service import NetworkMonitorService
from network_monitor_routes import register_network_monitor_routes


class NetworkCapacityTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.capacity = RequestCapacity()
        self.app = Flask(__name__)
        # Use production admission/teardown hooks without importing live automation.
        source = ast.parse(Path(worker_runtime.__file__).with_name('app.py').read_text())
        nodes = [n for n in source.body if isinstance(n, ast.FunctionDef) and n.name in ('admit_long_request', 'release_long_request')]
        namespace = dict(app=self.app, _REQUEST_CAPACITY=self.capacity, request=request, g=g, jsonify=jsonify)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'production-admission', 'exec'), namespace)
        self.service = NetworkMonitorService(credential_path=Path(self.directory.name) / 'credentials.json')
        self.service.busy = True
        self.service.snapshot = {'devices': [], 'observed_at': None}
        register_network_monitor_routes(self.app, lambda: self.service)
        self.entered, self.release = threading.Event(), threading.Event()
        @self.app.get('/api/debug/logs/slow')
        def slow():
            self.entered.set(); self.release.wait(3)
            return jsonify(ok=True)
        @self.app.get('/api/debug/logs/error')
        def error(): raise RuntimeError('test-only')
        @self.app.get('/api/irrigation/command')
        def control(): return jsonify(ok=True)

    def tearDown(self):
        self.release.set()
        self.service.close()
        self.directory.cleanup()

    def fetch(self, path, method='GET', headers=None):
        with self.app.test_client() as client:
            r=client.open(path, method=method, headers=headers or {})
            return r.status_code, r.get_json()

    def test_cached_reads_parallel_with_slow_diagnostic_and_each_other(self):
        with ThreadPoolExecutor(max_workers=10) as pool:
            slow = pool.submit(self.fetch, '/api/debug/logs/slow')
            self.assertTrue(self.entered.wait(1))
            try:
                pending = [pool.submit(self.fetch, path) for _ in range(10) for path in ('/api/debug/network', '/api/debug/network/history')]
                self.assertTrue(all(f.result(timeout=2)[0] == 200 for f in pending))
                code, data = self.fetch('/api/debug/logs/slow')
                self.assertEqual(code, 503);self.assertEqual(data['code'], 'capacity_exhausted')
                self.assertEqual(self.fetch('/api/irrigation/command')[0], 200)
            finally:
                self.release.set()
            self.assertEqual(slow.result(timeout=2)[0], 200)
        self.assertTrue(self.capacity.acquire('diagnostic'))
        self.capacity.release('diagnostic')

    def test_only_exact_get_snapshots_bypass_and_websockets_still_guarded(self):
        for path in ('/api/debug/network', '/api/debug/network/history'):
            self.assertIsNone(self.capacity.category(path))
            self.assertEqual(self.capacity.category(path, method='POST'), 'diagnostic')
            self.assertEqual(self.capacity.category(path, upgrade='websocket'), 'websocket')
        for path in ('/api/debug/network/credentials/router', '/api/debug/network/retry/router', '/api/debug/logs', '/api/performance', '/api/debug/network/other'):
            self.assertEqual(self.capacity.category(path), 'diagnostic')
        self.assertEqual(sum(self.capacity.limits.values()), 5)
        for category, limit in self.capacity.limits.items():
            for _ in range(limit): self.assertTrue(self.capacity.acquire(category))
            self.assertFalse(self.capacity.acquire(category))
            for _ in range(limit): self.capacity.release(category)

    def test_failed_request_releases_slot_and_rejected_request_does_not_overrelease(self):
        self.app.logger.disabled=True
        self.assertEqual(self.fetch('/api/debug/logs/error')[0], 500)
        self.assertTrue(self.capacity.acquire('diagnostic'))
        self.assertEqual(self.fetch('/api/debug/logs/slow')[0], 503)
        self.assertFalse(self.capacity.acquire('diagnostic'))
        self.capacity.release('diagnostic')
        self.assertEqual(self.fetch('/api/debug/network/history')[0], 200)
