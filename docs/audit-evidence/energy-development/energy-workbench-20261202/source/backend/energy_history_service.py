"""Read-only hourly energy estimates; gaps and counter resets remain visible."""
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, DecimalException, localcontext
from zoneinfo import ZoneInfo
from energy_balance import energy_balance, history_balance_input
from p1_contract import SUPPORTED_RECORDING_VERSIONS
from p1_provenance_contract import utility_source_time
from p1_provenance_contract import usable_utility_row as usable_row, utility_row_context as row_context, utility_summary as provenance_summary

HOUR = 3600
COUNTER_GAP = 2 * HOUR
POWER_GAP = 15 * 60
P1_GAP = 60


def p1_hourly_energy(samples, start, end, *, bucket_count=None):
    """Use each counter's actual saved times; sparse patches never imply zeros.

    Full capture keeps the existing 60 s gap rule. Explicitly thinned counters
    permit their 300 s heartbeat plus one delivery interval. Recorder-provided
    discontinuities still break both counters, including an ingest restart.
    """
    count = bucket_count if bucket_count is not None else math.ceil((end - start) / HOUR)
    keys = ('active_import_energy_total', 'active_export_energy_total')
    energy = [[Decimal(0)] * count for _ in keys]
    coverage = [[0.0] * count for _ in keys]
    resets, covered_until, previous = [0, 0], [start, start], [None, None]
    last_context = None
    for row in samples:
        if not usable_row(row):
            previous, last_context = [None, None], None
            continue
        try:
            stamp, receipt = epoch(utility_source_time(row)), epoch(row['received_at'])
            if not math.isfinite(stamp) or not math.isfinite(receipt) or row['contract_version'] not in SUPPORTED_RECORDING_VERSIONS:
                previous, last_context = [None, None], None
                continue
        except (TypeError, ValueError, OverflowError):
            previous, last_context = [None, None], None
            continue
        identity = (row.get('meter_serial_number'), row.get('cosem_logical_device_name'), row_context(row))
        if row.get('continuity_break') or (last_context and
                (stamp < last_context[0] or receipt < last_context[1] or identity != last_context[2])):
            previous = [None, None]
        last_context = (stamp, receipt, identity)
        allowed_gap = 360 if row.get('recording_mode') in ('thinned','checkpoint') else P1_GAP
        for direction, key in enumerate(keys):
            if not row.get('import_stored' if direction == 0 else 'export_stored', True):
                continue
            raw = row.get(key)
            try:
                value = Decimal(raw) if isinstance(raw, str) and len(raw) <= 48 else None
                if key in (row.get('invalid_fields') or []) or value is None or not value.is_finite() or value < 0 or not math.isfinite(float(value)):
                    value = None
            except DecimalException:
                value = None
            old = previous[direction]
            previous[direction] = (stamp, receipt, identity, value, allowed_gap)
            if not old:
                continue
            left, old_receipt, old_identity, before, old_gap = old
            duration = stamp - left
            if not (0 < duration <= max(allowed_gap, old_gap) and 0 <= receipt-old_receipt <= max(allowed_gap, old_gap) and identity == old_identity):
                continue
            if before is None or value is None:
                continue
            if value < before:
                resets[direction] += int(stamp > start and left < end)
                continue
            try:
                with localcontext() as context:
                    context.prec = 60
                    change = value-before
                    if not math.isfinite(float(change)):
                        continue
                    a, stop = max(left, start, covered_until[direction]), min(stamp, end)
                    while a < stop:
                        index = int((a-start)//HOUR)
                        b = min(stop, start+(index+1)*HOUR)
                        energy[direction][index] += change*Decimal(str(b-a))/Decimal(str(duration))
                        coverage[direction][index] += b-a
                        covered_until[direction] = b
                        a = b
            except (DecimalException, OverflowError):
                continue
    return [dict(values_kwh=[round(float(value), 6) if seconds and math.isfinite(float(value)) else None
                            for value, seconds in zip(energy[i], coverage[i])],
                 coverage=[round(min(seconds/HOUR, 1), 4) for seconds in coverage[i]],
                 coverage_seconds=list(coverage[i]), counter_resets=resets[i]) for i in range(2)]


def epoch(value):
    return value.timestamp() if hasattr(value, 'timestamp') else float(value)


def hourly_energy(samples, start, end, *, counter, max_gap, divisor=1, bucket_count=None, coverage_seconds=None):
    """Split observed intervals at UTC hour boundaries; never fill missing tails."""
    count = bucket_count if bucket_count is not None else math.ceil((end - start) / HOUR)
    energy, coverage = [0.0] * count, [0.0] * count
    # Last sample wins at an identical timestamp. Invalid samples break continuity.
    points = {}
    for sample in samples:
        try:
            stamp = epoch(sample['ts'])
            if not math.isfinite(stamp):
                continue
        except (TypeError, ValueError, OverflowError):
            continue
        try:
            value = float(sample['v_num'])
            points[stamp] = value if math.isfinite(value) and value >= 0 else None
        except (TypeError, ValueError, OverflowError):
            points[stamp] = None
    points = sorted(points.items())
    resets = 0
    for (left, previous), (right, current) in zip(points, points[1:]):
        duration = right - left
        if previous is None or current is None or duration <= 0 or duration > max_gap:
            continue
        if counter and current < previous:
            resets += int(right > start and left < end)
            continue
        rate = (current - previous) / duration if counter else previous / divisor / 3600000
        a, stop = max(left, start), min(right, end)
        while a < stop:
            index = int((a - start) // HOUR)
            b = min(stop, start + (index + 1) * HOUR)
            energy[index] += rate * (b - a)
            coverage[index] += b - a
            a = b
    if coverage_seconds is not None:
        coverage_seconds[:] = coverage
    return ([round(value, 6) if seconds else None for value, seconds in zip(energy, coverage)],
            [round(min(seconds / HOUR, 1), 4) for seconds in coverage], resets)


class EnergyHistoryService:
    def __init__(self, fetch_all, *, now=None, power_divisors=None):
        self.fetch_all = fetch_all
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.power_divisors = power_divisors or {}

    def build(self, *, window='rolling'):
        if window not in ('rolling', 'day'):
            raise ValueError('window must be rolling or day')
        now = self.now().astimezone(timezone.utc)
        current_hour = now.replace(minute=0, second=0, microsecond=0)
        start = current_hour - timedelta(hours=23)
        end = now
        if window == 'day':
            midnight = now.astimezone(ZoneInfo('Europe/Budapest')).replace(hour=0, minute=0, second=0, microsecond=0)
            start = midnight.astimezone(timezone.utc)
            end = (midnight + timedelta(days=1)).astimezone(timezone.utc)
        count = int((end - start).total_seconds() / HOUR) if window == 'day' else 24
        devices = self.fetch_all("""
            select e.id entity_id,e.name entity_name,d.platform,d.location,
                   coalesce(nullif(wp.display_name,''),e.name) display_name,
                   case when d.platform='growatt' then 'production' else 'consumption' end role
            from hc.entity e join hc.device d on d.id=e.device_id
            left join hc.power_wall_policy wp on wp.entity_id=e.id
            where e.is_active=true and d.is_active=true and (
              ((d.platform in ('zigbee','tuya') or (d.platform='wifi' and d.manufacturer='Shelly')) and exists (
                select 1 from hc.entity_metric em where em.entity_id=e.id
                  and em.is_enabled=true and em.metric_key in ('power','power_w','energy_kwh'))
               and not exists (select 1 from hc.entity_metric em where em.entity_id=e.id
                  and em.metric_key in ('brightness','color','color_temp','contact','occupancy','motion','presence')))
              or (d.platform='growatt' and e.topic_base='homecontrol/tele/growatt/cloud'))
            order by e.id
        """)
        ids = [d['entity_id'] for d in devices]
        rows = self.fetch_all("""
            select entity_id,key,ts,v_num from hc.measurement
            where entity_id=any(%s) and ts >= %s and ts <= %s
              and key in ('energy_kwh','power_w','power','plant_energy_today_kwh','energy_today_kwh',
                          'solar_energy_today_kwh','output_power_w','plant_output_power_w')
              and coalesce(meta->>'retained','false') <> 'true'
            order by entity_id,key,ts
        """, (ids, start-timedelta(seconds=COUNTER_GAP), now)) if ids else []
        grouped = defaultdict(list)
        for row in rows:
            grouped[(row['entity_id'],row['key'])].append(row)
        names = Counter(d['display_name'].casefold() for d in devices)
        series = []
        for device in devices:
            entity_id, production = device['entity_id'], device['role']=='production'
            counter_keys = ('plant_energy_today_kwh','energy_today_kwh','solar_energy_today_kwh') if production else ('energy_kwh',)
            power_keys = ('output_power_w','plant_output_power_w') if production else ('power_w','power')
            key, use_counter = None, False
            values, coverage, resets = [None]*count, [0.0]*count, 0
            exact_coverage = [0.0]*count
            for keys, is_counter in ((counter_keys, True), (power_keys, False)):
                for candidate in keys:
                    samples = grouped[(entity_id,candidate)]
                    candidate_seconds = []
                    candidate_values, candidate_coverage, candidate_resets = hourly_energy(
                        samples,start.timestamp(),now.timestamp(),counter=is_counter,
                        max_gap=COUNTER_GAP if is_counter else POWER_GAP,
                        divisor=self.power_divisors.get(entity_id,1),bucket_count=count, coverage_seconds=candidate_seconds)
                    # Repeated drops identify a non-cumulative/resetting source;
                    # use the time-weighted power trace instead of adding rises.
                    if is_counter and candidate_resets > 1:
                        continue
                    if any(candidate_coverage):
                        key, use_counter = candidate, is_counter
                        values, coverage, resets = candidate_values, candidate_coverage, candidate_resets
                        exact_coverage = candidate_seconds
                        break
                if key:
                    break
            label = 'Growatt termelés' if production else device['display_name']
            if not production and names[device['display_name'].casefold()] > 1:
                label += f" ({device.get('location') or device['platform']} · {device['platform']})"
            series.append({'id':str(entity_id),'entity_id':entity_id,'label':label,'role':device['role'],
                'method':'counter_difference' if use_counter else 'power_integral' if key else 'missing',
                'source_key':key,'values_kwh':values,'coverage':coverage,'coverage_seconds':exact_coverage,'counter_resets':resets,
                'total_kwh':round(sum(value for value in values if value is not None),6) if any(c>0 for c in coverage) else None})
        p1_rows = self.fetch_all('''
            select received_at,source_time,source_timestamp,contract_version,invalid_fields,recording_mode,continuity_break,topic,
                   provenance_version,origin,source_id,configuration_version,authentication,principal_id,channel_id,
                   adapter_id,device_id,measurement_point,topology,origin_evidence,crc_validated,crc_evidence,data_path,retained,replayed,
                   field_values ? 'active_import_energy_total' import_stored,
                   field_values ? 'active_export_energy_total' export_stored,
                   field_values->>'active_import_energy_total' active_import_energy_total,
                   field_values->>'active_export_energy_total' active_export_energy_total,
                   field_values->>'meter_serial_number' meter_serial_number,
                   field_values->>'cosem_logical_device_name' cosem_logical_device_name
            from hc.utility_p1_sample_with_provenance
            where adapter_key='ada-1' and received_at >= %s and received_at <= %s
            order by received_at,sample_id
        ''', (start - timedelta(seconds=360), now))
        for direction, result in zip(('import', 'export'), p1_hourly_energy(p1_rows, start.timestamp(), now.timestamp(),bucket_count=count)):
            values = result['values_kwh']
            series.append(dict(id='p1-grid-' + direction, entity_id=None,
                               label='Hálózati vételezés · P1' if direction == 'import' else 'Hálózati visszatáplálás · P1',
                               role='grid_' + direction, method='counter_difference',
                               source_key='active_' + direction + '_energy_total', data_quality=provenance_summary(p1_rows),
                               total_kwh=round(sum(v for v in values if v is not None), 6) if any(c > 0 for c in result['coverage']) else None,
                               **result))
        payload = {'ok':True,'unit':'kWh','timezone':'Europe/Budapest','generated_at':now.isoformat(),
            'start':start.isoformat(),'end':end.isoformat(),'observed_until':now.isoformat(),
            'window':window,'bucket_seconds':HOUR,
            'hours':[(start+timedelta(hours=i)).isoformat() for i in range(count)],'series':series,
            'hour_ends':[(min(start+timedelta(hours=i+1),now) if start+timedelta(hours=i) <= now
                          else start+timedelta(hours=i+1)).isoformat() for i in range(count)],
            'includes_current_hour':True,'current_hour':current_hour.isoformat(),
            'counter_max_gap_seconds':COUNTER_GAP,'power_max_gap_seconds':POWER_GAP,
            'hourly_allocation_estimated':True,'scope':'monitored_consumers_and_grid',
            'p1_max_gap_seconds':P1_GAP,'p1_thinned_max_gap_seconds':360}
        payload['balance_input'] = history_balance_input(payload)
        payload['balance'] = energy_balance(payload['balance_input'])
        return payload
