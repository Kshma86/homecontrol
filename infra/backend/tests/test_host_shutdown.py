"""No real scheduling: synthetic logind, API and Unix capability tests."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import threading
import os
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'scripts/hostops'))
from host_shutdown import ShutdownCapabilities, ShutdownConflict
from host_operations_client import HostOperationsClient
from server import CapabilityServer, OperationJournal
from executor import Executor

NOW = datetime(2026, 11, 12, 10, tzinfo=timezone.utc).timestamp()
WHEN = '2026-11-13T07:30'


class FakeLogind:
    def __init__(self):
        self.mode = ''
        self.usec = 0
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append(args)
        if 'get-property' in args:
            return json.dumps({'type': '(st)', 'data': [self.mode, self.usec]}).encode()
        if 'ScheduleShutdown' in args:
            self.mode, self.usec = args[-2], int(args[-1])
        elif 'CancelScheduledShutdown' in args:
            self.mode, self.usec = '', 0
        else:
            raise AssertionError(args)
        return b''

    def writes(self):
        return [args for args in self.calls if 'call' in args]


class ShutdownTest(unittest.TestCase):
    def setUp(self):
        self.logind = FakeLogind()
        self.service = ShutdownCapabilities(self.logind, lambda: NOW)

    def schedule(self, **overrides):
        return self.service.dispatch(dict(action='schedule', local_at=WHEN, confirm='POWER_OFF_HC', **overrides))

    def test_schedule_readback_after_service_restart_and_cancel(self):
        result = self.schedule()
        self.assertTrue(result['active'])
        self.assertEqual(result['scheduled_at'], '2026-11-13T06:30:00+00:00')
        self.assertEqual(self.logind.writes()[0][-3:], ['st', 'poweroff', str(self.logind.usec)])
        restarted = ShutdownCapabilities(self.logind, lambda: NOW)
        self.assertEqual(restarted.dispatch({'action': 'status'}), result)
        cancelled = restarted.dispatch(dict(action='cancel', schedule_id=result['schedule_id'], confirm='CANCEL_HC_SHUTDOWN'))
        self.assertFalse(cancelled['active'])
        self.assertEqual(len(self.logind.writes()), 2)

    def test_invalid_dates_confirmation_and_arbitrary_fields_never_write(self):
        examples = [dict(action='schedule', local_at=value, confirm='POWER_OFF_HC') for value in
                    ('2026-11-12T10:59', '2026-11-12T11:01', '2026-12-20T12:00',
                     '2026-02-30T12:00', 'tomorrow', None, '2026-11-13T07:30;id')]
        examples += [dict(action='schedule', local_at=WHEN, confirm='yes'),
                     dict(action='schedule', local_at=WHEN, confirm='POWER_OFF_HC', command='reboot'),
                     dict(action='status', command='poweroff'), {'action': 'reboot'},
                     dict(action='cancel', schedule_id='poweroff:123', confirm='yes')]
        for args in examples:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.service.dispatch(args)
        self.assertEqual(self.logind.writes(), [])

    def test_dst_gap_and_repeated_hour_rejected(self):
        for date, value in [('2026-03-28', '2026-03-29T02:30'), ('2026-10-24', '2026-10-25T02:30')]:
            service = ShutdownCapabilities(self.logind, lambda: datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp())
            with self.assertRaises(ValueError):
                service.dispatch(dict(action='schedule', local_at=value, confirm='POWER_OFF_HC'))
        self.assertEqual(self.logind.writes(), [])

    def test_existing_schedule_never_replaced_and_stale_cancel_rejected(self):
        result = self.schedule()
        with self.assertRaises(ShutdownConflict): self.schedule()
        self.logind.usec += 60_000_000
        with self.assertRaises(ShutdownConflict):
            self.service.dispatch(dict(action='cancel', schedule_id=result['schedule_id'], confirm='CANCEL_HC_SHUTDOWN'))
        self.assertEqual(len(self.logind.writes()), 1)
        self.logind.mode = 'reboot'
        current = self.service.dispatch({'action': 'status'})
        self.assertFalse(current['can_cancel'])
        with self.assertRaises(ValueError):
            self.service.dispatch(dict(action='cancel', schedule_id=current['schedule_id'], confirm='CANCEL_HC_SHUTDOWN'))
        self.assertEqual(len(self.logind.writes()), 1)

    def test_transport_failure_and_unverified_write_do_not_report_success(self):
        self.service.run = Mock(side_effect=RuntimeError('bus unavailable'))
        with self.assertRaises(RuntimeError): self.schedule()
        self.assertEqual(self.logind.writes(), [])
        self.service.run = lambda *a, **k: b'{"type":"(st)","data":["",0]}'
        with self.assertRaises(RuntimeError): self.schedule()

    def test_socket_roundtrip_journals_mutations_and_does_not_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            journal = OperationJournal(path / 'jobs')
            executor = Executor(Mock(), Mock(), shutdown=self.service)
            server = CapabilityServer(path / 'socket', executor, journal, allowed_uid=os.getuid())
            thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
            thread.start()
            try:
                client = HostOperationsClient(path / 'socket')
                args = dict(action='schedule', local_at=WHEN, confirm='POWER_OFF_HC')
                result = client.call('shutdown', request_id='1'*32, **args)
                self.assertEqual(client.call('shutdown', request_id='1'*32, **args), result)
                self.assertEqual(len(self.logind.writes()), 1)
                self.assertEqual(journal.lookup('1'*32)['state'], 'completed')
                self.assertEqual(client.call('shutdown', action='status'), result)
                self.assertFalse(client.call('shutdown', action='cancel', schedule_id=result['schedule_id'],
                                             confirm='CANCEL_HC_SHUTDOWN')['active'])
            finally:
                server.shutdown(); server.server_close(); thread.join(2)


class ShutdownRoutesTest(unittest.TestCase):
    def setUp(self):
        from flask import Flask
        from api_route_modules import register_admin_routes
        app = Flask(__name__)
        register_admin_routes(app, get_context_service=lambda: None, get_admin_service=lambda: None,
                              get_process_binding_service=lambda: None, get_season_profile_service=lambda: None,
                              json_ready=lambda value: value)
        self.client = app.test_client()

    @patch('host_operations_client.HostOperationsClient.call')
    def test_routes_forward_only_fixed_capability(self, call):
        call.return_value = {'active': False}
        self.assertFalse(self.client.get('/api/admin/shutdown').get_json()['active'])
        call.assert_called_with('shutdown', timeout=25, action='status')
        body = dict(local_at=WHEN, confirm='POWER_OFF_HC')
        self.assertEqual(self.client.post('/api/admin/shutdown', json=body).status_code, 200)
        call.assert_called_with('shutdown', timeout=25, action='schedule', **body)
        body = dict(schedule_id='poweroff:123', confirm='CANCEL_HC_SHUTDOWN')
        self.assertEqual(self.client.delete('/api/admin/shutdown', json=body).status_code, 200)
        call.assert_called_with('shutdown', timeout=25, action='cancel', **body)

    @patch('host_operations_client.HostOperationsClient.call')
    def test_cross_origin_non_json_and_unexpected_fields_rejected(self, call):
        body = dict(local_at=WHEN, confirm='POWER_OFF_HC')
        self.assertEqual(self.client.post('/api/admin/shutdown', json=body,
                                         headers={'Origin': 'https://untrusted.test'}).status_code, 403)
        self.assertEqual(self.client.post('/api/admin/shutdown', data=json.dumps(body)).status_code, 400)
        self.assertEqual(self.client.post('/api/admin/shutdown', json={**body, 'command': 'halt'}).status_code, 400)
        self.assertEqual(self.client.delete('/api/admin/shutdown', json={}).status_code, 400)
        call.assert_not_called()

    @patch('host_operations_client.HostOperationsClient.call')
    def test_errors_never_return_ok(self, call):
        for exc, status in [(ValueError('invalid'), 400), (RuntimeError('offline'), 503), (TimeoutError('timeout'), 503)]:
            call.side_effect = exc
            response = self.client.get('/api/admin/shutdown')
            self.assertEqual(response.status_code, status)
            self.assertFalse(response.get_json()['ok'])


if __name__ == '__main__': unittest.main()
