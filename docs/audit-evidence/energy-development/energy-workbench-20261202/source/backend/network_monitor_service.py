"""Local TP-Link diagnostic discovery. No router configuration writes; compact local history."""
import copy
import ipaddress
import json
import logging
import math
import os
import re
import socket
import stat
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

import requests

TARGETS = (
    {'id': 'router', 'name': 'Archer BE550', 'ip': '192.168.1.1', 'mac': '7C-F1-7E-B0-F0-06', 'role': 'router'},
    {'id': 'living', 'name': 'Living_room', 'ip': '192.168.1.141', 'mac': 'A8-42-A1-64-0D-60', 'role': 'satellite'},
    {'id': 'green', 'name': 'Green room', 'ip': '192.168.1.24', 'mac': '78-8C-B5-4D-8E-D4', 'role': 'satellite'},
)
CREDENTIAL_PATH = Path('/srv/docker/homecontrol/infra/private/network-monitor/credentials.json')
METHODS = (
    ('firmware', 'get_firmware'), ('status', 'get_status'), ('ipv4', 'get_ipv4_status'),
    ('ipv6', 'get_ipv6_status'), ('mesh_nodes', 'get_mesh_nodes'), ('mesh_clients', 'get_mesh_clients'),
    ('ports', 'get_port_status'), ('dhcp_leases', 'get_ipv4_dhcp_leases'),
    ('extender_leases', 'get_dhcp_leases'), ('backhaul', 'get_repeater_status'),
    ('system_log', 'get_system_log'),
)
SECRET_KEY = re.compile(r'password|passwd|passphrase|pwd|psk|secret|token|sysauth|authorization|cookie|private.?key|^pin$|^stok$|aes.?key|^key$|^sign$', re.I)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def public_data(value, secrets=(), depth=0):
    """Expose diagnostics, including absent fields, without session/credential material."""
    if depth > 16:
        return '[mélységi korlát]'
    if type(value) is float and not math.isfinite(value):
        return None
    if value is None or type(value) in (bool, int, float):
        return value
    if type(value).__module__.startswith('macaddress'):
        return str(value)
    if isinstance(value, Enum):
        return public_data(value.value, secrets, depth + 1)
    if isinstance(value, dict):
        return {str(k).lstrip('_'): '[védett adat]' if SECRET_KEY.search(str(k)) else public_data(v, secrets, depth + 1)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [public_data(v, secrets, depth + 1) for v in value[:1000]]
    if hasattr(value, '__dict__') and not isinstance(value, (ipaddress.IPv4Address, ipaddress.IPv6Address)):
        return public_data(vars(value), secrets, depth + 1)
    text = str(value)
    for secret in secrets:
        if secret:
            text = text.replace(secret, '[védett adat]')
    text = re.sub(r'(?i)(;stok=|sysauth=|password=|token=)[^\s&;"\']+', r'\1[védett adat]', text)
    return text[:20000]


class NetworkMonitorService:
    def __init__(self, p1_snapshot=lambda: {}, credential_path=CREDENTIAL_PATH):
        self.p1_snapshot = p1_snapshot
        self.credential_path = Path(credential_path)
        self.lock = threading.RLock()
        self.busy = False
        self.generation = 0
        self.updated_mono = 0
        self.snapshot = None
        self.auth_blocked = set()
        self.auth_errors = {}
        self.read_retry_after = {}
        self.sessions = {}
        self.protocols = {}
        self.session_renewals = {}
        self.retired_sessions = []
        self.collector = None
        self.stopped = False
        from network_history import NetworkHistory
        self.history = NetworkHistory(self.credential_path.parent / "history.sqlite3")
        self.history_stop = threading.Event()
        self.history_worker = None
        self.logger = logging.Logger('network-diagnostics-silent')
        self.logger.addHandler(logging.NullHandler())
        self.logger.propagate = False

    def credentials(self):
        try:
            path = self.credential_path
            if path.is_symlink():
                raise ValueError('A hozzáférési fájl nem lehet hivatkozás.')
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd) as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 16384:
                    raise ValueError('A hozzáférési fájl jogosultsága hibás.')
                data = json.load(stream)
            if not isinstance(data, dict):
                raise ValueError('Hibás hozzáférési fájl.')
            return data
        except FileNotFoundError:
            return {}

    def save_credentials(self, target_id, data):
        if target_id not in {t['id'] for t in TARGETS}:
            raise ValueError('Ismeretlen hálózati eszköz.')
        if not isinstance(data, dict):
            raise ValueError('Érvénytelen hozzáférés.')
        password = data.get('password')
        username = data.get('username', 'admin')
        if not isinstance(password, str) or not 1 <= len(password) <= 512 or not isinstance(username, str) or not 1 <= len(username) <= 64:
            raise ValueError('Add meg a helyi adminjelszót és felhasználónevet.')
        with self.lock:
            credentials = self.credentials()
            credentials[target_id] = {'username': username, 'password': password}
            self._write_credentials(credentials)
            self._reset_target(target_id)
        return {'ok': True, 'configured': True}

    def remove_credentials(self, target_id):
        if target_id not in {t['id'] for t in TARGETS}:
            raise ValueError('Ismeretlen hálózati eszköz.')
        with self.lock:
            credentials = self.credentials()
            credentials.pop(target_id, None)
            self._write_credentials(credentials)
            self._reset_target(target_id)
        return {'ok': True, 'configured': False}

    def retry(self, target_id):
        if target_id not in {t['id'] for t in TARGETS}:
            raise ValueError('Ismeretlen hálózati eszköz.')
        with self.lock:
            if target_id not in self.credentials():
                raise ValueError('Először add meg a helyi adminjelszót.')
            self._reset_target(target_id)
        return {'ok': True}

    @staticmethod
    def auth_failure(exc):
        message = str(exc).lower()
        if 'user conflict' in message:
            return {'error_code': 'session_conflict', 'error': 'A router egy másik adminmunkamenetet jelez (user conflict). A TP-Link gyári oldalán válaszd a Kijelentkezés / Log out lehetőséget, majd itt a Belépés újrapróbálása gombot. A lap bezárása önmagában nem mindig elég.'}
        if 'exceeded max attempts' in message or 'locked' in message:
            return {'error_code': 'login_locked', 'error': 'A készülék átmenetileg zárolta a belépést. Várd meg a gyári felületen jelzett feloldást, majd próbáld újra.'}
        if 'password' in message and any(word in message for word in ('incorrect', 'invalid', 'wrong')):
            return {'error_code': 'invalid_credentials', 'error': 'A készülék hibás helyi jelszót jelzett. Ellenőrizd és mentsd újra a helyi adminjelszót.'}
        return {'error_code': 'login_failed', 'error': 'A helyi belépés nem sikerült. Ellenőrizd a helyi adminjelszót és a gyári felület munkamenetét. Automatikus jelszópróbálgatás nincs; a mentett hozzáféréssel külön újrapróbálhatsz.'}

    def _write_credentials(self, credentials):
        parent = self.credential_path.parent
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if parent.is_symlink():
            raise ValueError('A hozzáférési könyvtár nem lehet hivatkozás.')
        fd, temporary = tempfile.mkstemp(prefix='.network-', dir=parent)
        try:
            with os.fdopen(fd, 'w') as stream:
                os.fchmod(stream.fileno(), 0o600)
                json.dump(credentials, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.credential_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _reset_target(self, target_id):
        client = self.sessions.pop(target_id, None)
        if client is not None:
            if self.busy:
                self.retired_sessions.append(client)
            else:
                self._logout(client)
        self.auth_blocked.discard(target_id)
        self.auth_errors.pop(target_id, None)
        self.read_retry_after.pop(target_id, None)
        self.generation += 1
        self.updated_mono = 0
        self.snapshot = None  # Do not retain raw responses from a removed session.

    def payload(self):
        with self.lock:
            if not self.stopped and not self.busy and (self.snapshot is None or time.monotonic() - self.updated_mono >= 30):
                self.busy = True
                self.collector = threading.Thread(target=self._collect, args=(self.generation,), daemon=True, name='network-discovery')
                self.collector.start()
            result = copy.deepcopy(self.snapshot) if self.snapshot else {'devices': [], 'observed_at': None}
            configured = self.credentials()
            result.update(ok=True, collecting=self.busy, poll_seconds=30, history_recording=self.history_worker is not None and self.history_worker.is_alive(),
                          targets=[{**t, 'credentials_configured': t['id'] in configured} for t in TARGETS])
        try:
            p1 = self.p1_snapshot()
            result['p1'] = public_data({k: v for k, v in p1.items() if k not in ('rows', 'live_history')})
        except Exception:
            result['p1'] = {'status': 'unavailable', 'error': 'A P1 állapota most nem olvasható.'}
        return result

    def start_history(self):
        with self.lock:
            if self.history_worker is not None or self.stopped:
                return
            self.history_worker = threading.Thread(target=self._history_loop, daemon=True, name='network-history')
            self.history_worker.start()

    def _history_loop(self):
        while not self.history_stop.is_set():
            try:
                payload = self.payload()
                self.history.observe(payload, payload.get('p1') or {})
            except Exception:
                with self.history.lock:
                    self.history.error = 'A háttérben futó hálózati megfigyelés sikertelen.'
            self.history_stop.wait(5)

    def _collect(self, generation):
        try:
            with self.lock:
                credentials = self.credentials()
            with ThreadPoolExecutor(max_workers=3, thread_name_prefix='mesh-read') as pool:
                devices = list(pool.map(lambda t: self.inspect(t, credentials.get(t['id']), generation), TARGETS))
            with self.lock:
                if generation == self.generation:
                    self.snapshot = {'devices': devices, 'observed_at': now_iso()}
                    self.updated_mono = time.monotonic()
        except Exception:
            with self.lock:
                if generation == self.generation:
                    self.snapshot = {'devices': [], 'observed_at': now_iso(), 'error': 'A felderítés megszakadt; frissítsd az oldalt.'}
                    self.updated_mono = time.monotonic()
        finally:
            self._finish_collection()

    @staticmethod
    def _logout(client):
        try:
            client.logout()
        except Exception:
            pass

    def _finish_collection(self):
        while True:
            with self.lock:
                retired, self.retired_sessions = self.retired_sessions, []
                if not retired:
                    self.busy = False
                    return
            for client in retired:
                self._logout(client)

    def close(self):
        self.history_stop.set()
        if self.history_worker is not None and self.history_worker is not threading.current_thread():
            self.history_worker.join(timeout=10)
        with self.lock:
            self.stopped = True
            self.generation += 1
            self.retired_sessions.extend(self.sessions.values())
            self.sessions.clear()
            collector = self.collector
        if collector is not None and collector is not threading.current_thread():
            collector.join(timeout=15)
        if collector is None or not collector.is_alive():
            self._finish_collection()

    @staticmethod
    def read_failure(exc):
        seen = set()
        current = exc
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            response = getattr(current, "response", None)
            status = getattr(response, "status_code", None)
            if type(status) is int and 100 <= status <= 599:
                return {"error_code": "session_expired" if status in (401, 403) else "http_error", "http_status": status}
            if isinstance(current, requests.exceptions.Timeout):
                return {"error_code": "timeout"}
            if isinstance(current, requests.exceptions.ConnectionError):
                return {"error_code": "connection_error"}
            current = current.__cause__ or current.__context__
        return {"error_code": "response_error"}

    def inspect(self, target, credentials=None, generation=0, renewal_attempted=False):
        host = 'http://' + target['ip']
        result = {**target, 'observed_at': now_iso(), 'tcp': {}, 'queries': [], 'raw_reads': []}
        secrets = (credentials['password'],) if credentials else ()
        for port in (80, 443):
            started = time.monotonic()
            try:
                with socket.create_connection((target['ip'], port), timeout=1.5):
                    pass
                result['tcp'][str(port)] = {'reachable': True, 'latency_ms': round((time.monotonic()-started)*1000, 1)}
            except OSError:
                result['tcp'][str(port)] = {'reachable': False}
        if not result['tcp']['80']['reachable']:
            result['state'] = 'unreachable'
            return result
        result['state'] = 'login_required'
        if target['role'] == 'router':
            try:
                response = requests.post(host + '/cgi-bin/luci/;stok=/device_config?form=config',
                    data={'operation': 'read'}, headers={'Referer': host + '/webpages/index.html'}, timeout=3)
                data = response.json()
                result['queries'].append({'id': 'capabilities', 'state': 'ok' if data.get('success') else 'error', 'data': public_data(data, secrets)})
            except Exception:
                result['queries'].append({'id': 'capabilities', 'state': 'error', 'error': 'A nyilvános képességlista nem olvasható.'})
        with self.lock:
            protocol = self.protocols.get(target['id'])
        if protocol is None:
            try:
                from tplinkrouterc6u import TplinkRouterProvider, TplinkRE330Router
                if target['role'] == 'router':
                    protocol = vars(TplinkRouterProvider.discover(host, timeout=3))
                else:
                    supported = TplinkRE330Router(host, '', logger=self.logger, timeout=3).supports()
                    protocol = {'client_name': 'TplinkRE330Router' if supported else None,
                                'confidence': 'high' if supported else 'unknown',
                                'evidence': 'Jelszó nélküli TDDP olvasási próba'}
                if protocol.get('client_name'):
                    with self.lock:
                        self.protocols[target['id']] = protocol
            except Exception:
                protocol = {'confidence': 'unknown'}
        result['protocol'] = protocol
        if not credentials:
            result['queries'].extend({'id': key, 'state': 'login_required'} for key, _ in METHODS)
            return result
        with self.lock:
            if (self.auth_errors.get(target['id'], {}).get('error_code') == 'session_read_failed'
                    and time.monotonic() >= self.read_retry_after.get(target['id'], float('inf'))):
                self.auth_blocked.discard(target['id'])
                self.auth_errors.pop(target['id'], None)
                self.read_retry_after.pop(target['id'], None)
            blocked = target['id'] in self.auth_blocked
            client = self.sessions.get(target['id'])
        if blocked:
            result['state'] = 'auth_error'
            failure = self.auth_errors.get(target['id'], self.auth_failure(Exception()))
            result.update(failure)
            if failure['error_code'] == 'session_read_failed':
                result['state'] = 'read_error'
            return result
        reused_session = client is not None
        if client is None:
            try:
                client = self.connect(target, credentials)
                with self.lock:
                    if generation != self.generation:
                        self.retired_sessions.append(client)
                        return {**result, 'state': 'configuration_changed'}
                    self.sessions[target['id']] = client
            except Exception as exc:
                failure = self.auth_failure(exc)
                with self.lock:
                    if generation == self.generation:
                        self.auth_blocked.add(target['id'])
                        self.auth_errors[target['id']] = failure
                result.update(state='auth_error', **failure)
                return result
        result['client'] = type(client).__name__
        result['state'] = 'authenticated'
        original = client.request
        original_post = getattr(client, '_post_data', None)
        def record_post(*args, **kwargs):
            value = original_post(*args, **kwargs)
            lines = []
            for line in value.splitlines():
                key = line.split(' ', 1)[0]
                lines.append(key + ' [védett adat]' if SECRET_KEY.search(key) else public_data(line, secrets))
            result['raw_reads'].append({'endpoint': 'TDDP ' + str(args[0] if args else kwargs.get('path', 'read')), 'data': lines})
            return value
        if original_post is not None:
            client._post_data = record_post
        def record(*args, **kwargs):
            try:
                value = original(*args, **kwargs)
                if isinstance(value, (dict, list)):
                    result['raw_reads'].append({'endpoint': str(args[0] if args else kwargs.get('path', 'read')), 'data': public_data(value, secrets)})
                return value
            except Exception:
                result['raw_reads'].append({'endpoint': str(args[0] if args else kwargs.get('path', 'read')), 'state': 'error'})
                raise
        client.request = record
        try:
            for key, method in METHODS:
                with self.lock:
                    if generation != self.generation:
                        break
                query = {'id': key}
                try:
                    function = getattr(client, method, None)
                    if key == 'system_log' and target['role'] == 'router':
                        function = lambda: client.request('admin/syslog?form=log', 'operation=load')
                    if function is None:
                        raise NotImplementedError()
                    if key in ('mesh_nodes', 'mesh_clients') and hasattr(client, '_easymesh'):
                        client._easymesh = True
                    start_read = len(result['raw_reads'])
                    query.update(state='ok', data=public_data(function(), secrets))
                    if any(read.get('state') == 'error' for read in result['raw_reads'][start_read:]):
                        query.update(state='partial_error', error='Részleges válasz: legalább egy részlekérdezés sikertelen volt.')
                except (NotImplementedError, AttributeError):
                    query['state'] = 'unsupported'
                except Exception as exc:
                    query.update(self.read_failure(exc))
                    query.update(state='error', error='A lekérdezés sikertelen; az eszköz nem válaszolt, a munkamenet lejárt vagy a firmware nem támogatja ezt a választ.')
                result['queries'].append(query)
        finally:
            client.request = original
            if original_post is not None:
                client._post_data = original_post
        successes = sum(q['state'] in ('ok', 'partial_error') for q in result['queries'] if q['id'] != 'capabilities')
        expired = any(q.get('error_code') == 'session_expired' for q in result['queries'])
        if expired and reused_session and not renewal_attempted:
            with self.lock:
                if generation != self.generation:
                    return {**result, 'state': 'configuration_changed'}
                self.sessions.pop(target['id'], None)
            # This token is rejected. Close its local connection; do not send logout
            # that might affect a newer administrative session on the extender.
            local_session = getattr(client, '_session', None)
            if local_session is not None:
                local_session.close()
            renewed = self.inspect(target, credentials, generation, renewal_attempted=True)
            if renewed.get('state') == 'authenticated':
                with self.lock:
                    self.session_renewals[target['id']] = self.session_renewals.get(target['id'], 0) + 1
                renewed['session_renewal_reason'] = 'http_401_403'
            renewed['session_renewals'] = self.session_renewals.get(target['id'], 0)
            return renewed
        result['session_renewals'] = self.session_renewals.get(target['id'], 0)
        if not successes:
            with self.lock:
                if generation == self.generation:
                    retired = self.sessions.pop(target['id'], None)
                    if retired is not None:
                        self.retired_sessions.append(retired)
                    self.auth_blocked.add(target['id'])
                    self.read_retry_after[target['id']] = time.monotonic() + 60
                    self.auth_errors[target['id']] = {'error_code': 'session_read_failed', 'error': 'A belépés után az adatlekérések sikertelenek voltak. A korábban működő munkamenetet legkorábban 60 mp múlva újranyitjuk. Sikertelen belépésnél az automatikus próbálkozás leáll; kézzel is újrapróbálhatsz.'}
                    result.update(self.auth_errors[target['id']])
            result['state'] = 'read_error'
        return result

    def connect(self, target, credentials):
        from tplinkrouterc6u import TplinkRouterProvider, TplinkRE330Router
        host = 'http://' + target['ip']
        if target['role'] == 'satellite':
            client = TplinkRE330Router(host, credentials['password'], credentials['username'], logger=self.logger, timeout=3)
            session_request = client._session.request
            def bounded_request(*args, **kwargs):
                kwargs.setdefault('timeout', 3)
                return session_request(*args, **kwargs)
            client._session.request = bounded_request
            if not client.supports():
                raise ValueError('Unsupported extender protocol')
        else:
            from tplinkrouterc6u import TplinkRouterSG, TplinkRouterV1_11, TplinkRouter
            detected = TplinkRouterProvider.discover(host, timeout=3)
            cls = {'TplinkRouterSG': TplinkRouterSG, 'TplinkRouterV1_11': TplinkRouterV1_11, 'TplinkRouter': TplinkRouter}.get(detected.client_name)
            if cls is None:
                raise ValueError('Unknown router protocol')
            client = cls(host, credentials['password'], credentials['username'], logger=self.logger, timeout=3)
            client._retry_login_on_403 = False
            # Never force an existing administrator out of the router UI.
            for name in ('_get_login_payload', '_get_login_data'):
                if hasattr(client, name):
                    original = getattr(client, name)
                    setattr(client, name, lambda value, fn=original: fn(value).replace('confirm=true', 'confirm=false'))
        client.authorize()
        return client
