"""Shared P1 evidence/read policy; no application, DB, environment or live I/O."""
import math
from energy_adapters import SourceBinding, Reception, adapt_ada, adapt_esp
from energy_provenance_storage import COLUMNS, P1Provenance, read_origin
from energy_sample_contract import utc
from p1_contract import TOPIC_SOURCE, ESP_TOPIC

# Utility receipt-time estimates only; physical/site readers retain zero tolerance.
UTILITY_CLOCK_LEAD_SECONDS = 60.0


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


def usable_row(row, *, max_clock_lead_seconds=0):
    if max_clock_lead_seconds not in (0, UTILITY_CLOCK_LEAD_SECONDS):
        raise ValueError("Unsupported P1 clock policy")
    p = row_provenance(row)
    if p['provenance_version'] == 1:
        if 'timestamp' in (row.get('invalid_fields') or ()):
            return False
        stamp, receipt = row.get('source_time'), row.get('received_at')
        if row.get('source_timestamp') is not None and stamp is None:
            return False
        try:
            if stamp is not None and receipt is not None:
                lead = clock_lead_seconds(row)
                if lead is None or lead > max_clock_lead_seconds:
                    return False
        except TypeError:
            return False
    return (p['origin'] not in ('simulated', 'estimated') and p.get('crc_validated') is not False
            and p.get('retained') is not True and p.get('replayed') is not True)


def row_context(row):
    p = row_provenance(row)
    return tuple(p.get(key) for key in COLUMNS) + (row.get('topic'),)


def summary(rows, *, utility_clock_policy=False):
    origins = dict.fromkeys(('measured','estimated','simulated','unknown'),0)
    authentication = dict.fromkeys(('authenticated','unauthenticated','unknown'),0)
    excluded = unknown_time = clock_ahead = accepted_clock_ahead = 0
    maximum_lead = 0.0
    for row in rows:
        p = row_provenance(row)
        origins[p['origin']] += 1
        authentication[p['authentication'] if p.get('authentication') in authentication else 'unknown'] += 1
        unknown_time += int(row.get('source_time') is None)
        accepted = usable_utility_row(row) if utility_clock_policy else usable_row(row)
        excluded += int(not accepted)
        lead = clock_lead_seconds(row)
        if lead is not None and lead > 0:
            clock_ahead += 1
            accepted_clock_ahead += int(accepted)
            maximum_lead = max(maximum_lead, lead)
    return dict(origin_counts=origins, authentication_counts=authentication,
                excluded_samples=excluded, unknown_measurement_time_samples=unknown_time, legacy_unknown_allowed=True,
                unknown_origin_present=origins['unknown']>0, scope='queried_rows_only',
                clock_ahead_of_receipt_samples=clock_ahead,
                receipt_time_estimated_samples=accepted_clock_ahead,
                max_clock_lead_seconds=maximum_lead,
                clock_lead_tolerance_seconds=UTILITY_CLOCK_LEAD_SECONDS if utility_clock_policy else 0,
                publisher_identity_verified=bool(sum(origins.values())) and
                    authentication['authenticated']==sum(origins.values()))


def clock_lead_seconds(row):
    """Report original clock difference; never rewrite source or receipt evidence."""
    stamp, receipt = row.get('source_time'), row.get('received_at')
    try:
        if stamp is None or receipt is None:
            return None
        difference = stamp-receipt
        value = difference.total_seconds() if hasattr(difference, 'total_seconds') else float(difference)
        return value if math.isfinite(value) else None
    except (TypeError, AttributeError, OverflowError):
        return None


def usable_utility_row(row):
    """Allow a bounded device-clock lead for explicitly receipt-based estimates.

    This is not permission for physical time alignment or site activation.
    Bad CRC/origin/invalid time/retained/replayed guards remain identical.
    """
    return usable_row(row, max_clock_lead_seconds=UTILITY_CLOCK_LEAD_SECONDS)


def utility_source_time(row):
    lead = clock_lead_seconds(row)
    if lead is not None and 0 < lead <= UTILITY_CLOCK_LEAD_SECONDS:
        return row.get('received_at')
    return row.get('source_time')


def utility_row_context(row):
    lead = clock_lead_seconds(row)
    basis = 'receipt_clock_skew' if lead is not None and 0 < lead <= UTILITY_CLOCK_LEAD_SECONDS else 'source'
    return (*row_context(row), basis)


def utility_summary(rows):
    return summary(rows, utility_clock_policy=True)
