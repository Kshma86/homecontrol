"""Conservative P1 cumulative-counter -> tariff-input adapter, no IO.

Uses paired, actually stored register observations, never held-value timestamps
or proportional energy allocation. Receipt observation intervals are estimates;
this module establishes neither publisher identity nor physical source time.
"""
from collections import Counter
from datetime import datetime
from decimal import Decimal, localcontext
import json
import re
from uuid import UUID
from energy_tariff_model import _time, _dt, _decimal, _number, _hash, TariffError

MAX_ROWS = 40000
MAX_PERIOD_SECONDS = 7 * 86400
SOURCES = {'esp-p1-1':'homecontrol/tele/p1/esp-p1-1/telemetry',
           'ada-1':'homecontrol/tele/p1/ada-1/dsmr/00_70_07_E6_36_94'}
KEYS = ('active_import_energy_total', 'active_export_energy_total')
CONTEXT = ('provenance_version','source_id','device_id','adapter_id','measurement_point',
           'configuration_version','topology','origin','origin_evidence','crc_validated','crc_evidence',
           'authentication','principal_id','channel_id','data_path','retained','replayed')
EVIDENCE = ('sample_id','received_at','source_time','source_timestamp','contract_version','invalid_fields',
            'recording_mode','continuity_break','topic','import_stored','export_stored',*KEYS,
            'meter_serial_number','cosem_logical_device_name',*CONTEXT)


class P1TariffError(ValueError):
    pass


def instant(value):
    if isinstance(value, datetime):
        value = value.isoformat()
    return _time(value)


def period(source_id, start, end):
    if type(source_id) is not str or source_id not in SOURCES:
        raise P1TariffError('unsupported_source')
    start, end = instant(start), instant(end)
    if not 0 < (_dt(end)-_dt(start)).total_seconds() <= MAX_PERIOD_SECONDS:
        raise P1TariffError('period_requires_positive_at_most_seven_days')
    return start, end


def _context(row, source_id):
    if row.get('topic') != SOURCES[source_id]:
        return None, 'source_mismatch'
    identity = (row.get('meter_serial_number'), row.get('cosem_logical_device_name'))
    if any(v is not None and (type(v) is not str or not v.strip() or len(v)>160) for v in identity) or not any(identity):
        return None, 'meter_identity_unknown'
    if identity[0] == 'SIMULATED-METER':
        return None, 'simulated'
    version = row.get('provenance_version')
    if version is not None and (type(version) is not int or version != 1):
        return None, 'unsupported_provenance'
    for key in ('retained','replayed','crc_validated','continuity_break','import_stored','export_stored'):
        if row.get(key) is not None and type(row[key]) is not bool:
            return None, 'invalid_boolean_evidence'
    if row.get('retained') is True or row.get('replayed') is True:
        return None, 'retained_or_replayed'
    if row.get('crc_validated') is False:
        return None, 'invalid_crc'
    if row.get('origin') in ('simulated','estimated'):
        return None, 'unusable_origin'
    if row.get('origin') not in (None,'measured','unknown'):
        return None, 'unsupported_origin'
    if version == 1 and row.get('source_id') != source_id:
        return None, 'source_mismatch'
    if row.get('recording_mode') not in ('full','thinned','checkpoint'):
        return None, 'unsupported_recording_mode'
    if type(row.get('contract_version')) is not int or row['contract_version'] not in (1,2):
        return None, 'unsupported_recording_version'
    # All contextual provenance must remain stable; missing sidecars are allowed
    # as unknown receipt estimates, never upgraded to authenticated measurement.
    for key in CONTEXT:
        if key not in ('provenance_version','retained','replayed','crc_validated'):
            if row.get(key) is not None and type(row[key]) is not str:
                return None, 'invalid_context_evidence'
    return (identity, tuple(row.get(k) for k in CONTEXT), row['topic'], row['contract_version']), None


def _counter(value):
    # OBIS registers commonly have fixed-width leading zeros. These are meter
    # strings, not canonical user-entered price strings. Keep the raw evidence.
    if type(value) is not str or len(value)>32 or not re.fullmatch(r'[0-9]{1,20}(?:\.[0-9]{1,9})?',value):
        raise TariffError('meter_counter_decimal_required')
    number=Decimal(value)
    if number>Decimal('1000000000000'):
        raise TariffError('meter_counter_range')
    return _number(number)


def adapt_p1(rows, source_id, start, end):
    start, end = period(source_id, start, end)
    if type(rows) is not list or len(rows) > MAX_ROWS:
        raise P1TariffError('row_limit')
    with localcontext() as context:
        context.prec = 60
        return _adapt(rows, source_id, start, end)


def _adapt(rows, source_id, start, end):
    issues, known, evidence = Counter(), [], []
    ids = set(); previous_receipt = None; previous_source = None
    last_context = None; anchor = None; observed = {}; paired = 0
    for row in rows:
        if type(row) is not dict:
            raise P1TariffError('row_object_required')
        raw_key = row.get('sample_id')
        if not isinstance(raw_key,(str,UUID)):
            raise P1TariffError('unique_sample_id_required')
        key = str(raw_key)
        if not key or len(key)>160 or key in ids:
            raise P1TariffError('unique_sample_id_required')
        ids.add(key)
        try:
            stamp = instant(row['received_at'])
        except (TariffError,KeyError):
            raise P1TariffError('receipt_timestamp_required') from None
        if not _dt(start) <= _dt(stamp) <= _dt(end):
            raise P1TariffError('row_outside_period')
        if previous_receipt is not None and _dt(stamp) < _dt(previous_receipt):
            raise P1TariffError('rows_must_be_receipt_ordered')
        # Fingerprint includes all selected raw values and boundaries, not only
        # accepted energy, so a newly observed invalid row changes input identity.
        proof = {k: row.get(k) for k in EVIDENCE}
        proof['sample_id'] = key;proof['received_at'] = stamp
        if isinstance(proof['source_time'],datetime):proof['source_time']=instant(proof['source_time'])
        try:
            json.dumps(proof,allow_nan=False)
        except (ValueError,TypeError):
            raise P1TariffError('non_json_evidence') from None
        evidence.append(proof)
        context, problem = _context(row,source_id)
        invalid = row.get('invalid_fields')
        if invalid is not None and (type(invalid) is not list or any(type(k) is not str for k in invalid)):
            problem = 'invalid_field_evidence'
        elif any(k in (invalid or []) for k in (*KEYS,'timestamp')):
            problem = 'invalid_register_or_timestamp'
        source = None
        if row.get('source_time') is not None:
            try:
                source=instant(row['source_time'])
                skew=(_dt(source)-_dt(stamp)).total_seconds()
                if skew>60 or skew < -360:problem='source_clock_outside_receipt_estimate_policy'
            except TariffError:
                problem='invalid_source_time'
        elif row.get('source_timestamp') is not None:
            problem='unparsed_source_timestamp'
        basis = 'receipt_clock_lead' if source and _dt(source)>_dt(stamp) else 'receipt_with_source_time' if source else 'receipt_only'
        current_context = (context,basis)
        delta = (_dt(stamp)-_dt(previous_receipt)).total_seconds() if previous_receipt else None
        if delta == 0:
            problem = 'duplicate_receipt_time'
            # The first endpoint at this timestamp is now ambiguous too.
            if known and known[-1]['end'] == stamp:
                known.pop()
        if problem:
            issues[problem]+=1;anchor=None;observed={};last_context=None;previous_source=None
            previous_receipt=stamp
            continue
        barrier = (row.get('continuity_break') is True or (last_context is not None and current_context != last_context)
                   or (source is not None and previous_source is not None and _dt(source)<_dt(previous_source)))
        if barrier:
            issues['context_or_continuity_boundary']+=1;anchor=None;observed={}
        last_context=current_context;previous_source=source;previous_receipt=stamp
        values={}; bad=False
        for flag,field in zip(('import_stored','export_stored'),KEYS):
            stored = row.get(flag) is True
            if not stored:
                if row['recording_mode']!='thinned':bad=True
                continue
            try:
                value=_counter(row.get(field))
                if value is None:bad=True
                else:values[field]=Decimal(value)
            except TariffError:
                bad=True
        if bad:
            issues['invalid_or_missing_counter']+=1;anchor=None;observed={}
            continue
        if any(k in observed and value<observed[k] for k,value in values.items()):
            issues['counter_reset']+=1;anchor=None;observed={}
        observed.update(values)
        if len(values)!=2:
            # Never stamp a previously held counter with this receipt time.
            continue
        paired+=1
        allowed = 60 if row['recording_mode']=='full' else 360
        if anchor is not None:
            duration=(_dt(stamp)-_dt(anchor['at'])).total_seconds()
            if duration>max(allowed,anchor['gap']):
                issues['counter_observation_gap']+=1
            elif delta is not None and delta>max(allowed,anchor['gap']):
                issues['receipt_gap']+=1
            else:
                known.append(dict(start=anchor['at'],end=stamp,
                    import_kwh=_number(values[KEYS[0]]-anchor['values'][KEYS[0]]),
                    export_kwh=_number(values[KEYS[1]]-anchor['values'][KEYS[1]]),quality='estimated'))
        anchor=dict(at=stamp,values=values,gap=allowed)
    # Explicit unknown intervals make the calculator withhold complete totals.
    intervals=[];cursor=start
    for row in known:
        if _dt(cursor)<_dt(row['start']):
            intervals.append(dict(start=cursor,end=row['start'],import_kwh=None,export_kwh=None,quality='unknown'))
        intervals.append(row);cursor=row['end']
    if _dt(cursor)<_dt(end):
        intervals.append(dict(start=cursor,end=end,import_kwh=None,export_kwh=None,quality='unknown'))
    digest=_hash(dict(adapter_version='p1-receipt-paired-v1',source_id=source_id,start=start,end=end,rows=evidence))
    seconds=sum((_dt(row['end'])-_dt(row['start'])).total_seconds() for row in known)
    return dict(energy_input=dict(schema='hc.energy.tariff.input.v1',source_id=source_id,
                    source_revision=digest,intervals=intervals),
                diagnostics=dict(schema='hc.energy.tariff.p1.evidence.v1',time_basis='receipt_observation_intervals',
                    rows_examined=len(rows),paired_observations=paired,known_intervals=len(known),
                    unknown_intervals=sum(r['quality']=='unknown' for r in intervals),covered_seconds=seconds,
                    full_receipt_coverage=not any(r['quality']=='unknown' for r in intervals),
                    issues=dict(sorted(issues.items())),publisher_identity_verified=False,physical_time_verified=False,
                    price_boundary_interpolation=False,held_counter_timestamp_refresh=False))
