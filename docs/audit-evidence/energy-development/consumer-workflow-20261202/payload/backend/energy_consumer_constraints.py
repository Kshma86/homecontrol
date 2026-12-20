"""Versioned constraint drafts. No routes, approval, activation or device commands.

connection() must supply a NEW psycopg connection with dict_row, autocommit=False.
The caller supplies a trusted actor identifier; this module does not authenticate it.
"""
import copy
import hashlib
import json
import math
from datetime import datetime, timezone
from uuid import UUID

from psycopg.types.json import Jsonb

SCHEMA = 'hc.energy.consumer.constraints.draft.v1'
MAX_SECONDS = 604800


class ConstraintError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def _object(value, keys, path):
    if type(value) is not dict or set(value) != set(keys):
        raise ConstraintError(path + ':fields')


def _integer(value, low, high, path, nullable=True):
    if nullable and value is None:
        return
    if type(value) is not int or not low <= value <= high:
        raise ConstraintError(path + ':integer_range')


def _text(value, path, limit, required=False):
    if value is None and not required:
        return
    if (type(value) is not str or len(value) > limit or not value.strip()
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ConstraintError(path + ':text')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        raise ConstraintError(path + ':text') from None


def validate_draft(document):
    """Strict shape; explicit null means unknown. Valid structure is not approval."""
    _object(document, ('schema', 'power', 'timing', 'control', 'priority',
                       'comfort_note', 'safety_note'), 'document')
    if document['schema'] != SCHEMA:
        raise ConstraintError('document:schema')
    value = copy.deepcopy(document)
    power = value['power']
    _object(power, ('basis', 'watts', 'uncertainty_w'), 'power')
    if power['basis'] not in ('unknown', 'measured', 'estimated'):
        raise ConstraintError('power:basis')
    for key in ('watts', 'uncertainty_w'):
        number = power[key]
        if number is not None and (type(number) not in (int, float)
                or not 0 <= number <= 1000000 or not math.isfinite(number)):
            raise ConstraintError('power.' + key + ':range')
    if power['basis'] == 'unknown':
        if power['watts'] is not None or power['uncertainty_w'] is not None:
            raise ConstraintError('power:unknown_has_value')
    elif power['watts'] is None or power['uncertainty_w'] is None:
        raise ConstraintError('power:missing_value_or_uncertainty')
    timing = value['timing']
    durations = ('min_on_seconds', 'max_on_seconds', 'min_off_seconds',
                 'max_off_seconds', 'required_run_seconds')
    _object(timing, (*durations, 'earliest_start', 'deadline'), 'timing')
    for key in durations:
        _integer(timing[key], 0 if key.startswith('min_') else 1,
                 MAX_SECONDS, 'timing.' + key)
    for mode in ('on', 'off'):
        low, high = (timing[f'{prefix}_{mode}_seconds'] for prefix in ('min', 'max'))
        if low is not None and high is not None and low > high:
            raise ConstraintError('timing:' + mode + '_min_exceeds_max')
    instants = {}
    for key in ('earliest_start', 'deadline'):
        raw = timing[key]
        if raw is None:
            continue
        if type(raw) is not str or len(raw) > 40 or 'T' not in raw:
            raise ConstraintError('timing.' + key + ':timestamp')
        try:
            instant = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            if instant.utcoffset() is None:
                raise ValueError()
            instants[key] = instant.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            raise ConstraintError('timing.' + key + ':timestamp') from None
        timing[key] = instants[key].isoformat()
    if len(instants) == 2:
        window = (instants['deadline'] - instants['earliest_start']).total_seconds()
        if window <= 0:
            raise ConstraintError('timing:invalid_window')
        required = timing['required_run_seconds']
        if required is not None and required > window:
            raise ConstraintError('timing:run_exceeds_window')
    control = value['control']
    _object(control, ('can_start', 'can_stop', 'interruptible', 'ack_timeout_seconds'), 'control')
    for key in ('can_start', 'can_stop', 'interruptible'):
        if control[key] is not None and type(control[key]) is not bool:
            raise ConstraintError('control.' + key + ':boolean')
    _integer(control['ack_timeout_seconds'], 1, 300, 'control.ack_timeout_seconds')
    if control['interruptible'] is True and control['can_stop'] is not True:
        raise ConstraintError('control:interruptible_requires_stop')
    if (control['interruptible'] is False and timing['required_run_seconds'] is not None
            and timing['max_on_seconds'] is not None
            and timing['required_run_seconds'] > timing['max_on_seconds']):
        raise ConstraintError('timing:uninterruptible_run_exceeds_max')
    _integer(value['priority'], 0, 100, 'priority')
    for key in ('comfort_note', 'safety_note'):
        _text(value[key], key, 2000)
    return value


def _digest(document):
    raw = json.dumps(document, sort_keys=True, separators=(',', ':'),
                     ensure_ascii=False, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _record(row):
    return {**dict(row), 'request_id': str(row['request_id']),
            'created_at': row['created_at'].isoformat(),
            'state': 'draft', 'energy_control_approved': False,
            'can_issue_energy_commands': False}


class ConsumerConstraintDrafts:
    def __init__(self, connection):
        self.connection = connection

    def save(self, entity_id, expected_revision, document, *, actor, reason, request_id):
        _integer(entity_id, 1, 2**63 - 1, 'entity_id', False)
        _integer(expected_revision, 0, 2**31 - 2, 'expected_revision', False)
        _text(actor, 'actor', 160, True)
        _text(reason, 'reason', 500, True)
        if type(request_id) is not str:
            raise ConstraintError('request_id:uuid')
        try:
            request_id = str(UUID(request_id))
        except ValueError:
            raise ConstraintError('request_id:uuid') from None
        document = validate_draft(document)
        digest = _digest(document)
        with self.connection() as conn:
            if conn.autocommit:
                raise ConstraintError('transaction_required', 500)
            with conn.cursor() as cur:
                # All writes for an entity serialize here, including its first revision.
                # Namespace avoids sharing an advisory key with unrelated stores.
                cur.execute("select pg_advisory_xact_lock(hashtextextended('hc.energy.constraints:' || %s::text, 0))", (entity_id,))
                cur.execute('''select * from hc.energy_consumer_constraint_revision
                               where entity_id=%s and request_id=%s''', (entity_id, request_id))
                previous = cur.fetchone()
                if previous:
                    if (previous['base_revision'] != expected_revision or previous['document'] != document
                            or previous['actor'] != actor or previous['reason'] != reason):
                        raise ConstraintError('request_id_reused', 409)
                    return _record(previous)
                cur.execute('select id from hc.entity where id=%s', (entity_id,))
                if not cur.fetchone():
                    raise ConstraintError('entity_not_found', 404)
                cur.execute('''select coalesce(max(revision),0) as revision
                               from hc.energy_consumer_constraint_revision where entity_id=%s''', (entity_id,))
                if cur.fetchone()['revision'] != expected_revision:
                    raise ConstraintError('revision_conflict', 409)
                cur.execute('''insert into hc.energy_consumer_constraint_revision
                    (entity_id, revision, base_revision, document, document_sha256, actor, reason, request_id)
                    values (%s,%s,%s,%s,%s,%s,%s,%s) returning *''',
                    (entity_id, expected_revision + 1, expected_revision, Jsonb(document), digest,
                     actor, reason, request_id))
                result = _record(cur.fetchone())
            # Connection context commits atomically; failures roll back, no half-history.
        return result

    def history(self, entity_id, *, before_revision=None, limit=20):
        _integer(entity_id, 1, 2**63 - 1, 'entity_id', False)
        _integer(limit, 1, 100, 'limit', False)
        _integer(before_revision, 1, 2**31 - 1, 'before_revision')
        with self.connection() as conn, conn.cursor() as cur:
            cur.execute('''select * from hc.energy_consumer_constraint_revision
                where entity_id=%s and (%s::integer is null or revision < %s)
                order by revision desc limit %s''',
                (entity_id, before_revision, before_revision, limit + 1))
            rows = cur.fetchall()
        return {'revisions': [_record(row) for row in rows[:limit]],
                'next_before_revision': rows[limit - 1]['revision'] if len(rows) > limit else None}
