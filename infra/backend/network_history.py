"""Small, allowlisted network samples and change events; never stores raw API responses."""
import json
import math
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path

DAY = 86400
TARGET_NAMES = {'router': 'Archer BE550', 'living': 'Living_room', 'green': 'Green room', 'p1': 'HC P1', 'monitor': 'Megfigyelés'}
MAC_IDS = {'7C-F1-7E-B0-F0-06': 'router', 'A8-42-A1-64-0D-60': 'living', '78-8C-B5-4D-8E-D4': 'green'}
P1_MAC = 'EC-E3-34-DA-0A-AC'


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def signal(value):
    value = number(value)
    return value if value is not None and -127 < value < 0 else None


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def summarize(snapshot, p1, now):
    devices = []
    for d in snapshot.get('devices', []):
        if d.get('id') not in ('router', 'living', 'green'):
            continue
        queries = {q['id']: q for q in d.get('queries', [])}
        status = queries.get('status', {}).get('data') or {}
        tcp = d.get('tcp', {}).get('80', {})
        devices.append({'id': d['id'], 'reachable': tcp.get('reachable'), 'latency_ms': number(tcp.get('latency_ms')),
            'read_state': d.get('state'), 'failed_queries': sorted(q['id'] for q in d.get('queries', []) if q.get('state') in ('error', 'partial_error')) if d.get('queries') else None, 'session_renewals': d.get('session_renewals', 0), 'clients': number(status.get('clients_total')),
            'cpu_percent': round(status['cpu_usage'] * 100, 1) if number(status.get('cpu_usage')) is not None else None,
            'memory_percent': round(status['mem_usage'] * 100, 1) if number(status.get('mem_usage')) is not None else None})
    router = next((d for d in snapshot.get('devices', []) if d.get('id') == 'router'), {})
    queries = {q['id']: q for q in router.get('queries', [])}
    nodes = queries.get('mesh_nodes', {})
    mesh = []
    if nodes.get('state') == 'ok':
        for node in nodes.get('data') or []:
            target = MAC_IDS.get(node.get('macaddr'))
            if target not in ('living', 'green'):
                continue
            mesh.append({'id': target, 'state': node.get('status'), 'parent': MAC_IDS.get(node.get('parent_macaddr'), 'unknown'),
                'connection': node.get('connect_type'), 'clients': number(node.get('client_num'))})
    if nodes.get('state') == 'ok':
        for target in ('living', 'green'):
            if not any(item['id'] == target for item in mesh):
                mesh.append({'id': target, 'state': 'not_listed', 'parent': None, 'connection': None, 'clients': None})
    for item in mesh:
        item.update(signal_2g=None, signal_5g=None)
        for read in router.get('raw_reads', []):
            raw = read.get('data')
            if 'mesh_sclient_detail' in read.get('endpoint', '') and isinstance(raw, dict) and MAC_IDS.get(raw.get('mac')) == item['id']:
                item.update(signal_2g=signal(raw.get('signal_strength_24g')), signal_5g=signal(raw.get('signal_strength_5g')))
    client = None
    status = queries.get('status', {})
    if status.get('state') == 'ok':
        client = next((c for c in (status.get('data') or {}).get('devices', []) if c.get('macaddr') == P1_MAC and c.get('active')), None)
    reader = (p1.get('readers') or {}).get('esp-p1-1') or {}
    age = number(reader.get('receipt_age_sec'))
    if not reader:
        state = 'unknown'
    elif not reader.get('mqtt_connected'):
        state = 'mqtt_offline'
    elif reader.get('payload_error'):
        state = 'invalid_payload'
    elif reader.get('retained') or not reader.get('current_connection_sample'):
        state = 'awaiting_live'
    elif age is None:
        state = 'no_data'
    else:
        state = 'fresh' if age <= 30 else 'stale'
    diag_age = number(p1.get('hc_reader_diagnostics_age_sec'))
    diag = p1.get('hc_reader_diagnostics') or {}
    diag_fresh = diag_age is not None and diag_age <= 120 and p1.get('hc_reader_diagnostics_current_connection') is True
    counters = {k: number(diag.get(k)) if diag_fresh else None for k in
        ('uptime_s', 'frames_ok', 'frames_bad', 'timeouts', 'overflows', 'mqtt_local_errors', 'mqtt_local_publishes')}
    return {'at': iso(now), 'mesh_observed_at': snapshot.get('observed_at'), 'devices': devices, 'mesh': mesh,
        'p1': {'state': state, 'age_s': round(age, 1) if age is not None else None,
            'ap': client.get('ap_name') if client else None, 'client_visible': bool(client) if status.get('state') == 'ok' else None,
            'ap_signal_dbm': signal(client.get('signal')) if client else None,
            'device_signal_dbm': signal(diag.get('wifi_rssi_dbm')) if diag_fresh else None,
            'diagnostics_fresh': diag_fresh, **counters}}


class NetworkHistory:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.previous = None
        self.mesh_baseline = {}
        self.p1_ap = None
        self.last_uptime = None
        self.last_counters = {}
        self.latest = None
        self.last_sample = 0
        self.last_cleanup = 0
        self.initialized = False
        self.error = None

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.path.is_symlink():
            raise OSError('History path is a symlink')
        # Create private before SQLite opens it; raw responses and passwords are never inserted.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        db = sqlite3.connect(str(self.path), timeout=3)
        db.execute('PRAGMA synchronous=NORMAL')
        if not self.initialized:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''CREATE TABLE IF NOT EXISTS samples (id INTEGER PRIMARY KEY, at REAL NOT NULL, data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS samples_at ON samples(at);
                CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, at REAL NOT NULL, target TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS events_at ON events(at);
                CREATE INDEX IF NOT EXISTS events_target ON events(target,at);''')
            self.initialized = True
        try:
            with db:
                yield db
        finally:
            db.close()

    def observe(self, snapshot, p1, now=None):
        now = time.time() if now is None else now
        latest = summarize(snapshot, p1, now)
        with self.lock:
            previous = self.previous
            events = []
            def event(target, kind, old=None, new=None):
                events.append((now, target, kind, json.dumps({'old': old, 'new': new}, separators=(',', ':'))))
            if previous is None:
                event('monitor', 'started')
            else:
                gap = now - datetime.fromisoformat(previous['at']).timestamp()
                if gap > 90:
                    event('monitor', 'gap', None, round(gap))
                # A collector snapshot is consumed once, independently of the 5-second P1 sampling.
                if latest['mesh_observed_at'] != previous['mesh_observed_at']:
                    old_devices = {d['id']: d for d in previous['devices']}
                    for d in latest['devices']:
                        old = old_devices.get(d['id'])
                        if old:
                            for key in ('reachable', 'read_state', 'failed_queries'):
                                if old[key] != d[key] and (key != 'failed_queries' or (old[key] is not None and d[key] is not None)):
                                    event(d['id'], key, old[key], d[key])
                    old_mesh = self.mesh_baseline
                    for d in latest['mesh']:
                        old = old_mesh.get(d['id'])
                        if old:
                            for key in ('state', 'parent', 'connection'):
                                if old[key] != d[key] and (key == 'state' or (d[key] is not None and old[key] is not None)):
                                    event(d['id'], 'mesh_' + key, old[key], d[key])
                    if self.p1_ap and latest['p1']['ap'] and self.p1_ap != latest['p1']['ap']:
                        event('p1', 'ap', self.p1_ap, latest['p1']['ap'])
                    if previous['p1']['client_visible'] is not None and latest['p1']['client_visible'] is not None and previous['p1']['client_visible'] != latest['p1']['client_visible']:
                        event('p1', 'client_visible', previous['p1']['client_visible'], latest['p1']['client_visible'])
                if previous['p1']['state'] != latest['p1']['state']:
                    event('p1', 'telemetry', previous['p1']['state'], latest['p1']['state'])
                old_up, new_up = self.last_uptime, latest['p1']['uptime_s']
                if old_up is not None and new_up is not None and new_up < old_up:
                    event('p1', 'restart', old_up, new_up)
                elif latest['p1']['diagnostics_fresh']:
                    increases = {k: latest['p1'][k] - old for k, old in self.last_counters.items()
                        if latest['p1'].get(k) is not None and latest['p1'][k] > old}
                    if increases: event('p1', 'diagnostic_errors', None, increases)
            sample_due = previous is None or now - self.last_sample >= 60
            try:
                if events or sample_due:
                    with self.connect() as db:
                        db.executemany('INSERT INTO events(at,target,kind,data) VALUES(?,?,?,?)', events)
                        if sample_due:
                            db.execute('INSERT INTO samples(at,data) VALUES(?,?)', (now, json.dumps(latest, separators=(',', ':'))))
                        if events:
                            db.execute('DELETE FROM events WHERE id <= (SELECT COALESCE(MAX(id),0)-20000 FROM events)')
                        if now - self.last_cleanup >= 3600:
                            db.execute('DELETE FROM samples WHERE at < ?', (now - 14 * DAY,))
                            db.execute('DELETE FROM events WHERE at < ?', (now - 30 * DAY,))
                    if sample_due: self.last_sample = now
                    self.last_cleanup = now if now - self.last_cleanup >= 3600 else self.last_cleanup
                for d in latest['mesh']:
                    prior = self.mesh_baseline.get(d['id'], {})
                    self.mesh_baseline[d['id']] = {**d, **({k: prior.get(k) for k in ('parent', 'connection')} if d['state'] == 'not_listed' else {})}
                if latest['p1']['diagnostics_fresh']:
                    self.last_counters = {k: latest['p1'][k] for k in ('frames_bad', 'timeouts', 'overflows', 'mqtt_local_errors') if latest['p1'][k] is not None}
                if latest['p1']['ap']: self.p1_ap = latest['p1']['ap']
                if latest['p1']['uptime_s'] is not None: self.last_uptime = latest['p1']['uptime_s']
                self.previous = latest
                self.latest = latest
                self.error = None
            except (OSError, sqlite3.Error):
                self.error = 'A hálózati előzmények mentése sikertelen.'

    def payload(self, hours=24, target='all', before=None, now=None):
        if type(hours) is not int or hours not in (1, 24, 168, 336, 720) or target not in ('all', *TARGET_NAMES):
            raise ValueError('Érvénytelen időszak vagy eszköz.')
        if before is not None and (type(before) is not int or before < 1):
            raise ValueError('Érvénytelen lapozás.')
        now = time.time() if now is None else now
        since = now - hours * 3600
        with self.lock:
            result = {'ok': True, 'recording': self.latest is not None and self.error is None and now - datetime.fromisoformat(self.latest['at']).timestamp() < 20, 'error': self.error,
                'latest': self.latest, 'sample_seconds': 60, 'mesh_poll_seconds': 30, 'p1_poll_seconds': 5,
                'sample_retention_days': 14, 'event_retention_days': 30, 'events': [], 'samples': [], 'next_before': None}
            if not self.path.exists(): return result
            try:
                with self.connect() as db:
                    clause = 'at >= ?'; args = [since]
                    if target != 'all': clause += ' AND target = ?'; args.append(target)
                    if before is not None: clause += ' AND id < ?'; args.append(before)
                    rows = db.execute('SELECT id,at,target,kind,data FROM events WHERE ' + clause + ' ORDER BY id DESC LIMIT 101', args).fetchall()
                    result['events'] = [dict(id=r[0], at=iso(r[1]), target=r[2], kind=r[3], **json.loads(r[4])) for r in rows[:100]]
                    if len(rows) > 100: result['next_before'] = rows[99][0]
                    bucket = max(60, hours * 3600 / 720)
                    result['trend_step_seconds'] = bucket
                    samples = db.execute('SELECT at,data FROM samples WHERE id IN (SELECT MAX(id) FROM samples WHERE at >= ? GROUP BY CAST(at / ? AS INT)) ORDER BY at', (since, bucket)).fetchall()
                    result['samples'] = [json.loads(r[1]) for r in samples]
                    result['counts'] = dict(db.execute('SELECT target,COUNT(*) FROM events WHERE at >= ? GROUP BY target', (since,)).fetchall())
                    first = db.execute('SELECT MIN(at) FROM events').fetchone()[0]
                    result['started_at'] = iso(first) if first else None
            except (OSError, sqlite3.Error):
                result.update(recording=False, error='A hálózati előzmények nem olvashatók.')
            return result
