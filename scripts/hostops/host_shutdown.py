"""One-shot host poweroff through logind; no shell or in-process timer."""
from datetime import datetime, timezone
import json
import threading
import time
from zoneinfo import ZoneInfo

BUS = ['/usr/bin/busctl', '--system', '--json=short', '--timeout=5']
DESTINATION = ['org.freedesktop.login1', '/org/freedesktop/login1',
               'org.freedesktop.login1.Manager']
ZONE = ZoneInfo('Europe/Budapest')


class ShutdownConflict(ValueError):
    pass


class ShutdownCapabilities:
    def __init__(self, run=None, clock=time.time):
        if run is None:
            from executor import bounded_command
            run = bounded_command
        self.run = run
        self.clock = clock
        self.lock = threading.Lock()

    def _command(self, verb, *args):
        return self.run([*BUS, verb, *DESTINATION, *args], timeout=7, limit=65536)

    def _status(self):
        result = json.loads(self._command('get-property', 'ScheduledShutdown'))
        if (result.get('type') != '(st)' or not isinstance(result.get('data'), list)
                or len(result['data']) != 2):
            raise RuntimeError('A gép leállítási állapota nem olvasható.')
        mode, usec = result['data']
        if not isinstance(mode, str) or type(usec) is not int or usec < 0:
            raise RuntimeError('Érvénytelen leállítási állapot.')
        active = bool(mode and usec)
        at = datetime.fromtimestamp(usec / 1_000_000, timezone.utc) if active else None
        return dict(active=active, mode=mode if active else None,
                    scheduled_at=at.isoformat() if at else None,
                    local_at=at.astimezone(ZONE).strftime('%Y-%m-%dT%H:%M') if at else None,
                    schedule_id=f'{mode}:{usec}' if active else None,
                    can_cancel=active and mode == 'poweroff', timezone='Europe/Budapest',
                    server_now=datetime.fromtimestamp(self.clock(), timezone.utc).isoformat())

    def _timestamp(self, value):
        if not isinstance(value, str) or len(value) != 16:
            raise ValueError('Adj meg egy dátumot és időt (Europe/Budapest).')
        try:
            local = datetime.strptime(value, '%Y-%m-%dT%H:%M')
        except ValueError:
            raise ValueError('Érvénytelen dátum vagy idő.') from None
        first = local.replace(tzinfo=ZONE, fold=0)
        second = local.replace(tzinfo=ZONE, fold=1)
        if (first.utcoffset() != second.utcoffset()
                or first.astimezone(timezone.utc).astimezone(ZONE).replace(tzinfo=None) != local):
            raise ValueError('Az óraátállítás miatt ez az időpont nem egyértelmű. Válassz másikat.')
        seconds = int(first.timestamp())
        if not 120 <= seconds - self.clock() <= 30 * 86400:
            raise ValueError('Az időpont legalább 2 perccel későbbi, legfeljebb 30 nappal későbbi legyen.')
        return seconds * 1_000_000

    def dispatch(self, args):
        action = args.get('action')
        schemas = {'status': {'action'}, 'schedule': {'action', 'local_at', 'confirm'},
                   'cancel': {'action', 'schedule_id', 'confirm'}}
        if not isinstance(action, str) or action not in schemas or set(args) != schemas[action]:
            raise ValueError('Érvénytelen leállítási kérés.')
        with self.lock:
            if action == 'status':
                return self._status()
            if action == 'schedule':
                if args['confirm'] != 'POWER_OFF_HC':
                    raise ValueError('A teljes HC gép kikapcsolását meg kell erősíteni.')
                usec = self._timestamp(args['local_at'])
                if self._status()['active']:
                    raise ShutdownConflict('Már van aktív rendszerleállítás. Előbb vond vissza.')
                self._command('call', 'ScheduleShutdown', 'st', 'poweroff', str(usec))
                current = self._status()
                if current['schedule_id'] != f'poweroff:{usec}':
                    raise RuntimeError('Az időzítés nem igazolható. Frissítsd az állapotot újrapróbálás előtt.')
                return current
            if args['confirm'] != 'CANCEL_HC_SHUTDOWN':
                raise ValueError('A visszavonást meg kell erősíteni.')
            current = self._status()
            if not current['can_cancel'] or current['schedule_id'] != args['schedule_id']:
                raise ShutdownConflict('Az időzítés megváltozott. Frissítsd az állapotot.')
            self._command('call', 'CancelScheduledShutdown')
            current = self._status()
            if current['active']:
                raise RuntimeError('A visszavonás nem igazolható. Frissítsd az állapotot.')
            return current
