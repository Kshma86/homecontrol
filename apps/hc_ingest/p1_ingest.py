"""One sanitized snapshot per live P1 publication, owned by the existing DB worker."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import math
import re
import uuid

from p1_fields import MAX_BYTES, FIELDS, rows_from_payload
from p1_contract import TOPIC_SOURCE, ESP_TOPIC, decode, normalize_esp, esp_fields, ESP_RECORDING_VERSION
from p1_policy import CONTEXT_FIELDS, STATE_FIELDS, POLICY_VERSION, same, select_fields

P1_TOPIC = 'homecontrol/tele/p1/ada-1/dsmr/00_70_07_E6_36_94'
CONTRACT_VERSION = 1


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def source_time(stamp):
    if not isinstance(stamp, str) or not re.fullmatch(r'\d{12}[WS]', stamp):
        return None
    try:
        local = datetime.strptime(stamp[:12], '%y%m%d%H%M%S')
        return local.replace(tzinfo=timezone(timedelta(hours=1 if stamp[-1] == 'W' else 2)))
    except ValueError:
        return None


def sample_from_message(topic, raw, received_at):
    if topic not in TOPIC_SOURCE or len(raw) > MAX_BYTES or not math.isfinite(received_at):
        raise ValueError('Invalid P1 envelope')
    payload = json.loads(raw, parse_float=Decimal, object_pairs_hook=unique_keys)
    if topic == ESP_TOPIC:
        payload = normalize_esp(decode(raw), FIELDS)
    rows = rows_from_payload(payload, esp_fields(FIELDS) if topic == ESP_TOPIC else FIELDS)
    # Store precisely the display contract, never the incoming object or credentials.
    values = {row['key']: row['value'] for row in rows}
    invalid = [row['key'] for row in rows if row['status'] == 'invalid']
    canonical = json.dumps(dict(values=values, invalid=invalid), sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
    # Retries of the same admitted message are idempotent; identical later live
    # publications remain separate observations with their own receipt time.
    identity = uuid.uuid5(uuid.NAMESPACE_URL, f'{topic}\0{received_at!r}\0{fingerprint}')
    stamp = values.get('timestamp')
    return dict(sample_id=str(identity), received_at=datetime.fromtimestamp(received_at, timezone.utc),
                source_time=source_time(stamp), source_timestamp=stamp,
                topic=topic, contract_version=ESP_RECORDING_VERSION if topic == ESP_TOPIC else CONTRACT_VERSION,
                field_values=json.dumps(values, ensure_ascii=False), invalid_fields=invalid,
                payload_hash=fingerprint)


def persist_p1(cur, topic, raw, retained, received_at):
    if topic not in TOPIC_SOURCE:
        return 'unrelated'
    if retained:
        return 'retained_skipped'
    try:
        sample = sample_from_message(topic, raw, received_at)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return 'invalid_skipped'
    cur.execute('''insert into hc.utility_p1_sample
      (sample_id, adapter_key, received_at, source_time, source_timestamp, topic,
       contract_version, field_values, invalid_fields, payload_hash)
      values (%(sample_id)s::uuid, 'ada-1', %(received_at)s, %(source_time)s,
              %(source_timestamp)s, %(topic)s, %(contract_version)s,
              %(field_values)s::jsonb, %(invalid_fields)s::text[], %(payload_hash)s)
      on conflict (sample_id) do nothing''', sample)
    return 'stored' if cur.rowcount else 'duplicate_skipped'


class P1Recorder:
    """One DB owner; only advance per-field baselines after a successful insert.

    Reconnect/restart begins with a fresh full anchor. There is no disk cache,
    replay, or pre-commit state that could suppress a sample after DB failure.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.saved = {}
        self.previous = None
        self.configuration = None
        self.mode = 'full'

    def persist(self, cur, topic, raw, retained, received_at):
        if topic not in TOPIC_SOURCE:
            return 'unrelated'
        if retained:
            return 'retained_skipped'
        try:
            sample = sample_from_message(topic, raw, received_at)
        except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
            return 'invalid_skipped'
        cur.execute('''select thinning_enabled,revision,policy_version
                       from hc.utility_p1_recording_policy where adapter_key='ada-1' ''')
        config = cur.fetchone()
        if config is None or config[2] != POLICY_VERSION:
            raise RuntimeError('P1 recording policy migration/version is unavailable')
        enabled, revision, _ = config
        values, invalid = json.loads(sample['field_values']), set(sample['invalid_fields'])
        before = self.previous
        at = sample['received_at'].timestamp()
        source = sample['source_time']
        bucket = int((source.timestamp() if source else at) // 900)
        discontinuity = before is None
        state_changed = quality_changed = boundary = False
        if before:
            old_values, old_invalid = before['values'], before['invalid']
            elapsed = at - before['at']
            old_source = before['sample']['source_time']
            source_gap = (source - old_source).total_seconds() if source and old_source else None
            discontinuity = not 0 < elapsed <= 40 or (source_gap is not None and not 0 <= source_gap <= 40)
            discontinuity = discontinuity or (source is None) != (old_source is None)
            state_changed = any(values.get(k) != old_values.get(k) for k in STATE_FIELDS)
            quality_changed = invalid != old_invalid or any((values[k] is None) != (old_values.get(k) is None) for k in values)
            boundary = bucket != before['bucket'] or any(values.get(k) != old_values.get(k) for k in ('quarter_hour.from','quarter_hour.to'))
        changed_config = config != self.configuration
        full = not enabled or changed_config or discontinuity or state_changed or quality_changed or boundary
        selected = set(values) if full else select_fields(values, invalid, self.saved, at)
        previous = dict(sample=sample, values=values, invalid=invalid, at=at, bucket=bucket, continuity_break=discontinuity)
        if not selected:
            self.previous = previous  # Observation continuity, never a saved-value baseline.
            self.mode = 'thinned'
            return 'thinned_skipped'
        # A normal patch carries its own source/identity, without fabricating a
        # new measurement time for unchanged fields that weren't selected.
        selected |= CONTEXT_FIELDS | {'meter_serial_number','cosem_logical_device_name'}
        current = dict(sample, field_values=json.dumps({k:values[k] for k in selected}, ensure_ascii=False),
                       invalid_fields=sorted(invalid & selected), recording_mode='checkpoint' if enabled and full else 'thinned' if enabled else 'full',
                       policy_revision=revision, continuity_break=discontinuity)
        batch = []
        if enabled and before and (boundary or state_changed or quality_changed):
            # Save the last actual observation before a quarter/state transition.
            # No reading is invented at the exact wall-clock boundary.
            checkpoint = dict(before['sample'], sample_id=str(uuid.uuid5(uuid.NAMESPACE_URL,
                              before['sample']['sample_id']+'\0p1-pre-transition-checkpoint')),
                              recording_mode='checkpoint', policy_revision=revision, continuity_break=before['continuity_break'])
            batch.append(checkpoint)
        batch.append(current)
        placeholders = []
        params = {}
        for index, row in enumerate(batch):
            row['adapter_key'] = 'ada-1'
            names = ('sample_id','adapter_key','received_at','source_time','source_timestamp','topic','contract_version',
                     'field_values','invalid_fields','payload_hash','recording_mode','policy_revision','continuity_break')
            placeholders.append('('+','.join(f'%({index}_{key})s'+('::jsonb' if key=='field_values' else '::text[]' if key=='invalid_fields' else '::uuid' if key=='sample_id' else '') for key in names)+')')
            params.update({f'{index}_{key}':row[key] for key in names})
        # One SQL statement is atomic even on the ingest's autocommit connection.
        cur.execute('insert into hc.utility_p1_sample ('+','.join(names)+') values '+','.join(placeholders)+
                    ' on conflict (sample_id) do nothing returning sample_id', params)
        inserted = {str(row[0]) for row in cur.fetchall()}
        if sample['sample_id'] not in inserted:
            # Conservative reset after an idempotent retry; do not claim a
            # partial patch is a new committed anchor.
            self.reset()
            return 'duplicate_skipped'
        for key in selected:
            self.saved[key] = (values[key], key in invalid, at)
        self.previous, self.configuration = previous, config
        self.mode = 'thinned' if enabled else 'full'
        return 'stored'


class SelectedP1Recorder(P1Recorder):
    """Serialize source changes with inserts; discard queued pre-switch messages.

    The ingest owns an autocommit connection. An explicit short transaction
    keeps the selection row locked through all recorder reads and inserts.
    The legacy adapter_key names the existing physical meter's time series;
    the original topic identifies the actual transport for every stored row.
    """
    def reset(self):
        super().reset()
        self.source_revision = None

    def persist_selected(self, cur, topic, raw, retained, received_at):
        if topic not in TOPIC_SOURCE:
            return 'unrelated'
        if retained:
            return 'retained_skipped'
        cur.execute('BEGIN')
        try:
            cur.execute('''select source_id,revision,updated_at from hc.utility_p1_source
                           where singleton for share''')
            row = cur.fetchone()
            if not row:
                raise RuntimeError('P1 source migration 070 is required')
            source, revision, switched_at = row
            if TOPIC_SOURCE[topic] != source or received_at < switched_at.timestamp():
                result = 'source_skipped'
            else:
                if self.source_revision != revision:
                    self.reset()
                    self.source_revision = revision
                result = self.persist(cur, topic, raw, retained, received_at)
            cur.execute('COMMIT')
            return result
        except Exception:
            self.reset()
            try:
                cur.execute('ROLLBACK')
            except Exception:
                pass
            raise
