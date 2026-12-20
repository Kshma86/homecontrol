"""Pure, bounded models for the isolated HC playground; no device or DB I/O."""
import copy
import hashlib
import json
import math
import re

SCHEMA = 'hc.playground.command.v1'
MAX_PAYLOAD = 4096
MAX_COMMANDS = 256
DEVICES = ('sim-relay', 'sim-climate')
REJECTIONS = {'foreign_topic', 'retained', 'payload_too_large', 'invalid_schema',
              'invalid_identity', 'invalid_origin_or_device', 'invalid_fault',
              'invalid_expiry', 'future_command', 'expired', 'invalid_action',
              'invalid_switch', 'invalid_climate', 'request_id_conflict', 'run_capacity'}


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError('duplicate_json_key')
            value[key] = item
        return value
    def constant(_):
        raise ValueError('nonfinite_json')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def token(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{32}', value) is not None


def namespace(run_id):
    if not token(run_id):
        raise ValueError('invalid_run_id')
    return 'hc-playground/v1/' + run_id


def validate(value, run_id, now):
    fields = {'schema', 'run_id', 'request_id', 'origin', 'device', 'action',
              'issued_at', 'ttl_seconds', 'simulate'}
    if type(value) is not dict or set(value) != fields:
        raise ValueError('invalid_schema')
    if value['schema'] != SCHEMA or value['run_id'] != run_id or not token(value['request_id']):
        raise ValueError('invalid_identity')
    if value['origin'] != 'synthetic' or value['device'] not in DEVICES:
        raise ValueError('invalid_origin_or_device')
    if value['simulate'] not in ('ok', 'reject', 'offline', 'ack_lost'):
        raise ValueError('invalid_fault')
    if not finite(value['issued_at']) or not finite(value['ttl_seconds']) or not 0 < value['ttl_seconds'] <= 30:
        raise ValueError('invalid_expiry')
    if value['issued_at'] > now + 2:
        raise ValueError('future_command')
    if now >= value['issued_at'] + value['ttl_seconds']:
        raise ValueError('expired')
    action = value['action']
    if type(action) is not dict:
        raise ValueError('invalid_action')
    if value['device'] == 'sim-relay':
        if set(action) != {'value'} or type(action['value']) is not bool:
            raise ValueError('invalid_switch')
    elif (set(action) != {'power', 'setpoint_c'} or type(action['power']) is not bool
          or not finite(action['setpoint_c']) or not 16 <= action['setpoint_c'] <= 30):
        raise ValueError('invalid_climate')
    return value


class Simulator:
    """One run, no historical intents, no reconnect queue, no physical ACKs."""
    def __init__(self, run_id):
        self.run_id = run_id
        self.prefix = namespace(run_id)
        self.states = {'sim-relay': {'switch': False, 'power_w': 0},
                       'sim-climate': {'power': False, 'setpoint_c': 22}}
        self.ledger = {}
        self.applied = 0

    def handle(self, topic, raw, *, retained, now):
        request_id = None
        device = None
        base = dict(schema='hc.playground.result.v1', run_id=self.run_id,
                    simulated=True, physical_execution=False, control_eligible=False)
        try:
            if topic != self.prefix + '/command':
                raise ValueError('foreign_topic')
            if retained:
                raise ValueError('retained')
            if not isinstance(raw, bytes) or len(raw) > MAX_PAYLOAD:
                raise ValueError('payload_too_large')
            value = decode(raw)
            if type(value) is dict and token(value.get('request_id')):
                request_id = value['request_id']
            value = validate(value, self.run_id, now)
            device = value['device']
            digest = hashlib.sha256(encoded(value)).hexdigest()
            if request_id in self.ledger:
                previous = self.ledger[request_id]
                if previous['digest'] != digest:
                    raise ValueError('request_id_conflict')
                return dict(base, request_id=request_id, device=device,
                            ok=previous['ok'], code=previous['code'], applied=False,
                            duplicate=True, ack_suppressed=False), []
            if len(self.ledger) >= MAX_COMMANDS:
                raise ValueError('run_capacity')
            fault = value['simulate']
            ok = fault in ('ok', 'ack_lost')
            code = 'applied' if ok else fault
            self.ledger[request_id] = dict(digest=digest, ok=ok, code=code)
            events = []
            if ok:
                if device == 'sim-relay':
                    self.states[device] = dict(switch=value['action']['value'],
                                              power_w=60 if value['action']['value'] else 0)
                else:
                    self.states[device] = copy.deepcopy(value['action'])
                self.applied += 1
                events.append(dict(schema='hc.playground.state.v1', run_id=self.run_id,
                                   device=device, simulated=True, physical_execution=False,
                                   control_eligible=False, request_id=request_id,
                                   model='fixed-switch-load-or-climate-setpoint-v1',
                                   state=copy.deepcopy(self.states[device])))
            return dict(base, request_id=request_id, device=device, ok=ok, code=code,
                        applied=ok, duplicate=False, ack_suppressed=fault == 'ack_lost'), events
        except (ValueError, TypeError, UnicodeError, RecursionError) as error:
            # Only bounded internal reason codes leave the parser, never payload text.
            reason = error.args[0] if error.args and type(error.args[0]) is str else ''
            return dict(base, request_id=request_id, device=device, ok=False,
                        code=reason if reason in REJECTIONS else 'rejected_input', applied=False, duplicate=False,
                        ack_suppressed=False), []


def replay_envelope(record, run_id, delivered_at):
    """Historical measurements stay historical; delivery time never becomes sample time."""
    namespace(run_id)
    if (type(record) is not dict or set(record) != {'measured_at', 'metric', 'value', 'source_ref', 'archive_sha256'}
        or type(record['measured_at']) is not str or len(record['measured_at']) > 40
        or type(record['metric']) is not str or not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', record['metric'])
        or not finite(record['value'])
        or any(type(record[key]) is not str or not re.fullmatch('[0-9a-f]{64}', record[key])
               for key in ('source_ref', 'archive_sha256'))):
        raise ValueError('invalid_replay_record')
    from datetime import datetime
    observed = datetime.fromisoformat(record['measured_at'])
    if observed.tzinfo is None or observed.timestamp() > delivered_at:
        raise ValueError('invalid_sample_time')
    return dict(schema='hc.playground.replay.v1', run_id=run_id,
                origin='backup-replay', simulated=True, physical_execution=False,
                control_eligible=False, delivered_at=delivered_at, **record)
