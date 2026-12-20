"""Finite real MQTT disconnect + lost ACK drill; no automatic reconnect or replay."""
import argparse
import collections
import json
from pathlib import Path
import time
import uuid
import sys
sys.path.append(str(Path(__file__).absolute().parent.parent))
import paho.mqtt.client as mqtt
from model import SCHEMA, Simulator, decode, encoded, namespace
from run_scenario import Journal, boundary


def run(output, pause=False):
    denied = boundary()
    run_id = output.name
    prefix = namespace(run_id)
    sim = Simulator(run_id)
    journal = Journal(output / 'events.jsonl')
    outcomes, states, replies = [], [], []
    connected, subscribed = set(), set()
    live = []
    def message(client, _, message):
        value = decode(message.payload)
        assert not message.retain and value['run_id'] == run_id
        if client is executor:
            outcome, changes = sim.handle(message.topic, message.payload, retained=False, now=time.time())
            outcomes.append(outcome); journal.add('outcome', outcome)
            for change in changes:
                client.publish(prefix + '/state', encoded(change), qos=1)
            if not outcome['ack_suppressed']:
                client.publish(prefix + '/result', encoded(outcome), qos=1)
        else:
            assert value['simulated'] is True and value['physical_execution'] is False
            suffix = message.topic.rsplit('/', 1)[1]
            (states if suffix == 'state' else replies).append(value)
            journal.add('observed_' + suffix, value)
    def connect(client, _, flags, reason, properties):
        assert reason == 0
        connected.add(client._client_id)
        client.subscribe([(prefix + '/' + s, 1) for s in (('command',) if client is executor else ('state', 'result'))])
    def subscription(client, _, mid, reasons, properties):
        assert all(not r.is_failure for r in reasons)
        subscribed.add(client._client_id)
    def client(role):
        value = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='hc-fault-' + role + '-' + run_id,
                            clean_session=True, reconnect_on_failure=False)
        value.on_connect, value.on_subscribe, value.on_message = connect, subscription, message
        value.max_queued_messages_set(16); value.max_inflight_messages_set(4)
        value.connect('127.0.0.1', 1883, keepalive=10)
        live.append(value)
        return value
    controller, executor = client('controller'), client('executor')
    def pump(until, timeout=6):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for value in list(live):
                assert value.loop(timeout=.02) == mqtt.MQTT_ERR_SUCCESS
            if until():
                return
        raise TimeoutError('Bounded fault condition not reached')
    def quiet():
        start = time.monotonic()
        pump(lambda: time.monotonic() - start > .35)
    def send(command):
        journal.add('sent', command)
        assert controller.publish(prefix + '/command', encoded(command), qos=1, retain=False).rc == 0
    try:
        pump(lambda: len(subscribed) == 2)
        command = dict(schema=SCHEMA, run_id=run_id, request_id=uuid.uuid4().hex, origin='synthetic',
                       device='sim-relay', action=dict(value=True), issued_at=time.time(), ttl_seconds=30, simulate='ack_lost')
        send(command)
        pump(lambda: len(outcomes) == len(states) == 1)
        quiet(); assert not replies and sim.applied == 1
        journal.add('lost_ack_verified', dict(applied=1, observed_states=1, replies=0))
        if pause:
            with (output / 'checkpoint.json').open('x') as stream:
                json.dump(dict(phase='applied_without_ack', applied=1, journal_sha256=journal.digest), stream)
                stream.flush(); __import__('os').fsync(stream.fileno())
            while True:
                time.sleep(.1)  # Deliberately killed by the bounded native controller.
        assert executor.disconnect() == 0
        executor.loop(timeout=.02); live.remove(executor)
        connected.discard(executor._client_id); subscribed.discard(executor._client_id)
        journal.add('executor_disconnected', dict(clean_session=True))
        send(command); quiet(); assert len(outcomes) == 1
        journal.add('offline_delivery_not_executed', dict(applied=sim.applied))
        assert executor.reconnect() == 0
        live.append(executor); pump(lambda: executor._client_id in subscribed)
        quiet(); assert len(outcomes) == 1  # No persistent MQTT session replay.
        send(command); pump(lambda: len(outcomes) == 2 and len(replies) == 1)
        assert outcomes[-1]['duplicate'] and not outcomes[-1]['applied'] and len(states) == 1 and sim.applied == 1
        journal.add('retry_once_verified', dict(applied=1, observed_states=1, duplicate=True))
        off = dict(command, request_id=uuid.uuid4().hex, action=dict(value=False), simulate='ok')
        send(off); pump(lambda: len(outcomes) == 3 and len(states) == 2 and len(replies) == 2)
        assert sim.states['sim-relay']['switch'] is False and sim.states['sim-climate']['power'] is False
        journal.add('all_models_off', sim.states)
        report = dict(ok=True, run_id=run_id, cases=['lost_ack', 'mqtt_executor_disconnect',
                      'offline_not_executed', 'no_session_replay', 'retry_without_second_apply', 'final_models_off'],
                      applied=sim.applied, journal_sha256=journal.digest, denied_routes=denied,
                      simulated=True, physical_execution=False)
        with (output / 'result.json').open('x') as stream: json.dump(report, stream, sort_keys=True)
        print(json.dumps(report))
    finally:
        journal.close()
        for value in live: value.disconnect()

if __name__ == '__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pause-after-apply', action='store_true'); args=parser.parse_args()
    run(args.output, args.pause_after_apply)
