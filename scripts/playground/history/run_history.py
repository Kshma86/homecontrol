"""Real MQTT replay -> HC component -> two isolated virtual relay executors."""
import collections
import json
from pathlib import Path
import sys
import time

sys.path.append(str(Path(__file__).absolute().parent.parent))
import paho.mqtt.client as mqtt
from model import SCHEMA, Simulator, decode, encoded, namespace, replay_envelope
from run_scenario import Journal, boundary
from engine import PROFILES, ReplayEngine, child_id, request_id


def run(output, snapshot):
    negative_network = boundary()
    run_id = output.name
    prefix = namespace(run_id)
    engine = ReplayEngine(snapshot)
    models = {name: Simulator(child_id(run_id, name)) for name in PROFILES}
    topics = {name: namespace(child_id(run_id, name)) for name in PROFILES}
    journal = Journal(output / 'events.jsonl')
    clients, connected, subscribed = [], set(), set()
    disconnected, arrivals = [], set()
    requested = dict.fromkeys(PROFILES, False)
    requests, acked, observed = {}, set(), set()
    replay_digests = {}

    def publish(client, topic, value):
        assert topic.startswith(prefix + '/') or any(topic.startswith(base + '/') for base in topics.values())
        result = client.publish(topic, encoded(value), qos=1, retain=False)
        assert result.rc == mqtt.MQTT_ERR_SUCCESS

    def decisions(rows):
        for row in rows:
            name, desired = row['profile'], row['desired']
            command = None
            if requested[name] != desired or row['force']:
                ident = request_id(run_id, row['sequence'])
                command = dict(schema=SCHEMA, run_id=child_id(run_id, name), request_id=ident,
                               origin='synthetic', device='sim-relay', action={'value': desired},
                               issued_at=time.time(), ttl_seconds=30, simulate='ok')
                requests[ident] = dict(profile=name, desired=desired, sequence=row['sequence'])
                requested[name] = desired
            journal.add('decision', dict(row, request_id=command['request_id'] if command else None))
            if command:
                journal.add('generated_command', dict(profile=name, decision_sequence=row['sequence'], payload=command))
                publish(controller, topics[name] + '/command', command)

    def on_connect(client, userdata, flags, reason, properties):
        assert reason == 0
        connected.add(client._client_id)
        routes = [(prefix + '/replay', 1)] if client is controller else []
        for base in topics.values():
            routes.extend([(base + '/result', 1), (base + '/state', 1)] if client is controller else [(base + '/command', 1)])
        client.subscribe(routes)

    def on_subscribe(client, userdata, mid, reasons, properties):
        assert all(not reason.is_failure for reason in reasons)
        subscribed.add(client._client_id)

    def on_message(client, userdata, message):
        assert not message.retain and len(message.payload) < 32768
        value = decode(message.payload)
        if client is executor:
            name = next(name for name, base in topics.items() if message.topic == base + '/command')
            outcome, states = models[name].handle(message.topic, message.payload, retained=False, now=time.time())
            assert outcome['ok'] is True
            journal.add('executor_outcome', dict(profile=name, value=outcome))
            for state in states:
                publish(executor, topics[name] + '/state', state)
            publish(executor, topics[name] + '/result', outcome)
        elif message.topic == prefix + '/replay':
            index = value['sample_index']
            assert type(index) is int and 0 <= index < len(snapshot['points'])
            point = snapshot['points'][index]
            assert value['run_id'] == run_id and value['origin'] == 'backup-replay'
            assert value['simulated'] is True and value['physical_execution'] is False and value['control_eligible'] is False
            assert {key: value[key] for key in point['sample']} == point['sample']
            digest = encoded({key: value[key] for key in value if key != 'delivered_at'})
            if index in arrivals:
                assert replay_digests[index] == digest
                return
            assert index == len(arrivals)
            journal.add('observed_replay', value)
            decisions(engine.step(point))
            arrivals.add(index)
            replay_digests[index] = digest
        else:
            name = next(name for name, base in topics.items() if message.topic in (base + '/state', base + '/result'))
            ident = value['request_id']
            expected = requests[ident]
            assert expected['profile'] == name and value['run_id'] == child_id(run_id, name)
            assert value['simulated'] is True and value['physical_execution'] is False and value['control_eligible'] is False
            if message.topic.endswith('/state'):
                assert value['state'] == dict(switch=expected['desired'], power_w=60 if expected['desired'] else 0)
                observed.add(ident)
                journal.add('observed_state', dict(profile=name, value=value))
            else:
                assert value['ok'] is True and value['code'] == 'applied'
                acked.add(ident)
                journal.add('observed_result', dict(profile=name, value=value))

    def make_client(role):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='hc-history-' + role + '-' + run_id,
                             clean_session=True, reconnect_on_failure=False)
        client.max_queued_messages_set(32)
        client.max_inflight_messages_set(8)
        client.on_connect, client.on_subscribe, client.on_message = on_connect, on_subscribe, on_message
        client.on_disconnect = lambda *args: disconnected.append(True)
        client.connect('127.0.0.1', 1883, keepalive=20)
        clients.append(client)
        return client

    def pump(until, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for client in clients:
                assert client.loop(timeout=.01) == mqtt.MQTT_ERR_SUCCESS
            assert not disconnected
            if until():
                return
        raise TimeoutError('Historical MQTT delivery did not complete')

    controller = make_client('controller')
    executor = make_client('executor')
    try:
        journal.add('run_started', dict(run_id=run_id, scenario='history', start=snapshot['start'], end=snapshot['end'],
                                       method_sha256=snapshot['method_sha256'], physical_execution=False))
        pump(lambda: len(connected) == len(subscribed) == 2)
        for index, point in enumerate(snapshot['points']):
            value = dict(replay_envelope(point['sample'], run_id, time.time()), sample_index=index)
            publish(controller, prefix + '/replay', value)
            pump(lambda: index in arrivals and set(requests) <= acked & observed)
        decisions(engine.finish())
        pump(lambda: set(requests) <= acked & observed)
        assert all(model.states['sim-relay']['switch'] is False for model in models.values())
        result = dict(ok=True, scenario='history', schema='hc.playground.history.result.v1', run_id=run_id,
                      comparison=engine.report(), commands=len(requests), command_ids=sorted(requests),
                      actual_replay_deliveries=len(arrivals), actual_command_acknowledgements=len(acked),
                      physical_network_negative_tests=negative_network, simulator_database_writes=False,
                      existing_household_topics_published=False, physical_execution=False,
                      historical_control_eligible=False, full_restore_verified=False)
        journal.add('run_completed', dict(ok=True, run_id=run_id, commands=len(requests), samples=len(arrivals)))
        result.update(journal_records=journal.count, journal_tail_sha256=journal.digest)
        with (output / 'result.json').open('x') as stream:
            json.dump(result, stream, sort_keys=True, indent=2, allow_nan=False)
        return result
    finally:
        for client in reversed(clients):
            client.disconnect()
        journal.close()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run(args.output, decode(args.snapshot.read_bytes()))
        print(json.dumps(dict(ok=True, run_id=result['run_id'], samples=result['actual_replay_deliveries'],
                              commands=result['commands'], journal_tail_sha256=result['journal_tail_sha256'])))
    except Exception as error:
        import traceback
        print(json.dumps(dict(ok=False, error_type=type(error).__name__,
                              lines=[row.lineno for row in traceback.extract_tb(error.__traceback__)],
                              automatic_replay_allowed=False)))
        raise SystemExit(2)
