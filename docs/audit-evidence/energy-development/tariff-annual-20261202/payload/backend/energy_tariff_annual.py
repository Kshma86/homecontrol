"""Pinned daily evidence for long NET periods. No database or application IO.

Day ownership is by interval END: bucket_start < end <= bucket_end. Energy is
never split at midnight. Crossing report boundaries is excluded, not prorated.
Endpoint counters/context survive compaction and are checked between artifacts.
"""
from datetime import timedelta
from decimal import Decimal,localcontext
import re
from energy_tariff_model import _dt,_time,_hash,_number,calculate,validate_tariff
from energy_tariff_p1 import adapt_p1,instant,_counter,_context,KEYS,SOURCES

DAY_SCHEMA='hc.energy.tariff.p1.day.v1'
MANIFEST_SCHEMA='hc.energy.tariff.p1.period.v1'
ALGORITHM='p1-receipt-end-owned-day-v1'
MAX_SEGMENTS=512
MAX_ANNUAL_INTERVALS=49000


class AnnualError(ValueError):
    pass


def _fields(value,keys):
    if type(value) is not dict or set(value)!=set(keys.split()):raise AnnualError('fields')


def _digest(value):
    if type(value) is not str or not re.fullmatch('[0-9a-f]{64}',value):raise AnnualError('sha256')
    return value


def bucket(value):
    value=instant(value);dt=_dt(value)
    if any((dt.hour,dt.minute,dt.second,dt.microsecond)):raise AnnualError('utc_day_boundary_required')
    return value,instant(dt+timedelta(days=1))


def _basis(row):
    source=row.get('source_time');receipt=instant(row['received_at'])
    return 'lead' if source and _dt(instant(source))>_dt(receipt) else 'source' if source else 'unknown'


def _same_endpoint(left,right):
    return (left['context_sha256']==right['context_sha256']
            and left['right_import']==right['left_import'] and left['right_export']==right['left_export'])


def build_day(rows,source_id,bucket_start):
    """Rows cover [UTC day start - 360s, day end], with all rejected rows too."""
    start,end=bucket(bucket_start);scan_start=instant(_dt(start)-timedelta(seconds=360))
    data=adapt_p1(rows,source_id,scan_start,end)
    by_time={}
    for row in rows:by_time.setdefault(instant(row['received_at']),[]).append(row)
    segments=[]
    with localcontext() as ctx:
        ctx.prec=60
        for interval in data['energy_input']['intervals']:
            if interval['quality']=='unknown' or not _dt(start)<_dt(interval['end'])<=_dt(end):continue
            ends=[by_time.get(interval[k],[]) for k in ('start','end')]
            if any(len(part)!=1 for part in ends):raise AnnualError('ambiguous_accepted_endpoint')
            left,right=ends[0][0],ends[1][0]
            context,problem=_context(left,source_id)
            if problem:raise AnnualError('invalid_accepted_context')
            segment={k:interval[k] for k in ('start','end','import_kwh','export_kwh')}
            segment.update(left_import=_counter(left[KEYS[0]]),right_import=_counter(right[KEYS[0]]),
                           left_export=_counter(left[KEYS[1]]),right_export=_counter(right[KEYS[1]]),
                           context_sha256=_hash([context,_basis(left)]))
            # Keep the one possible leading midnight-crossing edge separate,
            # so discarding it at a report boundary cannot discard a whole day.
            if (segments and segments[-1]['end']==segment['start'] and _same_endpoint(segments[-1],segment)
                    and _dt(segments[-1]['start'])>=_dt(start) and _dt(segment['start'])>=_dt(start)):
                previous=segments[-1];previous['end']=segment['end']
                for name in ('import','export'):
                    previous['right_'+name]=segment['right_'+name]
                    previous[name+'_kwh']=_number(Decimal(previous['right_'+name])-Decimal(previous['left_'+name]))
            else:segments.append(segment)
    if len(segments)>MAX_SEGMENTS:raise AnnualError('day_segment_limit')
    report=dict(schema=DAY_SCHEMA,algorithm=ALGORITHM,source_id=source_id,bucket_start=start,bucket_end=end,
                scan_start=scan_start,input_sha256=data['energy_input']['source_revision'],
                rows_examined=data['diagnostics']['rows_examined'],issues=data['diagnostics']['issues'],segments=segments)
    return validate_day(report)


def validate_day(value):
    _fields(value,'schema algorithm source_id bucket_start bucket_end scan_start input_sha256 rows_examined issues segments')
    if value['schema']!=DAY_SCHEMA or value['algorithm']!=ALGORITHM:raise AnnualError('day_version')
    if type(value['source_id']) is not str or value['source_id'] not in SOURCES:raise AnnualError('source')
    start,end=bucket(value['bucket_start']);scan=instant(_dt(start)-timedelta(seconds=360))
    if value['bucket_start']!=start or value['bucket_end']!=end or value['scan_start']!=scan:raise AnnualError('day_bounds')
    _digest(value['input_sha256'])
    if type(value['rows_examined']) is not int or not 0<=value['rows_examined']<=40000:raise AnnualError('rows_limit')
    if type(value['issues']) is not dict or any(type(k) is not str or len(k)>100 or type(v) is not int or v<0 or v>40000 for k,v in value['issues'].items()):raise AnnualError('issues')
    if type(value['segments']) is not list or len(value['segments'])>MAX_SEGMENTS:raise AnnualError('segments_limit')
    segments=[];previous=None
    with localcontext() as ctx:
        ctx.prec=60
        for row in value['segments']:
            _fields(row,'start end import_kwh export_kwh left_import right_import left_export right_export context_sha256')
            a,b=instant(row['start']),instant(row['end'])
            if row['start']!=a or row['end']!=b or not _dt(scan)<=_dt(a)<_dt(b)<=_dt(end) or not _dt(b)>_dt(start):raise AnnualError('segment_bounds')
            if previous and _dt(a)<_dt(previous['end']):raise AnnualError('overlapping_segments')
            _digest(row['context_sha256'])
            for name in ('import','export'):
                left,right=(_counter(row[k+'_'+name]) for k in ('left','right'))
                if left!=row['left_'+name] or right!=row['right_'+name]:raise AnnualError('canonical_counter')
                delta=Decimal(right)-Decimal(left)
                if delta<0 or _number(delta)!=row[name+'_kwh']:raise AnnualError('counter_delta_mismatch')
            if previous and previous['end']==a and not _same_endpoint(previous,row):raise AnnualError('within_day_endpoint_conflict')
            segments.append(dict(row));previous=row
    return {**value,'issues':dict(value['issues']),'segments':segments}


def make_manifest(source_id,start,end,references):
    """references maps UTC bucket_start -> immutable day content SHA (or None)."""
    if type(source_id) is not str or source_id not in SOURCES:raise AnnualError('source')
    start,end=instant(start),instant(end)
    if not 0<(_dt(end)-_dt(start)).total_seconds()<=366*86400:raise AnnualError('period_limit')
    if type(references) is not dict:raise AnnualError('references')
    current=_dt(start).replace(hour=0,minute=0,second=0,microsecond=0);days=[]
    while current<_dt(end):
        key=instant(current);sha=references.get(key)
        if sha is not None:_digest(sha)
        days.append(dict(bucket_start=key,sha256=sha));current+=timedelta(days=1)
    if set(references)-{d['bucket_start'] for d in days}:raise AnnualError('reference_outside_period')
    return dict(schema=MANIFEST_SCHEMA,source_id=source_id,start=start,end=end,days=days)


def validate_manifest(value):
    _fields(value,'schema source_id start end days')
    if value['schema']!=MANIFEST_SCHEMA or type(value['days']) is not list or len(value['days'])>367:raise AnnualError('manifest')
    refs={}
    for row in value['days']:
        _fields(row,'bucket_start sha256')
        if type(row['bucket_start']) is not str or row['bucket_start'] in refs:raise AnnualError('duplicate_or_invalid_day')
        refs[row['bucket_start']]=row['sha256']
    result=make_manifest(value['source_id'],value['start'],value['end'],refs)
    if result!=value:raise AnnualError('noncanonical_manifest')
    return result


def assemble_period(manifest,reports):
    manifest=validate_manifest(manifest)
    if type(reports) is not list or len(reports)>367:raise AnnualError('report_count')
    expected={d['bucket_start']:d['sha256'] for d in manifest['days'] if d['sha256'] is not None}
    actual={};segments=[]
    for raw in reports:
        report=validate_day(raw);key=report['bucket_start']
        if key in actual or key not in expected or report['source_id']!=manifest['source_id'] or _hash(report)!=expected[key]:raise AnnualError('day_reference_mismatch')
        actual[key]=report;segments.extend(report['segments'])
    if set(actual)!=set(expected):raise AnnualError('pinned_day_missing')
    segments.sort(key=lambda r:_dt(r['start']));excluded=set();conflicts=0;outside=0
    for i,row in enumerate(segments):
        if _dt(row['start'])<_dt(manifest['start']) or _dt(row['end'])>_dt(manifest['end']):excluded.add(i);outside+=1
        if i and _dt(row['start'])<_dt(segments[i-1]['end']):raise AnnualError('overlapping_daily_evidence')
        if i and row['start']==segments[i-1]['end'] and not _same_endpoint(segments[i-1],row):
            excluded.update((i-1,i));conflicts+=1
    intervals=[];cursor=manifest['start'];seconds=Decimal(0);imported=Decimal(0);exported=Decimal(0)
    with localcontext() as ctx:
        ctx.prec=60
        for i,row in enumerate(segments):
            if i in excluded:continue
            if _dt(cursor)<_dt(row['start']):intervals.append(dict(start=cursor,end=row['start'],import_kwh=None,export_kwh=None,quality='unknown'))
            intervals.append({k:row[k] for k in ('start','end','import_kwh','export_kwh')}|{'quality':'estimated'})
            seconds+=Decimal(str((_dt(row['end'])-_dt(row['start'])).total_seconds()))
            imported+=Decimal(row['import_kwh']);exported+=Decimal(row['export_kwh']);cursor=row['end']
        if _dt(cursor)<_dt(manifest['end']):intervals.append(dict(start=cursor,end=manifest['end'],import_kwh=None,export_kwh=None,quality='unknown'))
    if len(intervals)>MAX_ANNUAL_INTERVALS:raise AnnualError('annual_interval_limit')
    return dict(energy_input=dict(schema='hc.energy.tariff.input.v1',source_id=manifest['source_id'],source_revision=_hash(manifest),intervals=intervals),
        diagnostics=dict(schema='hc.energy.tariff.p1.period.evidence.v1',time_basis='receipt_observation_intervals',
            days_expected=len(manifest['days']),days_pinned=len(expected),days_missing=len(manifest['days'])-len(expected),
            intervals=len(intervals),covered_seconds=_number(seconds),known_import_kwh=_number(imported),known_export_kwh=_number(exported),
            boundary_edges_excluded=outside,endpoint_conflicts=conflicts,physical_time_verified=False,publisher_identity_verified=False))


def estimate_net_period(tariff,manifest,reports):
    tariff=validate_tariff(tariff);manifest=validate_manifest(manifest)
    if tariff['settlement_mode']!='net_period':raise AnnualError('long_period_gross_requires_tariff_aligned_evidence')
    if tariff['start']!=manifest['start'] or tariff['end']!=manifest['end']:raise AnnualError('tariff_period_mismatch')
    data=assemble_period(manifest,reports)
    return dict(estimate=calculate(tariff,data['energy_input']),diagnostics=data['diagnostics'],manifest_sha256=_hash(manifest))
