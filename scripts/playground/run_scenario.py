"""Finite real-MQTT exercise; run only inside the reviewed target netnone namespace."""
import collections
import hashlib
import json
import os
from pathlib import Path
import socket
import time
import uuid

import paho.mqtt.client as mqtt

from model import SCHEMA, Simulator, decode, encoded, namespace, replay_envelope


class Journal:
    def __init__(self, path):
        self.stream = path.open('xb')
        os.chmod(path, 0o600)
        self.digest = '0' * 64
        self.count = 0

    def add(self, kind, value):
        row = dict(sequence=self.count + 1, previous_sha256=self.digest, kind=kind, value=value)
        self.digest = hashlib.sha256(encoded(row)).hexdigest()
        self.stream.write(encoded(dict(row, sha256=self.digest)) + b'\n')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.count += 1

    def close(self):
        self.stream.close()


def boundary():
    assert [r.split(':', 1)[0].strip() for r in Path('/proc/net/dev').read_text().splitlines()[2:]] == ['lo']
    assert len(Path('/proc/net/route').read_text().splitlines()) == 1
    import errno
    denied = 0
    for host, port in (('192.168.1.133', 80), ('192.168.1.133', 1883),
                       ('192.168.1.72', 7000), ('192.168.1.159', 18080)):
        with socket.socket() as sock:
            sock.settimeout(1)
            assert sock.connect_ex((host, port)) == errno.ENETUNREACH
            denied += 1
    return denied


def run(output, records):
    denied = boundary()
    run_id = output.name
    prefix = namespace(run_id)
    assert output.is_dir() and len(records) <= 32
    journal = Journal(output / 'events.jsonl')
    sim = Simulator(run_id)
    arrivals = collections.defaultdict(list)
    connected = set()
    disconnected = []
    clients = []
    outcomes = []
    def publish(client, suffix, value, *, retained=False):
        assert suffix in ('command', 'result', 'state', 'replay')
        info = client.publish(prefix + '/' + suffix, encoded(value) if value is not None else b'',
                              qos=1, retain=retained)
        assert info.rc == mqtt.MQTT_ERR_SUCCESS
        return info
    def on_connect(client, userdata, flags, reason, properties):
        assert reason == 0
        connected.add(client._client_id)
        if client is controller:
            for suffix in ('result', 'state', 'replay'):
                client.subscribe(prefix + '/' + suffix, qos=1)
        else:
            client.subscribe(prefix + '/command', qos=1)
    def on_disconnect(client, userdata, flags, reason, properties):
        disconnected.append(str(reason))
    def observed(client, userdata, message):
        assert not message.retain
        value = decode(message.payload)
        assert value['run_id'] == run_id and value['simulated'] is True
        assert value['physical_execution'] is False and value['control_eligible'] is False
        suffix = message.topic.rsplit('/', 1)[1]
        arrivals[suffix].append(value)
        journal.add('observed_' + suffix, value)
    def execute(client, userdata, message):
        result, states = sim.handle(message.topic, message.payload, retained=message.retain, now=time.time())
        journal.add('executor_outcome', result)
        outcomes.append(result)
        for state in states:
            publish(client, 'state', state)
        if not result['ack_suppressed']:
            publish(client, 'result', result)
    def pump(until, timeout=6):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for client in clients:
                assert client.loop(timeout=.02) == mqtt.MQTT_ERR_SUCCESS
            assert not disconnected, 'No reconnect/replay permitted'
            if until():
                return
        raise TimeoutError('Scenario condition not reached')
    def make_client(role, callback):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                             client_id='hc-lab-' + role + '-' + run_id,
                             clean_session=True, reconnect_on_failure=False)
        client.max_queued_messages_set(32)
        client.max_inflight_messages_set(8)
        client.on_connect = on_connect
        client.on_disconnect = on_disconnect
        client.on_message = callback
        client.connect('127.0.0.1', 1883, keepalive=20)
        clients.append(client)
        return client
    controller = make_client('controller', observed)
    executor = None
    try:
        journal.add('run_started', dict(run_id=run_id, origin='synthetic+backup-replay',
                                       physical_execution=False, control_eligible=False))
        pump(lambda: len(connected) == 1)
        def command(device='sim-relay', action=None, fault='ok', **changes):
            value = dict(schema=SCHEMA, run_id=run_id, request_id=uuid.uuid4().hex,
                         origin='synthetic', device=device,
                         action=action if action is not None else {'value': True},
                         issued_at=time.time(), ttl_seconds=20, simulate=fault)
            value.update(changes)
            return value
        # A fresh subscriber must reject an actual broker-retained command.
        seed = command()
        sent = publish(controller, 'command', seed, retained=True)
        pump(sent.is_published)
        executor = make_client('executor', execute)
        pump(lambda: len(arrivals['result']) == 1)
        assert arrivals['result'][-1]['code'] == 'retained' and sim.applied == 0
        cleared = publish(controller, 'command', None, retained=True)
        pump(cleared.is_published)
        # Clearing a retained topic delivers an empty live message to subscribers.
        pump(lambda: len(outcomes) == 2 and len(arrivals['result']) == 2)
        before = len(outcomes)
        cases = []
        def exercise(name, value, *, ok, applied, duplicate=False, reply=True):
            count, state_count, result_count = len(outcomes), len(arrivals['state']), len(arrivals['result'])
            journal.add('controller_command', dict(case=name, payload=value))
            publish(controller, 'command', value)
            pump(lambda: len(outcomes) == count + 1 and
                 len(arrivals['state']) == state_count + int(applied) and
                 len(arrivals['result']) == result_count + int(reply))
            result = outcomes[-1]
            assert result['ok'] is ok and result['applied'] is applied and result['duplicate'] is duplicate
            assert result['ack_suppressed'] is (not reply)
            cases.append(dict(name=name, passed=True, applied=applied, reply_received=reply))
        first = command()
        exercise('relay_on', first, ok=True, applied=True)
        exercise('duplicate', first, ok=True, applied=False, duplicate=True)
        conflict = dict(first, action={'value': False})
        exercise('request_id_conflict', conflict, ok=False, applied=False)
        exercise('relay_off', command(action={'value': False}), ok=True, applied=True)
        exercise('climate_setpoint', command('sim-climate', {'power': True, 'setpoint_c': 23}), ok=True, applied=True)
        exercise('device_reject', command(fault='reject'), ok=False, applied=False)
        exercise('device_offline', command(fault='offline'), ok=False, applied=False)
        exercise('expired_command', command(issued_at=time.time() - 60), ok=False, applied=False)
        exercise('future_command', command(issued_at=time.time() + 60), ok=False, applied=False)
        exercise('historical_command', command(origin='backup-replay'), ok=False, applied=False)
        lost = command(fault='ack_lost')
        exercise('ack_lost', lost, ok=True, applied=True, reply=False)
        exercise('ack_lost_retry_no_second_apply', lost, ok=True, applied=False, duplicate=True)
        exercise('final_relay_off', command(action={'value': False}), ok=True, applied=True)
        exercise('final_climate_off', command('sim-climate', {'power': False, 'setpoint_c': 22}), ok=True, applied=True)
        for record in records:
            value = replay_envelope(record, run_id, time.time())
            count = len(arrivals['replay'])
            publish(controller, 'replay', value)
            pump(lambda: len(arrivals['replay']) == count + 1)
            assert arrivals['replay'][-1] == value
        assert sim.applied == 6 and sim.states['sim-relay']['switch'] is False
        assert sim.states['sim-climate']['power'] is False
        assert len(outcomes) == before + len(cases)
        # Check that the retained command really disappeared for a new subscriber.
        retained_messages = []
        probe = make_client('empty-retained-probe', lambda c, u, m: retained_messages.append(m))
        pump(lambda: len(connected) == 3)
        end = time.monotonic() + .5
        pump(lambda: time.monotonic() >= end)
        assert not retained_messages
        report = dict(ok=True, run_id=run_id, cases=cases, retained_command_rejected=True,
                      retained_command_cleared=True, model_applications=sim.applied,
                      final_simulated_devices_off=True, replayed_measurements=len(records),
                      original_measurement_times_preserved=True, historical_control_eligible=False,
                      physical_network_negative_tests=denied, simulator_namespace=prefix,
                      physical_execution=False, app_database_writes=False,
                      existing_household_topics_published=False, reconnect_replay_allowed=False,
                      full_restore_verified=False)
        journal.add('run_completed', report)
        report.update(journal_records=journal.count, journal_tail_sha256=journal.digest)
        with (output / 'result.json').open('x') as stream:
            json.dump(report, stream, sort_keys=True, indent=2)
        os.chmod(output / 'result.json', 0o600)
        return report
    finally:
        # Clear only our own run's retained command even after a partial failure.
        try:
            pending = publish(controller, 'command', None, retained=True)
            deadline = time.monotonic() + 1
            while not pending.is_published() and time.monotonic() < deadline:
                controller.loop(timeout=.02)
        except Exception:
            pass
        for client in reversed(clients):
            client.disconnect()
        journal.close()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--records', type=Path, required=True)
    args = parser.parse_args()
    try:
        records = decode(args.records.read_bytes())
        assert type(records) is list and 0 < len(records) <= 32
        print(json.dumps(run(args.output, records), sort_keys=True))
    except Exception as error:
        # Preserve the private partial journal; never resume automatically.
        import traceback
        print(json.dumps(dict(ok=False, error_type=type(error).__name__,
                              lines=[row.lineno for row in traceback.extract_tb(error.__traceback__)],
                              automatic_replay_allowed=False)))
        raise SystemExit(2)
