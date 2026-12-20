"""Read-only phase current statistics over comparable, observed intervals."""
import math
import os
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from p1_contract import SUPPORTED_RECORDING_VERSIONS
from p1_provenance_contract import usable_utility_row as usable_row, utility_row_context as row_context, utility_summary as provenance_summary

GAP_SECONDS = 40
MAX_ROWS = 100000
PHASES = ('l1', 'l2', 'l3')
NUMBER = re.compile(r'^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$')


def phase_limits():
    raw = os.environ.get('ADA_P1_PHASE_LIMITS_A', '16,16,16')
    if not raw:
        return [None] * 3
    parts = raw.split(',')
    if len(parts) != 3:
        raise ValueError('Invalid phase limits')
    values = [float(part) for part in parts]
    if not all(math.isfinite(v) and 0 < v <= 1000 for v in values):
        raise ValueError('Invalid phase limits')
    return values


def current(value):
    if not isinstance(value, str) or len(value) > 48 or not NUMBER.fullmatch(value):
        return None
    number = float(value)
    return number if math.isfinite(number) and 0 <= number <= 1000 else None


def statistics(rows, start, end, limits):
    """Use receipt time and left-held currents; no extrapolation across missing data.

    All phases share one coverage window so their proportions are comparable.
    Omitted thinned fields retain their own 40 s expiry; explicit nulls break them.
    """
    integrals, peaks = [0.0]*3, [None]*3
    values, updated = [None]*3, [None]*3
    covered = 0.0
    previous = None
    latest = None
    valid_samples = 0
    for row in rows:
        if not usable_row(row):
            values, updated, previous = [None]*3, [None]*3, None
            continue
        stamp = row['received_at'].timestamp()
        source = row['source_time'].timestamp() if row.get('source_time') else None
        identity = (row.get('meter_serial_number'), row.get('cosem_logical_device_name'), row_context(row))
        broken = bool(row.get('continuity_break')) or row['contract_version'] not in SUPPORTED_RECORDING_VERSIONS
        if previous:
            dt = stamp-previous['stamp']
            broken = broken or dt < 0 or dt > GAP_SECONDS or identity != previous['identity']
            if source is not None and previous['source'] is not None:
                broken = broken or not 0 <= source-previous['source'] <= 60
        if broken:
            values, updated = [None]*3, [None]*3
        before, before_updates = list(values), list(updated)
        invalid = row.get('invalid_fields') or ()
        for i,phase in enumerate(PHASES):
            if row['contract_version'] not in SUPPORTED_RECORDING_VERSIONS:
                continue
            if row.get(f'{phase}_stored') or row.get('recording_mode') != 'thinned':
                values[i] = None if f'current_phase_{phase}' in invalid else current(row.get(phase))
                updated[i] = stamp
            if updated[i] is None or stamp-updated[i] > GAP_SECONDS:
                values[i] = None
        complete = all(v is not None for v in values)
        if start <= stamp <= end:
            latest = row['received_at'].isoformat()
            if complete:
                valid_samples += 1
                peaks = [v if peak is None else max(peak,v) for peak,v in zip(peaks,values)]
        if previous and not broken and complete and all(v is not None for v in before):
            left = max(start,previous['stamp'])
            right = min(end,stamp,*(t+GAP_SECONDS for t in before_updates))
            duration = max(0,right-left)
            covered += duration
            integrals = [total+v*duration for total,v in zip(integrals,before)]
        previous = dict(stamp=stamp,source=source,identity=identity)
    total = sum(integrals)
    phases=[]
    for i,phase in enumerate(PHASES):
        average = integrals[i]/covered if covered else None
        limit = limits[i]
        phases.append(dict(phase=phase,average_current_a=round(average,3) if average is not None else None,
            peak_current_a=peaks[i],share_percent=round(100*integrals[i]/total,2) if total else None,
            limit_a=limit,
            average_utilization_percent=round(100*average/limit,2) if average is not None and limit else None,
            peak_utilization_percent=round(100*peaks[i]/limit,2) if peaks[i] is not None and limit else None))
    return dict(phases=phases,covered_seconds=round(covered,3),
                coverage_percent=round(100*covered/(end-start),2) if end>start else 0,
                valid_samples=valid_samples,last_sample_at=latest,
                no_measurable_load=covered>0 and total==0)


class P1PhaseService:
    def __init__(self, fetch_all, *, now=None, limits=None):
        self.fetch_all=fetch_all
        self.now=now or (lambda:datetime.now(timezone.utc))
        self.limits=phase_limits() if limits is None else limits

    def snapshot(self, period='24h'):
        if period not in ('24h','day'):
            raise ValueError('period must be 24h or day')
        now=self.now().astimezone(timezone.utc)
        start=now-timedelta(hours=24) if period=='24h' else now.astimezone(ZoneInfo('Europe/Budapest')).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc)
        rows=self.fetch_all('''
            select received_at,source_time,source_timestamp,contract_version,invalid_fields,recording_mode,continuity_break,topic,
                   provenance_version,origin,source_id,configuration_version,authentication,principal_id,channel_id,
                   adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,
                   field_values->>'meter_serial_number' meter_serial_number,
                   field_values->>'cosem_logical_device_name' cosem_logical_device_name,
                   field_values->'current_phase_l1' l1, field_values ? 'current_phase_l1' l1_stored,
                   field_values->'current_phase_l2' l2, field_values ? 'current_phase_l2' l2_stored,
                   field_values->'current_phase_l3' l3, field_values ? 'current_phase_l3' l3_stored
            from hc.utility_p1_sample_with_provenance
            where adapter_key='ada-1' and received_at >= %s and received_at <= %s
            order by received_at,sample_id limit %s
        ''',(start-timedelta(seconds=GAP_SECONDS),now,MAX_ROWS+1))
        if len(rows)>MAX_ROWS:
            raise ValueError('Phase statistics row limit exceeded')
        return dict(ok=True,period=period,timezone='Europe/Budapest',generated_at=now.isoformat(),
                    start=start.isoformat(),end=now.isoformat(),max_gap_seconds=GAP_SECONDS,
                    method='time_weighted_meter_current',data_quality=provenance_summary(rows),**statistics(rows,start.timestamp(),now.timestamp(),self.limits))


def register_p1_phase_routes(app, *, get_payload):
    from flask import jsonify, request

    @app.get('/api/utility/p1/phases')
    def p1_phase_statistics():
        period=request.args.get('period','24h')
        if period not in ('24h','day'):
            return jsonify(ok=False,error='period must be 24h or day'),400
        try:
            response=jsonify(get_payload(period,request.args.get('refresh')=='1'))
            response.headers['Cache-Control']='no-store'
            return response
        except Exception:
            return jsonify(ok=False,error='A fázisterhelési statisztika most nem érhető el.'),503
