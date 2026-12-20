"""Shared P1 evidence/read policy; no application, DB, environment or live I/O."""
from energy_adapters import SourceBinding, Reception, adapt_ada, adapt_esp
from energy_provenance_storage import COLUMNS, P1Provenance, read_origin
from energy_sample_contract import utc
from p1_contract import TOPIC_SOURCE, ESP_TOPIC


def default_binding(topic, configuration_version='legacy-unconfigured-v1'):
    source = TOPIC_SOURCE[topic]
    return SourceBinding(source, source, 'p1-'+source, topic, 'unconfigured', configuration_version)


def packet_provenance(topic, raw, received_at, *, binding=None, reception=None):
    binding = default_binding(topic) if binding is None else binding
    reception = Reception(topic, received_at, 'p1-mqtt-unverified-publisher') if reception is None else reception
    if binding.source_id != TOPIC_SOURCE[topic] or reception.received_at != utc(received_at):
        raise ValueError('P1 receiver context does not match the admitted packet')
    samples = (adapt_esp if topic == ESP_TOPIC else adapt_ada)(raw, binding=binding, reception=reception)
    return P1Provenance(samples)


def row_provenance(row):
    origin = read_origin(row, meter_serial=row.get('meter_serial_number', row.get('meter_serial')))
    known = type(row.get('provenance_version')) is int and row.get('provenance_version') == 1
    return dict(origin=origin, **{key:row.get(key) if known else None for key in COLUMNS
                                  if key not in ('origin', 'provenance_version')},
                provenance_version=1 if known else None)


def usable_row(row):
    p = row_provenance(row)
    if p['provenance_version'] == 1:
        if 'timestamp' in (row.get('invalid_fields') or ()):
            return False
        stamp, receipt = row.get('source_time'), row.get('received_at')
        if row.get('source_timestamp') is not None and stamp is None:
            return False
        try:
            if stamp is not None and receipt is not None and stamp > receipt:
                return False
        except TypeError:
            return False
    return (p['origin'] not in ('simulated', 'estimated') and p.get('crc_validated') is not False
            and p.get('retained') is not True and p.get('replayed') is not True)


def row_context(row):
    p = row_provenance(row)
    return tuple(p.get(key) for key in COLUMNS) + (row.get('topic'),)


def summary(rows):
    origins = dict.fromkeys(('measured','estimated','simulated','unknown'),0)
    authentication = dict.fromkeys(('authenticated','unauthenticated','unknown'),0)
    excluded = unknown_time = 0
    for row in rows:
        p = row_provenance(row)
        origins[p['origin']] += 1
        authentication[p['authentication'] if p.get('authentication') in authentication else 'unknown'] += 1
        unknown_time += int(row.get('source_time') is None)
        excluded += int(not usable_row(row))
    return dict(origin_counts=origins, authentication_counts=authentication,
                excluded_samples=excluded, unknown_measurement_time_samples=unknown_time, legacy_unknown_allowed=True,
                unknown_origin_present=origins['unknown']>0, scope='queried_rows_only',
                publisher_identity_verified=bool(sum(origins.values())) and
                    authentication['authenticated']==sum(origins.values()))
