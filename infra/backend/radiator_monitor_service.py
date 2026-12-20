"""Read-only radiator decisions. This service has no device command dependency."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import threading
import time
from radiator_binding import load as load_binding, monitor_matches


MAX_SAMPLE_AGE = 7200  # Battery thermostat; measurements are not continuous telemetry.


def epoch(value):
    try:
        result = value.timestamp() if hasattr(value, 'timestamp') else float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def trusted(sample, now, max_age=None):
    stamp = epoch(sample.get('ts'))
    meta = sample.get('meta') or {}
    return (stamp is not None and 0 <= now-stamp and (max_age is None or now-stamp <= max_age)
            and isinstance(meta, dict) and meta.get('retained') is False)


def build_decision(values, window_sample, *, thermostat_online, window_online, target=20, now=None):
    now = time.time() if now is None else now
    actual = {key: row.get('value') for key, row in values.items()}
    choice = lambda value, allowed: isinstance(value, str) and value in allowed
    contact = window_sample.get('value')
    window_known = type(contact) is bool and window_online is True and trusted(window_sample, now)
    window_state = ('closed' if contact else 'open') if window_known else 'unknown'
    required = ('local_temperature', 'occupied_heating_setpoint', 'system_mode', 'running_state', 'fault_status')
    thermostat_ready = thermostat_online is True and all(trusted(values.get(k, {}), now, MAX_SAMPLE_AGE) for k in required)
    numeric = lambda v: type(v) in (int, float) and math.isfinite(v)
    thermostat_ready = bool(thermostat_ready and numeric(actual.get('local_temperature'))
        and -40 <= actual['local_temperature'] <= 85 and numeric(actual.get('occupied_heating_setpoint'))
        and 5 <= actual['occupied_heating_setpoint'] <= 30 and choice(actual.get('system_mode'), {'off', 'auto', 'heat'})
        and choice(actual.get('running_state'), {'idle', 'heat'}) and actual.get('fault_status') == 'none')
    if window_state == 'open':
        state, reason, desired_mode, desired_target = 'window_blocked', 'A kiválasztott ablak nyitva: a HC szüneteltetné a fűtést.', 'off', None
    elif window_state == 'unknown':
        state, reason, desired_mode, desired_target = 'unknown', 'A kiválasztott ablak állapota nem igazolt; nincs visszaengedési javaslat.', None, None
    elif not thermostat_ready:
        state, reason, desired_mode, desired_target = 'unknown', 'A termosztát állapota hiányos, régi, hibás vagy nem igazolt.', None, None
    else:
        state, reason, desired_mode, desired_target = 'normal', 'Az ablak zárva: a HC 20 °C-os szabályozást engedne.', 'heat', target
    warnings = []
    def warn(code, message):
        warnings.append({'code': code, 'message': message})
    if not thermostat_ready:
        warn('thermostat_unconfirmed', 'A termosztát adataiból még nem igazolható az aktuális működés.')
    if window_state == 'unknown':
        warn('window_unconfirmed', 'Nincs igazolt ablakállapot vagy rádiójelenlét.')
    if actual.get('system_mode') == 'auto':
        warn('weekly_schedule', 'Auto mód: a készülék heti programja módosíthatja a célhőmérsékletet.')
    if choice(actual.get('temporary_mode_mode'), {'boost', 'timer'}):
        warn('temporary_override', 'Aktív Boost vagy időzített hőmérséklet-felülbírálás.')
    if actual.get('remote_temperature_linkage') == 'ON':
        warn('remote_setpoint', 'Külső termosztát célhőmérsékletének követése aktív.')
    elif not choice(actual.get('remote_temperature_linkage'), {'ON', 'OFF'}):
        warn('remote_setpoint_unknown', 'A külső célhőmérséklet-követés állapota nem érkezett meg.')
    if actual.get('fault_status') not in (None, 'none'):
        warn('device_fault', 'A termosztát hibát jelez: '+str(actual['fault_status']))
    if actual.get('motor_travel_calibration_status') not in (None, 'success'):
        warn('calibration', 'A szelep kalibrációja nem sikeres.')
    if numeric(actual.get('battery')) and actual['battery'] <= 20:
        warn('low_battery', 'Alacsony elemszint; ellenőrizd a készülék elemét.')
    if state == 'normal' and actual.get('occupied_heating_setpoint') != target:
        warn('target_differs', 'A készülék célhőmérséklete eltér a HC tervezett 20 °C-os értékétől.')
    if state == 'window_blocked' and thermostat_ready and actual.get('running_state') == 'heat':
        warn('heating_with_window_open', 'Nyitott ablak mellett a készülék fűtési állapotot jelent; a HC most csak figyel.')
    return {'state': state, 'reason': reason, 'window_state': window_state,
            'thermostat_ready': thermostat_ready, 'desired_mode': desired_mode,
            'desired_target_temperature': desired_target, 'warnings': warnings,
            'command_sent': False, 'monitor_only': True}


class RadiatorMonitorService:
    def __init__(self, fetch_all, fetch_one, execute_one, radio_status, *, binding_config=None):
        self.fetch_all, self.fetch_one, self.execute_one = fetch_all, fetch_one, execute_one
        self.radio_status = radio_status
        self.binding_config = load_binding() if binding_config is None else deepcopy(binding_config)
        self._lock = threading.Lock()
        self._tick_lock = threading.Lock()
        self._checked_at = None
        self._history_at = None
        self._signature = None
        self._snapshot = {'ok': True, 'monitor_only': True, 'command_sent': False, 'registered': False,
                          'message': 'A monitor az első ellenőrzésre vár.', 'events': [], 'history': []}

    @staticmethod
    def sample(row):
        return {'value': next((row.get(k) for k in ('v_bool', 'v_num', 'v_text', 'v_json') if row.get(k) is not None), None),
                'ts': row.get('ts'), 'meta': row.get('meta')}

    def tick(self):
        if not self._tick_lock.acquire(blocking=False):
            return
        try:
            self._tick()
        except Exception as exc:
            with self._lock:
                self._snapshot.update(ok=False, error=str(exc))
            raise
        finally:
            self._tick_lock.release()

    def _tick(self):
        schema = self.fetch_one("select to_regclass('hc.radiator_monitor') as relation") if self.binding_config else None
        config = self.fetch_one('''select r.*,e.name,e.topic_base,d.ext_id,d.model,
            d.platform,w.name as window_name,wd.ext_id as window_ext_id,
            w.topic_base as window_topic_base,wd.platform as window_platform
            from hc.radiator_monitor r join hc.entity e on e.id=r.thermostat_entity_id
            join hc.device d on d.id=e.device_id join hc.entity w on w.id=r.window_entity_id
            join hc.device wd on wd.id=w.device_id
            where r.id=1 and e.is_active=true and d.is_active=true and w.is_active=true and wd.is_active=true''') if schema and schema.get('relation') else None
        if not self.binding_config or not monitor_matches(config, self.binding_config):
            with self._lock:
                self._snapshot = {'ok': True, 'monitor_only': True, 'command_sent': False, 'registered': False,
                                  'message': 'A radiátormonitor regisztrációja még nem történt meg.',
                                  'events': [], 'history': []}
                self._checked_at = time.monotonic()
                self._signature = self._history_at = None
            return
        rows = self.fetch_all('select key,ts,v_bool,v_num,v_text,v_json,meta from hc.entity_state where entity_id=%s', (config['thermostat_entity_id'],))
        values = {r['key']: self.sample(r) for r in rows}
        window = self.fetch_one("select ts,v_bool,meta from hc.entity_state where entity_id=%s and key='contact'", (config['window_entity_id'],))
        window = self.sample(window or {})
        radio, window_radio = self.radio_status(config['ext_id']), self.radio_status(config['window_ext_id'])
        decision = build_decision(values, window, thermostat_online=radio.get('radio_online'),
                                  window_online=window_radio.get('radio_online'), target=float(config['target_temperature']))
        summary = {'state': decision['state'], 'window_state': decision['window_state'],
                   'desired_mode': decision['desired_mode'], 'desired_target_temperature': decision['desired_target_temperature'],
                   'warnings': [w['code'] for w in decision['warnings']], 'reason': decision['reason'],
                   'actual_mode': values.get('system_mode', {}).get('value'),
                   'actual_target': values.get('occupied_heating_setpoint', {}).get('value'),
                   'actual_running_state': values.get('running_state', {}).get('value'), 'command_sent': False}
        signature = json.dumps(summary, sort_keys=True, ensure_ascii=False)
        if self._signature is None:
            previous = self.fetch_one('select payload from hc.radiator_monitor_event where monitor_id=1 order by id desc limit 1')
            self._signature = json.dumps(previous['payload'], sort_keys=True, ensure_ascii=False) if previous else None
        changed = signature != self._signature
        if changed:
            self.execute_one('''insert into hc.radiator_monitor_event(monitor_id,state,payload)
                values(1,%s,%s::jsonb) returning id''', (decision['state'], json.dumps(summary, ensure_ascii=False)))
            self._signature = signature
        with self._lock:
            history, events = self._snapshot['history'], self._snapshot['events']
        now = time.monotonic()
        if changed or self._history_at is None or now-self._history_at >= 60:
            events = self.fetch_all('select id,ts,state,payload from hc.radiator_monitor_event where monitor_id=1 order by id desc limit 30')
            history = self.fetch_all('''select to_timestamp(floor(extract(epoch from ts)/300)*300) as ts,
                avg(v_num) filter(where key='local_temperature') as temperature,
                avg(v_num) filter(where key='occupied_heating_setpoint') as setpoint
                from hc.measurement where entity_id=%s and ts>=now()-interval '24 hours'
                and key in ('local_temperature','occupied_heating_setpoint') and meta->>'retained'='false'
                group by floor(extract(epoch from ts)/300) order by 1''', (config['thermostat_entity_id'],))
            self._history_at = now
        snapshot = {'ok': True, 'registered': True, 'monitor_only': True, 'command_sent': False,
                    'checked_at': datetime.now(timezone.utc), 'target_temperature': float(config['target_temperature']),
                    'thermostat': {k: config.get(k) for k in ('name', 'topic_base', 'ext_id', 'model')},
                    'radio': radio, 'window': {'name': config['window_name'], 'ext_id': config['window_ext_id'], **window, **window_radio},
                    'values': values, 'decision': decision, 'events': events, 'history': history,
                    'sample_max_age_seconds': MAX_SAMPLE_AGE}
        with self._lock:
            self._snapshot, self._checked_at = snapshot, time.monotonic()

    def state_payload(self):
        with self._lock:
            result, checked = deepcopy(self._snapshot), self._checked_at
        age = None if checked is None else max(0, time.monotonic()-checked)
        result.update(check_age_seconds=age, stale=age is None or age > 30)
        if result['stale'] or result.get('ok') is False:
            result['ok'] = False
            if 'decision' in result:
                result['decision'].update(state='unknown', reason='A HC ellenőrzése elavult vagy sikertelen.',
                                          desired_mode=None, desired_target_temperature=None)
        return result
