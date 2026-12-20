"""Explicit user commands; independent of the non-actuating radiator monitor."""
from copy import deepcopy
import json
import math
import threading
import time
from uuid import UUID

from radiator_monitor_service import RadiatorMonitorService, epoch, trusted
from radiator_binding import load as load_binding, monitor_matches


class ManualCommandError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def command_payload(body):
    if not isinstance(body, dict) or set(body) - {'request_id', 'system_mode', 'occupied_heating_setpoint'}:
        raise ManualCommandError('Csak az üzemmód és a célhőmérséklet állítható.')
    try:
        request_id = str(UUID(str(body.get('request_id'))))
    except (ValueError, TypeError, AttributeError):
        raise ManualCommandError('Érvényes parancsazonosító szükséges.') from None
    mode = body.get('system_mode')
    if not isinstance(mode, str) or mode not in {'off', 'auto', 'heat'}:
        raise ManualCommandError('Ismeretlen üzemmód.')
    payload = {'temporary_mode_mode': 'disabled', 'system_mode': mode}
    if mode == 'off' and 'occupied_heating_setpoint' in body:
        raise ManualCommandError('OFF módhoz nem adható célhőmérséklet.')
    target = body.get('occupied_heating_setpoint')
    if mode == 'heat' or 'occupied_heating_setpoint' in body:
        if (type(target) not in (int, float) or not math.isfinite(target)
                or not 5 <= target <= 30 or target * 2 != round(target * 2)):
            raise ManualCommandError('A célhőmérséklet 5–30 °C lehet, félfokos lépésekben.')
        payload['occupied_heating_setpoint'] = target
    return request_id, payload


def readback_matches(command, values, now):
    """Subsequent non-retained reports agree; this does not prove valve movement."""
    created = epoch(command.get('created_at'))
    return created is not None and all(
        trusted(values.get(key, {}), now, 120)
        and epoch(values[key]['ts']) > created
        and type(values[key].get('value')) is not bool
        and values[key].get('value') == value
        for key, value in command['payload'].items())


class RadiatorManualService:
    def __init__(self, fetch_all, fetch_one, execute_one, publish_mqtt, *, binding_config=None):
        self.fetch_all, self.fetch_one, self.execute_one = fetch_all, fetch_one, execute_one
        self.publish_mqtt = publish_mqtt
        self.binding_config = load_binding() if binding_config is None else deepcopy(binding_config)
        self._operation_lock = threading.Lock()
        self._snapshot_lock = threading.Lock()
        self._snapshot = {'available': False, 'commands': []}
        self._checked = None

    def binding(self):
        if not self.binding_config or not self.binding_config['manual_control_enabled']:
            raise ManualCommandError('A kézi radiátorvezérlés nincs engedélyezve ehhez a telepítéshez.', 503)
        relation = self.fetch_one("select to_regclass('hc.radiator_manual_command') as relation")
        if not relation or not relation.get('relation'):
            raise ManualCommandError('A kézi vezérlés adatbázis-frissítése még hiányzik.', 503)
        row = self.fetch_one('''select e.id as entity_id,r.thermostat_entity_id,r.window_entity_id,
            r.monitor_only,r.target_temperature,e.topic_base,d.ext_id,d.model,d.platform,
            w.topic_base as window_topic_base,wd.ext_id as window_ext_id,wd.platform as window_platform
            from hc.radiator_monitor r join hc.entity e on e.id=r.thermostat_entity_id
            join hc.device d on d.id=e.device_id
            join hc.entity w on w.id=r.window_entity_id join hc.device wd on wd.id=w.device_id
            where r.id=1 and e.is_active and d.is_active and w.is_active and wd.is_active
              and d.platform='zigbee' and wd.platform='zigbee' ''')
        if not monitor_matches(row, self.binding_config):
            raise ManualCommandError('A regisztrált termosztát azonosítása sikertelen.', 503)
        return row

    def _cache(self):
        rows = self.fetch_all('select * from hc.radiator_manual_command order by created_at desc,id desc limit 20')
        with self._snapshot_lock:
            self._snapshot = {'available': True, 'commands': rows}
            self._checked = time.monotonic()

    def submit(self, body):
        request_id, payload = command_payload(body)
        with self._operation_lock:
            binding = self.binding()
            # A durable claim precedes publishing. Repeating an ID never publishes again,
            # including a process crash between MQTT delivery and the receipt update.
            command = self.execute_one('''insert into hc.radiator_manual_command
                (id,monitor_id,entity_id,topic,payload) values(%s::uuid,1,%s,%s,%s::jsonb)
                on conflict(id) do nothing returning *''',
                (request_id, binding['entity_id'], binding['topic_base']+'/set', json.dumps(payload)))
            if not command:
                command = self.fetch_one('select * from hc.radiator_manual_command where id=%s::uuid', (request_id,))
                if (not command or command['payload'] != payload or command['entity_id'] != binding['entity_id']):
                    raise ManualCommandError('Ez a parancsazonosító már más kéréshez tartozik.', 409)
                return command
            self.execute_one('''update hc.radiator_manual_command set status='superseded'
                where id<>%s::uuid and status in ('pending','published','unconfirmed') returning id''', (request_id,))
            try:
                accepted, _detail = self.publish_mqtt(command['topic'], json.dumps(payload), qos=1, retain=False)
            except Exception:
                accepted = False
            # False/exception can mean ambiguous delivery. Never retry automatically.
            command = self.execute_one('''update hc.radiator_manual_command
                set status=%s,publish_ok=%s,published_at=clock_timestamp() where id=%s::uuid returning *''',
                ('published' if accepted else 'unconfirmed', bool(accepted), request_id))
            self._cache()
            return command

    def tick(self):
        if not self._operation_lock.acquire(blocking=False):
            return
        try:
            if not self.binding_config or not self.binding_config['manual_control_enabled']:
                with self._snapshot_lock:
                    self._snapshot = {'available': False, 'commands': []}
                    self._checked = time.monotonic()
                return
            binding = self.binding()
            command = self.fetch_one('select * from hc.radiator_manual_command order by created_at desc,id desc limit 1')
            if command and command['entity_id'] == binding['entity_id'] and command['status'] in {'pending', 'published', 'unconfirmed'}:
                rows = self.fetch_all('select key,ts,v_bool,v_num,v_text,v_json,meta from hc.entity_state where entity_id=%s', (binding['entity_id'],))
                values = {r['key']: RadiatorMonitorService.sample(r) for r in rows}
                now = time.time()
                if readback_matches(command, values, now):
                    self.execute_one('''update hc.radiator_manual_command set status='observed',observed_at=clock_timestamp()
                        where id=%s::uuid returning id''', (str(command['id']),))
                elif now - epoch(command['created_at']) > 120 and command['status'] != 'unconfirmed':
                    self.execute_one("update hc.radiator_manual_command set status='unconfirmed' where id=%s::uuid returning id", (str(command['id']),))
            self._cache()
        except Exception:
            with self._snapshot_lock:
                self._snapshot['available'] = False
            raise
        finally:
            self._operation_lock.release()

    def state_payload(self):
        with self._snapshot_lock:
            result, checked = deepcopy(self._snapshot), self._checked
        result['stale'] = checked is None or time.monotonic()-checked > 30
        result['available'] = result['available'] and not result['stale']
        return result
