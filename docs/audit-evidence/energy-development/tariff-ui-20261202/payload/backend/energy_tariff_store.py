"""Append-only tariff snapshots and exact-period resolution; no routes/activation.

connection() supplies a NEW psycopg dict_row connection, autocommit=False.
Actor comes from a trusted server adapter; this module does not authenticate it.
Dates/rates are caller-configured, not verified legal or supplier contract facts.
"""
import json
from contextlib import contextmanager
from uuid import UUID

from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb
from energy_tariff_model import validate_tariff, calculate, TariffError, _hash, _time, _dt


class TariffStoreError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.code, self.status = code, status


def _text(value, label, limit=160):
    if (type(value) is not str or not value.strip() or len(value) > limit
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise TariffStoreError(label + '_required')
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise TariffStoreError(label + '_required') from None
    return value


def _int(value, minimum=0, maximum=2147483646):
    if type(value) is not int or not minimum <= value <= maximum:
        raise TariffStoreError('revision_or_limit_range')


def _fresh(conn):
    if conn.autocommit or conn.info.transaction_status != TransactionStatus.IDLE:
        raise TariffStoreError('fresh_transactional_connection_required', 500)


@contextmanager
def _transaction(factory):
    conn = factory()
    try:
        _fresh(conn)
        with conn:
            yield conn
    finally:
        # Also close when psycopg raises during context-manager COMMIT.
        conn.close()


def _record(row):
    try:
        doc = validate_tariff(row['document'])
        if (doc != row['document'] or _hash(doc) != row['document_sha256']
                or doc['contract_id'] != row['contract_id'] or doc['revision'] != row['revision']
                or row['base_revision'] != row['revision'] - 1
                or _time(row['period_start'].isoformat()) != doc['start']
                or _time(row['period_end'].isoformat()) != doc['end']):
            raise ValueError()
    except (TariffError, ValueError, TypeError, KeyError, AttributeError):
        raise TariffStoreError('stored_snapshot_integrity_failed', 500) from None
    return dict(contract_id=row['contract_id'], revision=row['revision'], base_revision=row['base_revision'],
                document=doc, document_sha256=row['document_sha256'], actor=row['actor'], reason=row['reason'],
                request_id=str(row['request_id']), created_at=row['created_at'].isoformat(),
                supplier_contract_verified=False, can_issue_energy_commands=False)


class TariffSnapshots:
    def __init__(self, connection):
        self.connection = connection

    def save(self, expected_revision, document, *, actor, reason, request_id):
        _int(expected_revision)
        actor, reason = _text(actor, 'actor'), _text(reason, 'reason', 500)
        if type(request_id) is not str:
            raise TariffStoreError('request_uuid_required')
        try:
            request_id = str(UUID(request_id))
        except ValueError:
            raise TariffStoreError('request_uuid_required') from None
        document = validate_tariff(document)
        _text(document['contract_id'], 'contract_id')
        if document['revision'] != expected_revision + 1:
            raise TariffStoreError('document_revision_mismatch')
        if len(json.dumps(document, ensure_ascii=False).encode()) > 2_000_000:
            raise TariffStoreError('snapshot_too_large')
        digest = _hash(document)
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                # Explicit READ COMMITTED avoids a stale snapshot after waiting
                # for the per-contract advisory lock on a concurrent first save.
                cur.execute('set transaction isolation level read committed')
                cur.execute("set local lock_timeout='1500ms'")
                cur.execute("set local statement_timeout='5s'")
                cur.execute("select pg_advisory_xact_lock(hashtextextended('hc.energy.tariff:' || %s, 0))", (document['contract_id'],))
                cur.execute('select * from hc.energy_tariff_snapshot where contract_id=%s and request_id=%s',
                            (document['contract_id'], request_id))
                previous = cur.fetchone()
                if previous:
                    record = _record(previous)
                    if (record['base_revision'] != expected_revision or record['document'] != document
                            or record['actor'] != actor or record['reason'] != reason):
                        raise TariffStoreError('request_id_reused', 409)
                    return record
                cur.execute('select coalesce(max(revision),0) as revision from hc.energy_tariff_snapshot where contract_id=%s',
                            (document['contract_id'],))
                if cur.fetchone()['revision'] != expected_revision:
                    raise TariffStoreError('revision_conflict', 409)
                cur.execute('''insert into hc.energy_tariff_snapshot
                    (contract_id,revision,base_revision,document,document_sha256,period_start,period_end,actor,reason,request_id)
                    values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning *''',
                    (document['contract_id'], document['revision'], expected_revision, Jsonb(document), digest,
                     _dt(document['start']), _dt(document['end']), actor, reason, request_id))
                record = _record(cur.fetchone())
        return record

    def history(self, contract_id, *, before_revision=None, limit=20):
        contract_id = _text(contract_id, 'contract_id'); _int(limit, 1, 100)
        if before_revision is not None:
            _int(before_revision, 1, 2147483647)
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('''select * from hc.energy_tariff_snapshot where contract_id=%s
                    and (%s::integer is null or revision < %s) order by revision desc limit %s''',
                    (contract_id, before_revision, before_revision, limit + 1))
                rows = cur.fetchall()
        return dict(snapshots=[_record(row) for row in rows[:limit]],
                    next_before_revision=rows[limit - 1]['revision'] if len(rows) > limit else None)

    def resolve(self, contract_id, start, end, *, revision=None, expected_sha256=None):
        """Exactly one WHOLE settlement period; no latest-wins or prorating.

        Correction revisions may overlap existing periods. Without a pinned
        revision, multiple candidates require an explicit choice (409). A saved
        result can replay its old revision+hash even after later corrections.
        """
        contract_id = _text(contract_id, 'contract_id')
        start, end = _time(start), _time(end)
        if _dt(start) >= _dt(end):
            raise TariffStoreError('positive_period_required')
        if revision is not None:
            _int(revision, 1, 2147483647)
        if expected_sha256 is not None and (type(expected_sha256) is not str
                or len(expected_sha256) != 64 or any(c not in '0123456789abcdef' for c in expected_sha256)):
            raise TariffStoreError('expected_sha256_required')
        with _transaction(self.connection) as conn:
            with conn.cursor() as cur:
                cur.execute('''select * from hc.energy_tariff_snapshot where contract_id=%s
                    and period_start=%s and period_end=%s and (%s::integer is null or revision=%s)
                    order by revision desc limit 2''', (contract_id, _dt(start), _dt(end), revision, revision))
                rows = cur.fetchall()
        if not rows:
            raise TariffStoreError('snapshot_period_not_found', 404)
        if len(rows) != 1:
            raise TariffStoreError('explicit_revision_required', 409)
        record = _record(rows[0])
        if expected_sha256 is not None and record['document_sha256'] != expected_sha256:
            raise TariffStoreError('snapshot_hash_mismatch', 409)
        return record

    def estimate(self, contract_id, start, end, energy, *, revision=None, expected_sha256=None):
        record = self.resolve(contract_id, start, end, revision=revision, expected_sha256=expected_sha256)
        result = calculate(record['document'], energy)
        if result['tariff_sha256'] != record['document_sha256']:
            raise TariffStoreError('calculation_snapshot_mismatch', 500)
        # Caller may persist this reference with the result, not a mutable latest pointer.
        return dict(estimate=result, snapshot_ref=dict(contract_id=record['contract_id'],
                    revision=record['revision'], document_sha256=record['document_sha256'],
                    request_id=record['request_id'], created_at=record['created_at']))
