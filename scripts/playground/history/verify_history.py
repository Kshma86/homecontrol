"""Independent reconstruction of replay decisions and actual MQTT command/state receipts."""
import hashlib
import json
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).absolute().parent.parent))
from model import encoded, validate
from engine import PROFILES, ReplayEngine, child_id, request_id


def verify(directory, input_path):
    raw = input_path.read_bytes()
    assert len(raw) < 128 * 1024
    snapshot = json.loads(raw)
    result = json.loads((directory / 'result.json').read_bytes())
    assert result['ok'] is True and result['schema'] == 'hc.playground.history.result.v1'
    assert result['run_id'] == directory.name
    engine = ReplayEngine(snapshot)
    expected_decisions = []
    for point in snapshot['points']:
        expected_decisions.extend(engine.step(point))
    expected_decisions.extend(engine.finish())
    assert result['comparison'] == engine.report()
    requested = dict.fromkeys(PROFILES, False)
    commands = {}
    for row in expected_decisions:
        name, desired = row['profile'], row['desired']
        ident = None
        if requested[name] != desired or row['force']:
            ident = request_id(directory.name, row['sequence'])
            commands[ident] = dict(profile=name, desired=desired, sequence=row['sequence'])
            requested[name] = desired
        row['request_id'] = ident
    replayed, decisions = [], []
    generated, acknowledged, states = set(), set(), set()
    applications = dict.fromkeys(commands, 0)
    digest, count = '0' * 64, 0
    journal = directory / 'events.jsonl'
    assert journal.stat().st_size <= 4 * 1024**2
    with journal.open('rb') as stream:
        for line in stream:
            assert len(line) < 32768 and count < 4096
            row = json.loads(line)
            claimed = row.pop('sha256')
            assert row['sequence'] == count + 1 and row['previous_sha256'] == digest
            digest = hashlib.sha256(encoded(row)).hexdigest()
            assert digest == claimed
            value, kind = row['value'], row['kind']
            if kind == 'observed_replay':
                assert value['sample_index'] == len(replayed)
                assert value['run_id'] == directory.name and value['origin'] == 'backup-replay'
                assert value['control_eligible'] is False and value['physical_execution'] is False
                sample = snapshot['points'][len(replayed)]['sample']
                assert {key: value[key] for key in sample} == sample
                replayed.append(sample)
            elif kind == 'decision':
                decisions.append(value)
            elif kind == 'generated_command':
                command = value['payload']
                ident = command['request_id']
                expected = commands[ident]
                assert value['profile'] == expected['profile'] and value['decision_sequence'] == expected['sequence']
                validate(command, child_id(directory.name, expected['profile']), command['issued_at'])
                assert command['action'] == dict(value=expected['desired']) and command['simulate'] == 'ok'
                assert ident not in generated
                generated.add(ident)
            elif kind in ('executor_outcome', 'observed_state', 'observed_result'):
                payload = value['value']
                ident = payload['request_id']
                expected = commands[ident]
                assert value['profile'] == expected['profile'] and payload['run_id'] == child_id(directory.name, expected['profile'])
                assert payload['physical_execution'] is False and payload['control_eligible'] is False
                if kind == 'observed_state':
                    assert payload['state'] == dict(switch=expected['desired'], power_w=60 if expected['desired'] else 0)
                    states.add(ident)
                else:
                    assert payload['ok'] is True and payload['code'] == 'applied'
                    if kind == 'executor_outcome':
                        applications[ident] += int(payload['applied'] is True)
                    else:
                        acknowledged.add(ident)
            elif kind in ('run_started', 'run_completed'):
                assert value['run_id'] == directory.name
            else:
                raise ValueError('Unknown history journal event')
            count += 1
    assert decisions == expected_decisions and len(replayed) == len(snapshot['points'])
    assert generated == acknowledged == states == set(commands)
    assert all(value == 1 for value in applications.values())
    assert result['commands'] == len(commands) and result['command_ids'] == sorted(commands)
    assert result['actual_replay_deliveries'] == len(replayed) and result['actual_command_acknowledgements'] == len(acknowledged)
    assert result['journal_records'] == count and result['journal_tail_sha256'] == digest
    return dict(ok=True, journal_sha256=digest, records=count,
                input_sha256=hashlib.sha256(raw).hexdigest(), samples=len(replayed), commands=len(commands),
                decisions_reconstructed=True, mqtt_state_and_result_verified=True,
                historical_values_and_times_preserved=True, final_model_states_off=True)
