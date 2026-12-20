"""Explicit, persisted source selection; never silently falls back to another meter."""
import hashlib
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from ada_p1_service import AdaP1Service, FIELDS
from p1_provenance_contract import packet_provenance
from energy_adapters import Reception
from mqtt_monitor_service import TopicMonitorState
from p1_contract import (SOURCES, TOPIC_SOURCE, ESP_TOPIC, ESP_DIAGNOSTICS,
                         ESP_AVAILABILITY, decode, normalize_esp, esp_fields)


class SourceError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class P1SourceSettings:
    def __init__(self, connection):
        self.connection = connection

    def snapshot(self):
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('select source_id,revision,updated_at from hc.utility_p1_source where singleton')
            row = cur.fetchone()
        if not row or row['source_id'] not in SOURCES:
            raise SourceError('A P1 forrásválasztás még nincs telepítve.', 503)
        return dict(source_id=row['source_id'], revision=row['revision'],
                    updated_at=row['updated_at'].isoformat(), automatic_fallback=False,
                    sources=[dict(id=key, label=item['label']) for key, item in SOURCES.items()])

    def update(self, payload):
        if (not isinstance(payload, dict) or set(payload) != {'source_id', 'revision'} or
                not isinstance(payload['source_id'], str) or payload['source_id'] not in SOURCES or
                type(payload['revision']) is not int or payload['revision'] <= 0):
            raise SourceError('Érvényes P1-forrást és aktuális verziót adj meg.')
        with self.connection() as conn, conn.cursor() as cur:
            # Acquire the row before measuring the switch time: UPDATE's target
            # expressions can otherwise be evaluated before waiting on a reader.
            cur.execute('select revision from hc.utility_p1_source where singleton for update')
            current = cur.fetchone()
            if not current or current['revision'] != payload['revision']:
                raise SourceError('A P1-forrás közben megváltozott. Frissítsd az adatokat.', 409)
            cur.execute('''update hc.utility_p1_source set source_id=%s,revision=revision+1,
                           updated_at=clock_timestamp() where singleton and revision=%s returning revision''',
                        (payload['source_id'], payload['revision']))
            if not cur.fetchone():
                raise SourceError('A P1-forrás közben megváltozott. Frissítsd az adatokat.', 409)
            conn.commit()
        return self.snapshot()


class P1SourceMonitor(TopicMonitorState):
    def __init__(self, host, port, settings):
        self.settings = settings
        self.monitors = {key: AdaP1Service(host, port, topic=value['topic'],
                                                fields=esp_fields(FIELDS) if key == 'esp-p1-1' else FIELDS)
                         for key, value in SOURCES.items()}
        self.availability = None
        self.diagnostics = None
        super().__init__(host, port, client_id='hc-utility-p1', thread_name='utility-p1-mqtt-monitor',
                         subscriptions=lambda: [*TOPIC_SOURCE, ESP_AVAILABILITY, ESP_DIAGNOSTICS],
                         max_raw_messages=0)

    def _on_message(self, client, userdata, msg):
        if msg.topic == ESP_DIAGNOSTICS:
            try:
                payload = decode(msg.payload)
                if payload.get('schema') != 'hc.p1.diag.v1' or payload.get('device_id') != 'esp-p1-1':
                    return
                keys = ('uptime_s', 'frames_ok', 'frames_bad', 'overflows', 'timeouts', 'bytes_rx',
                        'last_good_age_s', 'wifi_rssi_dbm', 'free_heap_bytes', 'mqtt_local_publishes', 'mqtt_local_errors')
                clean = {key: value for key in keys if type(value := payload.get(key)) is int
                         and -200 <= value <= 2**53}
                with self.lock:
                    self.diagnostics = (clean, time.time(), self.connection_generation)
            except (ValueError, TypeError, UnicodeError, RecursionError):
                pass
            return
        if msg.topic == ESP_AVAILABILITY:
            if msg.payload in (b'online', b'offline'):
                with self.lock:
                    self.availability = (msg.payload.decode(), self.connection_generation)
            return
        source = TOPIC_SOURCE.get(msg.topic)
        if source is None:
            return
        with self.lock:
            child = self.monitors[source]
            child.connected, child.connection_generation = self.connected, self.connection_generation
            if msg.topic == ESP_TOPIC:
                try:
                    received_at = child.clock()
                    reception = Reception(msg.topic,datetime.fromtimestamp(received_at,timezone.utc),
                                          'p1-live-unverified-publisher',retained=bool(msg.retain))
                    provenance = packet_provenance(msg.topic,msg.payload,reception.received_at,reception=reception).record()
                    payload = normalize_esp(decode(msg.payload), FIELDS)
                    msg = SimpleNamespace(topic=msg.topic, retain=msg.retain,
                                          payload=json.dumps(payload).encode(),
                                          _hc_p1_provenance=provenance,_hc_p1_received_at=received_at)
                except (ValueError, TypeError, UnicodeError, RecursionError):
                    with child.lock:
                        child.payload_error = True
                    return
            child._on_message(client, userdata, msg)

    def snapshot(self, *, after=None, epoch=None):
        selection = self.settings.snapshot()
        source, revision = selection['source_id'], selection['revision']
        with self.lock:
            child = self.monitors[source]
            child.connected, child.connection_generation = self.connected, self.connection_generation
            selected_epoch = hashlib.sha256(f'{child.observation_epoch}:{revision}'.encode()).hexdigest()[:32]
            result = child.snapshot(after=after, epoch=child.observation_epoch if epoch == selected_epoch else None)
            history = result['live_history']
            history['epoch'] = selected_epoch
            cutoff = datetime.fromisoformat(selection['updated_at'])
            history['samples'] = [sample for sample in history['samples']
                                  if datetime.fromisoformat(sample['received_at']) >= cutoff]
            if result['received_at'] is None or datetime.fromisoformat(result['received_at']) < cutoff:
                result.update(rows=[], received_at=None, receipt_age_sec=None, provenance=None,
                              status='waiting' if self.connected else 'unavailable', error='')
            availability = self.availability
            if source == 'esp-p1-1' and availability and availability[1] == self.connection_generation:
                result['device_availability'] = availability[0]
                if availability[0] == 'offline':
                    result['status'] = 'unavailable'
            if source == 'esp-p1-1' and self.diagnostics and self.diagnostics[2] == self.connection_generation:
                result['device_diagnostics'] = dict(self.diagnostics[0])
                result['diagnostics_receipt_age_sec'] = max(0, time.time() - self.diagnostics[1])
            result.update(source_selection=selection, source_id=source, source_label=SOURCES[source]['label'])
            return result


def register_p1_source_routes(app, settings, monitor):
    from flask import jsonify, request

    def respond(action):
        try:
            response = jsonify(action())
            response.headers['Cache-Control'] = 'no-store'
            return response
        except SourceError as exc:
            return jsonify(error=str(exc)), exc.status
        except Exception:
            return jsonify(error='A P1-forrás most nem érhető el.'), 503

    @app.get('/api/utility/p1')
    def p1_snapshot():
        after, epoch = request.args.get('after'), request.args.get('epoch')
        if ((after is not None and (not after.isascii() or not after.isdigit() or len(after) > 16 or int(after) > 9007199254740991)) or
                (epoch is not None and (len(epoch) != 32 or any(c not in '0123456789abcdef' for c in epoch)))):
            return jsonify(error='Érvénytelen élőgrafikon-kurzor.'), 400
        return respond(lambda: monitor.snapshot(after=int(after) if after is not None else None, epoch=epoch))

    @app.get('/api/utility/p1/source')
    def p1_source():
        return respond(settings.snapshot)

    @app.put('/api/utility/p1/source')
    def p1_source_update():
        return respond(lambda: settings.update(request.get_json(silent=True)))
