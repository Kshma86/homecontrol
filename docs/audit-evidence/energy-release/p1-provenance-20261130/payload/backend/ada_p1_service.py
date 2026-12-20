"""Read-only ADA snapshot and bounded live chart buffer. No database writes."""
from collections import deque
from energy_adapters import SourceBinding, Reception, adapt_ada
from energy_provenance_storage import P1Provenance
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
import time
from mqtt_monitor_service import TopicMonitorState

MAX_BYTES = 128 * 1024
ADA_PREFIX = 'homecontrol/tele/p1/ada-1/'
LIVE_WINDOW_SECONDS = 15 * 60
LIVE_MAX_SAMPLES = 2048
LIVE_KEYS = {'instantaneous_power_import', 'instantaneous_power_export',
             *[f'{prefix}_l{p}' for prefix in ('voltage_phase', 'current_phase', 'power_factor') for p in (1, 2, 3)]}


def field(key, label, unit, obis, group, numeric=True, value_type=None):
    result = dict(key=key, label=label, unit=unit, obis=obis, group=group, numeric=numeric)
    if value_type:
        result['value_type'] = value_type
    return result


# JSON keys/units from GreenHESS's ADA integration; OBIS from E.ON 2024-07-02.
FIELDS = [
    *[field(f'voltage_phase_l{p}', f'L{p} feszültség', 'V', f'{n}.7.0', 'Fázisadatok')
      for p, n in ((1, 32), (2, 52), (3, 72))],
    *[field(f'current_phase_l{p}', f'L{p} áram', 'A', f'{n}.7.0', 'Fázisadatok')
      for p, n in ((1, 31), (2, 51), (3, 71))],
    field('frequency', 'Frekvencia', 'Hz', '14.7.0', 'Fázisadatok'),
    field('active_import_energy_total', 'Vételezett energia', 'kWh', '1.8.0', 'Energia'),
    field('active_export_energy_total', 'Visszatáplált energia', 'kWh', '2.8.0', 'Energia'),
    field('total_active_energy', 'Kombinált hatásos energia', 'kWh', '15.8.0', 'Energia'),
    *[field(f'active_{direction}_energy_tariff_{t}', f'{label} · T{t}', 'kWh', f'{n}.8.{t}', 'Tarifák')
      for direction, label, n in (('import', 'Vételezés', 1), ('export', 'Visszatáplálás', 2)) for t in range(1, 5)],
    field('instantaneous_power_import', 'Vételezési teljesítmény', 'kW', '1.7.0', 'Teljesítmény'),
    field('instantaneous_power_export', 'Visszatáplálási teljesítmény', 'kW', '2.7.0', 'Teljesítmény'),
    field('power_factor', 'Összesített teljesítménytényező', '', '13.7.0', 'Teljesítménytényezők'),
    *[field(f'power_factor_l{p}', f'L{p} teljesítménytényező', '', f'{n}.7.0', 'Teljesítménytényezők')
      for p, n in ((1, 33), (2, 53), (3, 73))],
    field('reactive_import_energy', 'Meddő vételezett energia', 'kvarh', '3.8.0', 'Meddő adatok'),
    field('reactive_export_energy', 'Meddő visszatáplált energia', 'kvarh', '4.8.0', 'Meddő adatok'),
    *[field(f'reactive_energy_{q}', f'Meddő energia · {q.upper()}', 'kvarh', f'{n}.8.0', 'Meddő adatok')
      for q, n in (('qi', 5), ('qii', 6), ('qiii', 7), ('qiv', 8))],
    *[field(f'instantaneous_reactive_power_{q}', f'Meddő teljesítmény · {q.upper()}', 'kvar', f'{n}.7.0', 'Meddő adatok')
      for q, n in (('qi', 5), ('qii', 6), ('qiii', 7), ('qiv', 8))],
    # These are shown only when actually supplied; not guaranteed for SX631/S34U18.
    *[field(f'instantaneous_power_{direction}_l{p}', f'L{p} {label}', 'kW', f'{n}.7.0', 'További kapott adatok')
      for direction, label, values in (('import', 'vételezési teljesítmény', (21, 41, 61)),
                                       ('export', 'visszatáplálási teljesítmény', (22, 42, 62)))
      for p, n in enumerate(values, 1)],
    *[field(f'current_phase_Bl{p}', f'L{p} számított áram (ADA)', 'A', '', 'További kapott adatok')
      for p in (1, 2, 3)],
    field('timestamp', 'Mérő által küldött idő', '', '0-0:1.0.0.255', 'Azonosítás és állapot', False),
    field('meter_serial_number', 'Mérő gyári száma', '', '0-0:96.1.0.255', 'Azonosítás és állapot', False),
    field('current_tariff', 'Aktív tarifa', '', '0-0:96.14.0.255', 'Azonosítás és állapot', False),
    field('circuit_breaker_status', 'Megszakító állapota', '', '96.50.68 / 96.3.10', 'Azonosítás és állapot', False),
    field('cosem_logical_device_name', 'COSEM logikai készüléknév', '', '0-0:42.0.0.255', 'Azonosítás és állapot', False),
    # The gateway does not include the limiter unit; keep it explicitly unspecified.
    field('limiter_threshold', 'Limiter határérték (egység nem jelzett)', '', '0-0:17.0.0.255', 'Kiolvasott korlátok'),
    *[field(f'current_limit_l{p}', f'L{p} áramkorlátozási határérték', 'A', f'{n}.4.0', 'Kiolvasott korlátok')
      for p, n in ((1, 31), (2, 51), (3, 71))],
    field('quarter_hour.from', 'Negyedóra kezdete', '', '', 'ADA negyedórás adatok', False),
    field('quarter_hour.to', 'Negyedóra vége', '', '', 'ADA negyedórás adatok', False),
    field('quarter_hour.elapsed_seconds', 'Eltelt idő a negyedórából', 's', '', 'ADA negyedórás adatok'),
    field('quarter_hour.valid', 'Negyedórás adatok érvényesek', '', '', 'ADA negyedórás adatok', False, 'boolean'),
    field('quarter_hour.invalid_reason', 'Érvénytelenség oka', '', '', 'ADA negyedórás adatok', False),
    *[field(f'quarter_hour.{direction}.{key}', f'{label} · {description}', unit, '', 'ADA negyedórás adatok')
      for direction, label in (('import', 'Vételezés'), ('export', 'Visszatáplálás'))
      for key, description, unit in (('energy_kwh', 'negyedórás energia', 'kWh'),
                                     ('average_power_kw', 'átlagteljesítmény', 'kW'),
                                     ('projected_power_kw', 'előrevetített teljesítmény (ADA)', 'kW'))],
    *[field(f'quarter_hour.{direction}.valid', f'{label} · negyedórás adat érvényes', '', '',
            'ADA negyedórás adatok', False, 'boolean')
      for direction, label in (('import', 'Vételezés'), ('export', 'Visszatáplálás'))],
    field('client_id', 'Adapter azonosítója', '', '', 'Adapteradatok', False),
    field('os_version', 'ADA firmware-verzió', '', '', 'Adapteradatok', False),
    field('local_ip', 'Adapter helyi IP-címe', '', '', 'Adapteradatok', False),
    field('license_valid', 'ADA licenc érvényes', '', '', 'Adapteradatok', False, 'boolean'),
    field('rules_global_enabled', 'ADA szabálymotor engedélyezve', '', '', 'Adapteradatok', False, 'boolean'),
    field('time_hm', 'Adapter által küldött óra/perc', '', '', 'Adapteradatok', False),
    field('current_stock_price', 'Tőzsdei ár (ADA, egység nem jelzett)', '', '', 'Adapteradatok', False),
]

METADATA_KEYS = {'timestamp', 'meter_serial_number', 'current_tariff', 'circuit_breaker_status',
                 'cosem_logical_device_name'}
MEASUREMENT_KEYS = {spec['key'] for spec in FIELDS
                    if spec['group'] != 'Adapteradatok' and '.' not in spec['key'] and spec['key'] not in METADATA_KEYS}


def payload_value(payload, key):
    value = payload
    for part in key.split('.'):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def rows_from_payload(payload, fields=FIELDS):
    if not isinstance(payload, dict):
        raise ValueError('Expected ADA JSON object')
    rows = []
    for spec in fields:
        value = payload_value(payload, spec['key'])
        row = {k: v for k, v in spec.items() if k != 'numeric'}
        row.update(value=None, status='missing')
        if value is not None and value != '':
            if spec.get('value_type') == 'boolean':
                if type(value) is bool:
                    row.update(value='true' if value else 'false', status='received')
                else:
                    row['status'] = 'invalid'
            elif type(value) not in (str, int, float, Decimal) or len(str(value)) > 160:
                row['status'] = 'invalid'
            else:
                text = str(value).strip()
                try:
                    if spec['numeric']:
                        parsed = Decimal(text)
                        if not parsed.is_finite() or len(text) > 48:
                            raise ValueError('Invalid number')
                    row.update(value=text, status='received')
                except (InvalidOperation, ValueError):
                    row['status'] = 'invalid'
        rows.append(row)
    # A credential-only object or error JSON is not a measurement snapshot.
    if not any(row['status'] != 'missing' for row in rows if row['key'] in MEASUREMENT_KEYS):
        raise ValueError('No ADA measurement fields')
    return rows


class AdaP1Service(TopicMonitorState):
    """One adapter namespace, sanitized snapshot and short-lived chart values in RAM."""
    def __init__(self, mqtt_host=None, mqtt_port=None, topic=None, clock=time.time, monotonic=time.monotonic, fields=FIELDS):
        self.fields = fields
        self.topic = os.environ.get('ADA_P1_MQTT_TOPIC', ADA_PREFIX + '#') if topic is None else topic
        self.valid_topic = (self.topic == ADA_PREFIX + '#' or
                            (isinstance(self.topic, str) and self.topic.startswith('homecontrol/tele/p1/')
                             and len(self.topic) <= 200 and not any(c in self.topic for c in '#+\x00\r\n')))
        super().__init__(mqtt_host or os.environ.get('MQTT_HOST', 'mqtt'),
                         int(mqtt_port or os.environ.get('MQTT_PORT', '1884')),
                         client_id='hc-utility-p1', thread_name='utility-p1-mqtt-monitor',
                         subscriptions=lambda: [self.topic] if self.valid_topic else [], max_raw_messages=0)
        self.clock, self.monotonic = clock, monotonic
        self.rows, self.received_at, self.received_mono = [], None, None
        self.sample_generation, self.retained, self.payload_error = None, None, False
        self.sample_topic = None
        self.provenance = None
        self.live_samples = deque(maxlen=LIVE_MAX_SAMPLES)
        self.live_sequence = 0

    def _prune_live(self, now):
        while self.live_samples and self.live_samples[0]['monotonic'] < now - LIVE_WINDOW_SECONDS:
            self.live_samples.popleft()

    def _live_history(self, after, epoch):
        # Called under the same lock as snapshot/message updates, including expiry.
        self._prune_live(self.monotonic())
        oldest = self.live_samples[0]['sequence'] if self.live_samples else self.live_sequence + 1
        reset = (epoch != self.observation_epoch or after is None or
                 after < oldest - 1 or after > self.live_sequence)
        samples = [dict(sequence=item['sequence'], received_at=item['received_at'], values=dict(item['values']), provenance=dict(item['provenance']))
                   for item in self.live_samples if reset or item['sequence'] > after]
        return dict(version=1, epoch=self.observation_epoch, after=self.live_sequence, reset=reset,
                    window_seconds=LIVE_WINDOW_SECONDS, max_samples=LIVE_MAX_SAMPLES, samples=samples)

    def start(self):
        return super().start() if self.valid_topic else None

    def _on_message(self, client, userdata, msg):
        matched = (msg.topic.startswith(ADA_PREFIX) and len(msg.topic) > len(ADA_PREFIX)
                   if self.topic == ADA_PREFIX + '#' else msg.topic == self.topic)
        if not self.valid_topic or not matched or len(msg.topic) > 256:
            return
        try:
            if len(msg.payload) > MAX_BYTES:
                raise ValueError('Oversize sample')
            def unique(pairs):
                result = {}
                for key, value in pairs:
                    if key in result:
                        raise ValueError('Duplicate key')
                    result[key] = value
                return result
            payload = json.loads(msg.payload, parse_float=Decimal, object_pairs_hook=unique)
            # The namespace also carries discovery, ack and status messages.
            # Only a document containing actual supported meter fields is a sample.
            if not isinstance(payload, dict) or not MEASUREMENT_KEYS.intersection(payload):
                return
            rows = rows_from_payload(payload, self.fields)
            received_at = getattr(msg, '_hc_p1_received_at', None)
            if received_at is None:
                received_at = self.clock()
            provenance = getattr(msg, '_hc_p1_provenance', None)
            if provenance is None:
                binding = SourceBinding('ada-1','ada-1','p1-ada-1',msg.topic,'unconfigured','live-unconfigured-v1')
                reception = Reception(msg.topic, datetime.fromtimestamp(received_at,timezone.utc),
                                      'p1-live-unverified-publisher', retained=bool(msg.retain))
                provenance = P1Provenance(adapt_ada(msg.payload,binding=binding,reception=reception)).record()
        except (ValueError, UnicodeError, RecursionError, TypeError):
            with self.lock:
                if msg.topic == self.sample_topic:
                    self.payload_error = True
            return
        with self.lock:
            # Do not let an old retained delivery replace a live sample in this connection.
            if msg.retain and self.retained is False and self.sample_generation == self.connection_generation:
                return
            self.rows, self.received_at, self.received_mono = rows, received_at, self.monotonic()
            self.sample_generation, self.retained = self.connection_generation, bool(msg.retain)
            self.sample_topic = msg.topic
            self.provenance = dict(provenance)
            self.payload_error = False
            if not self.retained:
                self._prune_live(self.received_mono)
                self.live_sequence += 1
                self.live_samples.append(dict(sequence=self.live_sequence, monotonic=self.received_mono,
                    received_at=datetime.fromtimestamp(self.received_at, timezone.utc).isoformat(),
                    provenance=dict(self.provenance), values={row['key']: row['value'] if row['status'] == 'received' else None
                            for row in rows if row['key'] in LIVE_KEYS}))

    def snapshot(self, *, after=None, epoch=None):
        with self.lock:
            age = max(0, self.monotonic() - self.received_mono) if self.received_mono is not None else None
            status = ('unconfigured' if not self.topic else 'invalid_config' if not self.valid_topic else
                      'unavailable' if not self.connected or self.payload_error else
                      'waiting' if not self.rows else
                      'retained' if self.retained or self.sample_generation != self.connection_generation else
                      'stale' if age is not None and age > 40 else 'received')
            error = 'Hibás P1-adat érkezett; az utolsó értékeket mutatjuk.' if self.payload_error else ''
            return dict(status=status, provenance=dict(self.provenance) if self.provenance else None, rows=[dict(row) for row in self.rows],
                        received_at=datetime.fromtimestamp(self.received_at, timezone.utc).isoformat() if self.received_at is not None else None,
                        receipt_age_sec=age, error=error, source_freshness='unverified',
                        meter_model='Sanxing SX631/S34U18', transport='mqtt',
                        mqtt_connected=self.connected, retained=self.retained,
                        topic=self.sample_topic,
                        subscription=self.topic if self.valid_topic else None,
                        live_history=self._live_history(after, epoch))


def register_ada_p1_routes(app, service):
    from flask import jsonify, request

    @app.get('/api/utility/p1')
    def utility_p1_snapshot():
        after, epoch = request.args.get('after'), request.args.get('epoch')
        if ((after is not None and (not after.isascii() or not after.isdigit() or len(after) > 16 or int(after) > 9007199254740991)) or
                (epoch is not None and (len(epoch) != 32 or any(c not in '0123456789abcdef' for c in epoch)))):
            response = jsonify(error='Érvénytelen élőgrafikon-kurzor.')
            response.status_code = 400
        else:
            response = jsonify(service.snapshot(after=int(after) if after is not None else None, epoch=epoch))
        response.headers['Cache-Control'] = 'no-store'
        return response
