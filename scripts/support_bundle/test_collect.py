import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

import collect as c

SECRET = 'SENTINEL_PASSWORD_private-household@example.invalid_192.168.9.9'


class ProjectionTests(unittest.TestCase):
    def test_backup_drops_unknown_fields_and_poisoned_allowed_values(self):
        raw = dict(activity=dict(jobs=[dict(state=SECRET, mode=SECRET,
                   created_at=SECRET, exit_code=SECRET, path=SECRET, error=SECRET,
                   run_id=SECRET, credential=dict(password=SECRET))], runner_lock=SECRET),
                   configuration=SECRET)
        data = c.project_backup(raw)
        self.assertNotIn(SECRET, json.dumps(data))
        self.assertEqual(data['jobs'], [dict(state=None, mode=None, created_at=None,
                                          started_at=None, finished_at=None, exit_code=None)])

    def test_backup_bounds_jobs(self):
        data = c.project_backup(dict(activity=dict(jobs=[dict(state='success')] * 35)))
        self.assertEqual(len(data['jobs']), 20)
        self.assertTrue(data['jobs_truncated'])

    def test_backup_rejects_malformed_structure(self):
        for value in (None, [], {}, dict(activity=dict(jobs=SECRET))):
            with self.assertRaises(ValueError):
                c.project_backup(value)

    def test_container_typed_projection_rejects_poison_and_bool_numbers(self):
        data = c.project_container([SECRET, SECRET, True, SECRET, SECRET, SECRET], 'homecontrol-backend')
        self.assertNotIn(SECRET, json.dumps(data))
        self.assertTrue(all(data[k] is None for k in ('image', 'state', 'restarts', 'started_at', 'health', 'running')))
        good = c.project_container(['sha256:' + 'a' * 64, 'running', 2,
                                    '2026-12-17T09:00:00.123456789Z', 'healthy', True], 'homecontrol-backend')
        self.assertEqual(good['restarts'], 2)
        self.assertTrue(good['running'])
        self.assertEqual(good['started_at'], '2026-12-17T09:00:00.123456+00:00')

    def test_unit_strict_projection_and_utc_timestamps(self):
        raw = '\n'.join(['ActiveState=active', 'SubState=waiting', 'Result=success',
                         'ExecMainStatus=75', 'NextElapseUSecRealtime=Fri 2026-12-18 01:15:00 UTC',
                         'LastTriggerUSec=' + SECRET, 'Environment=' + SECRET])
        data = c.project_unit(raw)
        self.assertNotIn(SECRET, json.dumps(data))
        self.assertEqual(data['ExecMainStatus'], 75)
        self.assertEqual(data['NextElapseUSecRealtime'], '2026-12-18T01:15:00+00:00')
        self.assertIsNone(data['LastTriggerUSec'])

    def test_timestamp_and_digest_do_not_accept_arbitrary_strings(self):
        for value in (SECRET, '2026-99-99T12:00:00Z', True, None, 'a' * 10000):
            self.assertIsNone(c.timestamp(value))
            self.assertIsNone(c.digest(value))

    def test_exception_message_never_exported(self):
        def fail():
            raise RuntimeError(SECRET)
        self.assertEqual(c.section(fail), dict(available=False, reason='collection_failed'))

    def test_collection_only_requests_minimal_fixed_sources(self):
        commands = []
        def command(args):
            commands.append(args)
            if args[0].endswith('docker'):
                return json.dumps(['sha256:' + 'a' * 64, 'running', 0,
                                   '2026-12-17T09:00:00Z', 'healthy', True])
            return 'ActiveState=active\nSubState=waiting\nResult=success\nExecMainStatus=0'
        def api(path, body=False):
            return dict(activity=dict(jobs=[dict(state='success', error=SECRET)]), secret=SECRET) if body else dict(http_status=200)
        with patch.object(c, 'run_command', side_effect=command), patch.object(c, 'get_local', side_effect=api):
            report = c.collect()
        self.assertTrue(report['collection_complete'])
        self.assertNotIn(SECRET, json.dumps(report))
        self.assertEqual(len(commands), 20)
        for args in commands[:16]:
            self.assertEqual(args[:4], ['/usr/bin/docker', '--host', 'unix:///var/run/docker.sock', 'inspect'])
            self.assertNotIn('.Config', args[5])
            self.assertNotIn('.Mounts', args[5])

    def test_unavailable_source_yields_incomplete_explicit_report(self):
        with patch.object(c, 'run_command', side_effect=RuntimeError(SECRET)), patch.object(c, 'get_local', side_effect=TimeoutError(SECRET)):
            report = c.collect()
        self.assertFalse(report['collection_complete'])
        self.assertNotIn(SECRET, json.dumps(report))

    def test_command_error_output_and_environment_are_not_returned(self):
        from subprocess import CompletedProcess
        with patch.dict(os.environ, {'DOCKER_HOST': 'tcp://' + SECRET, 'DOCKER_CONTEXT': SECRET}), patch.object(c.subprocess, 'run', return_value=CompletedProcess([], 1, SECRET, SECRET)) as run:
            result = c.section(lambda: c.run_command(['/usr/bin/docker', 'version']))
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertNotIn('DOCKER_HOST', run.call_args.kwargs['env'])
        self.assertEqual(run.call_args.kwargs['env']['TZ'], 'UTC')


class ArchiveTests(unittest.TestCase):
    def test_archive_has_exact_members_hashes_and_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bundle.tar.gz'
            receipt = c.write_bundle(path, dict(collection_complete=True, fixture='synthetic'))
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(receipt['bundle_sha256'], hashlib.sha256(path.read_bytes()).hexdigest())
            with tarfile.open(path) as archive:
                self.assertEqual(archive.getnames(), ['manifest.json', 'report.json'])
                self.assertTrue(all(m.isfile() and m.mode == 0o600 and m.uid == 0 for m in archive))
                report = archive.extractfile('report.json').read()
                manifest = json.load(archive.extractfile('manifest.json'))
                self.assertEqual(manifest['files']['report.json']['sha256'], hashlib.sha256(report).hexdigest())

    def test_existing_file_and_symlink_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'existing'
            path.write_text('keep')
            link = Path(directory) / 'link'
            link.symlink_to(path)
            for output in (path, link):
                with self.assertRaises(FileExistsError):
                    c.write_bundle(output, dict(collection_complete=True))
            self.assertEqual(path.read_text(), 'keep')

    def test_shared_output_directory_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            os.chmod(directory, 0o755)
            with self.assertRaises(PermissionError):
                c.write_bundle(Path(directory) / 'bundle', dict(collection_complete=True))


class HttpTests(unittest.TestCase):
    def test_arbitrary_endpoint_rejected_without_network(self):
        with patch.object(c.urllib.request, 'build_opener') as opener:
            with self.assertRaises(ValueError):
                c.get_local('https://example.invalid/' + SECRET)
            opener.assert_not_called()

    def test_redirect_is_not_followed_using_real_loopback_server(self):
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                calls.append(self.path)
                self.send_response(302)
                self.send_header('Location', '/secret-target')
                self.end_headers()
            def log_message(self, *args):
                pass
        with HTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), c.NoRedirect())
                with self.assertRaises(urllib.error.HTTPError):
                    opener.open('http://127.0.0.1:%s/start' % server.server_port, timeout=2)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(calls, ['/start'])

    def test_oversized_api_response_is_rejected(self):
        class Response(io.BytesIO):
            status = 200
        with patch.object(c.urllib.request, 'build_opener') as builder:
            builder.return_value.open.return_value = Response(b'x' * (1024 * 1024 + 1))
            with self.assertRaises(ValueError):
                c.get_local('/api/backup', body=True)


if __name__ == '__main__':
    unittest.main()
