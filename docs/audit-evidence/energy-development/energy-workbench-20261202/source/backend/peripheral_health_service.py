"""Inventory supervision and paced readback; domain workers own corrections."""
from copy import deepcopy
import math
import re
import threading
import time


class PeripheralHealthService:
    poll_seconds = 300
    snapshot_max_age_seconds = 30

    def __init__(self, fetch_all, publish_mqtt, monitor, radio_status):
        self.fetch_all = fetch_all
        self.publish_mqtt = publish_mqtt
        self.monitor = monitor
        self.radio_status = radio_status
        self._lock = threading.Lock()
        self._tick_lock = threading.Lock()
        self._requests = {}
        self._generation = None
        self._checked_at = None
        self._snapshot = {'ok': False, 'devices': [], 'error': 'awaiting initial check'}

    @staticmethod
    def readable_properties(exposes):
        # A composite colour is read as a whole; x/y are not device properties.
        properties = set()
        for feature in exposes or []:
            if not isinstance(feature, dict):
                continue
            prop, access = feature.get('property'), feature.get('access', 0)
            if (isinstance(prop, str) and re.fullmatch(r'[a-zA-Z0-9_]+', prop)
                    and type(access) is int and access & 4
                    and re.fullmatch(r'(state|power|brightness|color|color_xy)(?:_l[0-9]+)?', prop)):
                properties.add(prop)
            elif not prop:
                properties.update(PeripheralHealthService.readable_properties(feature.get('features')))
        return sorted(properties)

    def tick(self):
        if not self._tick_lock.acquire(blocking=False):
            return []
        try:
            return self._tick()
        except Exception as exc:
            with self._lock:
                self._snapshot.update(ok=False, error=str(exc))
            raise
        finally:
            self._tick_lock.release()

    def _tick(self):
        metadata = self.monitor.snapshot()
        generation = metadata.get('connection_generation')
        topics = metadata.get('topics', {})
        current = lambda item: item.get('connection_generation') == generation
        bridge = topics.get('state') or {}
        bridge_value = bridge.get('json')
        online = (metadata.get('mqtt_connected') is True and current(bridge)
                  and (bridge_value == 'online' or isinstance(bridge_value, dict) and bridge_value.get('state') == 'online'))
        inventory = topics.get('devices') or {}
        inventory_ready = online and current(inventory) and isinstance(inventory.get('json'), list)
        definitions = {d.get('ieee_address'): d for d in inventory.get('json', []) if isinstance(d, dict)} if inventory_ready else {}
        if inventory_ready and generation != self._generation:
            self._requests.clear()
            self._generation = generation
        rows = self.fetch_all("""
            select e.id,e.name,e.topic_base,d.ext_id,d.platform,p.status,p.last_seen_ts,
              exists(select 1 from hc.process_sensor_binding b where b.entity_id=e.id
                     and b.process_key='combustion_extractor') as combustion_extractor,
              (select max(s.ts) from hc.entity_state s where s.entity_id=e.id
                 and s.key in ('switch_state','power','power_w','brightness','color')
                 and s.meta->>'retained'='false') as live_state_ts
            from hc.entity e join hc.device d on d.id=e.device_id
            left join hc.entity_presence p on p.entity_id=e.id
            where e.is_active=true and d.is_active=true order by e.id
        """)
        active = {row['id'] for row in rows}
        self._requests = {key: value for key, value in self._requests.items() if key[0] in active}
        now = time.monotonic()
        devices, errors = [], []
        requested = False
        for row in rows:
            device = dict(row)
            if row['platform'] == 'zigbee':
                try:
                    device.update(self.radio_status(row['ext_id']))
                except Exception as exc:
                    device.update(radio_online=None, radio_error=str(exc))
                definition = definitions.get(row['ext_id']) or {}
                properties = self.readable_properties((definition.get('definition') or {}).get('exposes'))
                # Sleeping devices keep their event state. Never wake them by polling.
                can_poll = (definition.get('power_source') in {'Mains (single phase)', 'Mains (3 phase)'}
                            and bool(properties) and isinstance(row.get('topic_base'), str)
                            and re.fullmatch(r'zigbee/[^/+#\x00]+', row['topic_base']) is not None)
                if row.get('combustion_extractor') and 'power' not in properties:
                    # A state GET can republish cached power in Z2M's merged
                    # payload. Do not refresh the guard's power age this way.
                    can_poll = False
                    device['polling_note'] = 'extractor power readback unsupported; awaiting measurement reports'
                device['readable_properties'] = properties if can_poll else []
                if can_poll:
                    key = (row['id'], row['topic_base'], tuple(properties))
                    request = self._requests.get(key)
                    # At most one device per five-second cycle, including failures.
                    if not requested and (request is None or now-request['monotonic'] >= self.poll_seconds):
                        requested = True
                        try:
                            ok, message = self.publish_mqtt(row['topic_base']+'/get', {prop: '' for prop in properties})
                        except Exception as exc:
                            ok, message = False, str(exc)
                        request = self._requests[key] = {'monotonic': now, 'at_epoch': time.time(),
                                                        'published': bool(ok), 'message': str(message)}
                    if request:
                        device['readback'] = {k: v for k, v in request.items() if k != 'monotonic'}
                    stamp = row.get('live_state_ts')
                    stamp = stamp.timestamp() if hasattr(stamp, 'timestamp') else stamp
                    device['state_fresh'] = (type(stamp) in (int, float) and math.isfinite(stamp)
                                             and 0 <= time.time()-stamp <= self.poll_seconds+30)
                device['healthy'] = (online and device.get('radio_online') is True
                                     and (device.get('state_fresh') is True if can_poll else row.get('status') == 'online'))
            else:
                device['healthy'] = row.get('status') == 'online'
            devices.append(device)
        if not inventory_ready:
            errors.append('Zigbee bridge or current inventory unavailable')
        with self._lock:
            self._checked_at = time.monotonic()
            self._snapshot = {'ok': not errors and all(d['healthy'] for d in devices),
                              'checked_at_epoch': time.time(), 'poll_seconds': self.poll_seconds,
                              'bridge_online': online, 'inventory_ready': bool(inventory_ready),
                              'devices': devices, 'error': '; '.join(errors) or None}
        # Peripheral faults are data, not worker failures: do not restart a healthy controller.
        return []

    def state_payload(self):
        with self._lock:
            result = deepcopy(self._snapshot)
            age = None if self._checked_at is None else max(0, time.monotonic()-self._checked_at)
        stale = age is None or age > self.snapshot_max_age_seconds
        result.update(stale=stale, check_age_seconds=age)
        if stale:
            result['ok'] = False
        return result
