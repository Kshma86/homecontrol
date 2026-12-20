import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from flask import Flask
from network_history import NetworkHistory, summarize, DAY
from network_monitor_routes import register_network_monitor_routes
from network_monitor_service import NetworkMonitorService


def fixture(at='2026-11-28T18:00:00+00:00'):
    devices = []
    for id in ('router', 'living', 'green'):
        devices.append({'id': id, 'state': 'authenticated', 'tcp': {'80': {'reachable': True, 'latency_ms': 2}},
            'queries': [{'id': 'status', 'state': 'ok', 'data': {'clients_total': 3, 'cpu_usage': .1, 'mem_usage': .5}}], 'raw_reads': []})
    router = devices[0]
    router['queries'][0]['data']['devices'] = [{'macaddr': 'EC-E3-34-DA-0A-AC', 'active': True, 'ap_name': 'Living_room', 'signal': -65}]
    router['queries'].append({'id': 'mesh_nodes', 'state': 'ok', 'data': [{'macaddr': '78-8C-B5-4D-8E-D4', 'parent_macaddr': 'A8-42-A1-64-0D-60', 'status': 'connected', 'connect_type': 'wireless', 'client_num': 2}]})
    router['raw_reads'].append({'endpoint': 'admin/easymesh?form=mesh_sclient_detail', 'data': {'mac': '78-8C-B5-4D-8E-D4', 'signal_strength_24g': -77, 'signal_strength_5g': -128, 'password': 'must-not-persist'}})
    p1 = {'readers': {'esp-p1-1': {'mqtt_connected': True, 'receipt_age_sec': 1, 'retained': False, 'payload_error': False, 'current_connection_sample': True}},
          'hc_reader_diagnostics': {'wifi_rssi_dbm': -64, 'uptime_s': 1000, 'frames_bad': 2}, 'hc_reader_diagnostics_age_sec': 1, 'hc_reader_diagnostics_current_connection': True}
    return {'devices': devices, 'observed_at': at}, p1


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / 'private' / 'history.sqlite3'
        self.history = NetworkHistory(self.path)
        self.now = 1795890000

    def tearDown(self): self.directory.cleanup()

    def test_minute_samples_no_raw_data_and_persistence(self):
        s, p = fixture()
        for second in range(0, 121, 5): self.history.observe(s, p, self.now + second)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('select count(*) from samples').fetchone()[0], 3)
            self.assertEqual(db.execute('select count(*) from events').fetchone()[0], 1)
            text = db.execute('select data from samples limit 1').fetchone()[0]
            self.assertNotIn('password', text); self.assertNotIn('must-not-persist', text)
            sample = json.loads(text)
            self.assertEqual(sample['mesh'][0]['signal_2g'], -77)
            self.assertIsNone(sample['mesh'][0]['signal_5g'])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        reopened = NetworkHistory(self.path).payload(hours=1, now=self.now + 122)
        self.assertEqual(len(reopened['samples']), 3)
        self.assertFalse(reopened['recording'])

    def test_p1_stale_recovery_retained_and_restart(self):
        s, p = fixture();self.history.observe(s, p, self.now)
        p['readers']['esp-p1-1']['receipt_age_sec'] = 31
        self.history.observe(s, p, self.now + 5);self.history.observe(s, p, self.now + 10)
        p['readers']['esp-p1-1']['receipt_age_sec'] = 1
        p['hc_reader_diagnostics']['uptime_s'] = 20
        self.history.observe(s, p, self.now + 15)
        events = self.history.payload(now=self.now + 15)['events']
        self.assertEqual(sum(e['kind'] == 'telemetry' for e in events), 2)
        self.assertEqual(sum(e['kind'] == 'restart' for e in events), 1)
        p['readers']['esp-p1-1']['retained'] = True
        self.assertEqual(summarize(s, p, self.now)['p1']['state'], 'awaiting_live')
        p['hc_reader_diagnostics_age_sec'] = 121
        self.assertIsNone(summarize(s, p, self.now)['p1']['device_signal_dbm'])

    def test_mesh_read_failure_is_distinct_from_network_loss_and_parent_change(self):
        s, p = fixture();self.history.observe(s, p, self.now)
        failed = copy.deepcopy(s);failed['observed_at'] = 'next'
        failed['devices'][0]['state'] = 'read_error';failed['devices'][0]['queries'] = []
        self.history.observe(failed, p, self.now + 30)
        s['observed_at'] = 'next-again'
        s['devices'][0]['queries'][1]['data'][0]['parent_macaddr'] = '7C-F1-7E-B0-F0-06'
        self.history.observe(s, p, self.now + 60)
        events = self.history.payload(now=self.now + 60)['events']
        self.assertTrue(any(e['kind'] == 'mesh_parent' and e['old'] == 'living' and e['new'] == 'router' for e in events))
        self.assertFalse(any(e['kind'] == 'reachable' for e in events))
        self.assertTrue(any(e['kind'] == 'read_state' for e in events))

    def test_missing_mesh_node_and_reappearance_preserve_route_comparison(self):
        s, p = fixture(); self.history.observe(s, p, self.now)
        nodes = s['devices'][0]['queries'][1]['data']
        s['devices'][0]['queries'][1]['data'] = []
        s['observed_at'] = 'missing'; self.history.observe(s, p, self.now + 30)
        self.assertEqual(self.history.latest['mesh'][1]['state'], 'not_listed')
        nodes[0]['parent_macaddr'] = '7C-F1-7E-B0-F0-06'
        s['devices'][0]['queries'][1]['data'] = nodes
        s['observed_at'] = 'returned'; self.history.observe(s, p, self.now + 60)
        events = self.history.payload(now=self.now + 60)['events']
        self.assertTrue(any(e['kind'] == 'mesh_parent' and e['new'] == 'router' for e in events))
        self.assertTrue(any(e['kind'] == 'mesh_state' and e['new'] == 'not_listed' for e in events))

    def test_error_counters_produce_one_delta_event_not_one_per_poll(self):
        s, p = fixture(); self.history.observe(s, p, self.now)
        p['hc_reader_diagnostics']['frames_bad'] = 5
        self.history.observe(s, p, self.now + 5); self.history.observe(s, p, self.now + 10)
        events = [e for e in self.history.payload(now=self.now + 10)['events'] if e['kind'] == 'diagnostic_errors']
        self.assertEqual(len(events), 1); self.assertEqual(events[0]['new'], {'frames_bad': 3})

    def test_tcp_transition_once_per_new_collection(self):
        s, p = fixture();self.history.observe(s, p, self.now)
        s['observed_at'] = 'second';s['devices'][1]['tcp']['80']['reachable'] = False
        self.history.observe(s, p, self.now + 30)
        self.history.observe(s, p, self.now + 35)
        self.assertEqual(sum(e['kind'] == 'reachable' for e in self.history.payload(now=self.now + 35)['events']), 1)

    def test_retention_pagination_filters_and_downsampling(self):
        s, p = fixture();self.history.observe(s, p, self.now)
        with self.history.connect() as db:
            db.executemany('insert into events(at,target,kind,data) values(?,?,?,?)', [(self.now+i, 'living', 'reachable', '{}') for i in range(120)])
            db.execute('insert into events(at,target,kind,data) values(?,?,?,?)', (self.now-31*DAY, 'living', 'reachable', '{}'))
            db.execute('insert into samples(at,data) values(?,?)', (self.now-15*DAY, '{}'))
        self.history.last_cleanup = 0
        self.history.observe(s, p, self.now + 121)
        first = self.history.payload(target='living', now=self.now + 121)
        second = self.history.payload(target='living', before=first['next_before'], now=self.now + 121)
        self.assertEqual(len(first['events']), 100);self.assertEqual(len(second['events']), 20)
        self.assertFalse(set(e['id'] for e in first['events']) & set(e['id'] for e in second['events']))
        with self.history.connect() as db:
            self.assertEqual(db.execute('select count(*) from samples where at < ?', (self.now-14*DAY,)).fetchone()[0], 0)
            db.executemany('insert into samples(at,data) values(?,?)', [(self.now-i*60, json.dumps({'at':str(i)})) for i in range(2000)])
        self.assertLessEqual(len(self.history.payload(now=self.now + 121)['samples']), 721)

    def test_event_cap_is_enforced_on_each_event_write(self):
        s, p = fixture(); self.history.observe(s, p, self.now)
        with self.history.connect() as db:
            db.executemany('insert into events(at,target,kind,data) values(?,?,?,?)', [(self.now, 'living', 'reachable', '{}')] * 20005)
        p['readers']['esp-p1-1']['receipt_age_sec'] = 31
        self.history.observe(s, p, self.now + 5)
        with self.history.connect() as db:
            self.assertEqual(db.execute('select count(*) from events').fetchone()[0], 20000)

    def test_read_api_validation_and_no_store(self):
        s, p = fixture();self.history.observe(s, p, self.now)
        app = Flask(__name__);service = Mock(history=self.history)
        register_network_monitor_routes(app, lambda: service)
        client = app.test_client()
        for query in ('hours=-1', 'hours=no', 'target=bad', 'before=-1', 'before=no'):
            self.assertEqual(client.get('/api/debug/network/history?' + query).status_code, 400)
        response = client.get('/api/debug/network/history')
        self.assertEqual(response.status_code, 200);self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_worker_runs_without_browser_and_closes(self):
        service = NetworkMonitorService(credential_path=Path(self.directory.name) / 'credentials.json')
        s, p = fixture();service.payload = Mock(return_value={**s, 'p1': p})
        service.history_stop.wait = Mock(side_effect=lambda _: service.history_stop.set())
        service.start_history();service.history_worker.join(2)
        service.payload.assert_called_once()
        self.assertIsNotNone(service.history.latest)
        service.close()

    def test_restart_detected_after_diagnostics_gap(self):
        s, p = fixture(); self.history.observe(s, p, self.now)
        p['hc_reader_diagnostics_age_sec'] = 130
        self.history.observe(s, p, self.now + 130)
        p['hc_reader_diagnostics_age_sec'] = 1
        p['hc_reader_diagnostics']['uptime_s'] = 10
        self.history.observe(s, p, self.now + 140)
        self.assertTrue(any(e['kind'] == 'restart' for e in self.history.payload(now=self.now + 140)['events']))

    @patch('network_monitor_service.socket.create_connection')
    @patch('tplinkrouterc6u.TplinkRE330Router.supports', return_value=True)
    def test_expired_successful_session_retries_once_but_auth_failure_stops(self, supports, connection):
        service = NetworkMonitorService(credential_path=Path(self.directory.name) / 'credentials.json')
        credentials = {'username': 'admin', 'password': 'test-only'}
        service.auth_blocked.add('living')
        service.auth_errors['living'] = {'error_code': 'session_read_failed', 'error': 'safe'}
        service.read_retry_after['living'] = 100
        service.connect = Mock(side_effect=RuntimeError('invalid password private-material'))
        with patch('network_monitor_service.time.monotonic', return_value=99):
            self.assertEqual(service.inspect({'id': 'living', 'ip': '127.0.0.1', 'role': 'satellite'}, credentials)['state'], 'read_error')
            service.connect.assert_not_called()
        with patch('network_monitor_service.time.monotonic', return_value=101):
            self.assertEqual(service.inspect({'id': 'living', 'ip': '127.0.0.1', 'role': 'satellite'}, credentials)['state'], 'auth_error')
        with patch('network_monitor_service.time.monotonic', return_value=999):
            service.inspect({'id': 'living', 'ip': '127.0.0.1', 'role': 'satellite'}, credentials)
        service.connect.assert_called_once()
        service.close()

    def test_database_failure_visible_and_recoverable(self):
        s, p = fixture()
        with patch.object(self.history, 'connect', side_effect=sqlite3.OperationalError('private path')):
            self.history.observe(s, p, self.now)
        self.assertIsNotNone(self.history.error)
        self.history.observe(s, p, self.now + 5)
        self.assertIsNone(self.history.error)
