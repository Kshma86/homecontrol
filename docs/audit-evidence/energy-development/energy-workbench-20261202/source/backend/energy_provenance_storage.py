"""DEV-05 sidecar writer candidate; no production call sites or service imports.

Caller owns the transaction that inserts the P1 sample AND its provenance. This
module never commits, changes stored evidence or upgrades legacy rows.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from energy_sample_contract import EnergySample

COLUMNS = ('provenance_version', 'source_id', 'device_id', 'adapter_id',
           'measurement_point', 'configuration_version', 'topology', 'origin',
           'origin_evidence', 'crc_validated', 'crc_evidence', 'authentication',
           'principal_id', 'channel_id', 'data_path', 'retained', 'replayed')
FIELDS = COLUMNS[1:]


class ProvenanceConflict(ValueError):
    pass


@dataclass(frozen=True)
class P1Provenance:
    """Evidence shared by one current P1 packet's four energy measurements."""
    samples: tuple

    def __post_init__(self):
        from energy_adapters import P1_METRICS
        samples = tuple(self.samples)
        if len(samples) != len(P1_METRICS) or not all(isinstance(s, EnergySample) for s in samples):
            raise ValueError('Exactly four validated P1 energy samples are required')
        if {s.metric for s in samples} != {item[0] for item in P1_METRICS}:
            raise ValueError('Unexpected P1 metric set')
        expected = {key: (kind, direction, unit) for key, obis, kind, direction, unit in P1_METRICS}
        if any((s.kind, s.direction, s.unit) != expected[s.metric] for s in samples):
            raise ValueError('P1 metric dimension/direction mismatch')
        context = (*FIELDS, 'received_at', 'measured_at', 'source_timestamp', 'meter_id')
        if any(any(getattr(s, k) != getattr(samples[0], k) for k in context) for s in samples[1:]):
            raise ValueError('Mixed packet provenance/identity/time')
        if samples[0].channel_id is None:
            raise ValueError('Receiver channel reference required')
        object.__setattr__(self, 'samples', samples)

    def record(self):
        values = self.samples[0].as_dict()
        return {'provenance_version': 1, **{key: values[key] for key in FIELDS}}


def require_transaction(cur):
    connection = cur.connection
    if hasattr(connection, 'get_transaction_status'):  # psycopg2
        status = connection.get_transaction_status()
    else:  # psycopg3, libpq TransactionStatus.INTRANS == 2
        status = connection.info.transaction_status
    if status != 2:
        raise RuntimeError('Parent P1 insert and provenance require one active transaction')


def store(cur, sample_id, provenance):
    """Insert only, exact retries are idempotent; conflicting evidence is an error.

    A foreign key prevents orphan evidence. The transaction guard prevents an
    autocommit sidecar write being mistaken for an atomic parent+sidecar insert.
    Caller must roll back the whole transaction on any exception.
    """
    require_transaction(cur)
    if not isinstance(provenance, P1Provenance):
        raise ValueError('Validated P1Provenance required')
    sample_id = str(UUID(str(sample_id)))
    record = provenance.record()
    params = dict(sample_id=sample_id, **record)
    columns = ('sample_id', *COLUMNS)
    placeholders = ','.join('%('+key+')s' + ('::uuid' if key == 'sample_id' else '') for key in columns)
    cur.execute('insert into hc.utility_p1_provenance ('+','.join(columns)+') values ('+
                placeholders+') on conflict (sample_id) do nothing returning sample_id', params)
    if cur.fetchone() is not None:
        return 'stored'
    cur.execute('select '+','.join(COLUMNS)+' from hc.utility_p1_provenance where sample_id=%s::uuid', (sample_id,))
    row = cur.fetchone()
    if row is None:
        raise ProvenanceConflict('Existing provenance is unavailable')
    existing = {key: row[key] for key in COLUMNS} if isinstance(row, Mapping) else dict(zip(COLUMNS, row))
    if existing != record:
        raise ProvenanceConflict('Sample ID already has different provenance')
    return 'duplicate'


def read_origin(row, *, meter_serial=None):
    """Reader contract for a LEFT JOIN, independent of storage driver.

    Production history/saldo consumers do not call this candidate yet. A missing
    sidecar (old ingest/legacy history) cannot establish measured origin or auth.
    """
    if meter_serial == 'SIMULATED-METER':
        return 'simulated'
    if not isinstance(row, Mapping) or type(row.get('provenance_version')) is not int or row.get('provenance_version') != 1:
        return 'unknown'
    origin = row.get('origin')
    return origin if origin in ('measured', 'estimated', 'simulated', 'unknown') else 'unknown'
