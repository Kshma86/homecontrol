"""Opt-in observation-based estimates; never physical EnergySample evidence.

The operator config is a separate release payload, absent by default. No DB writes.
Only the latest continuous intersection is reported; all allocations are estimates.
"""
import json
import math
from pathlib import Path
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from energy_site_service import period_bounds, intersect_intervals
from p1_provenance_contract import usable_utility_row, row_context, row_provenance

SCHEMA = 'hc.energy.monitor.balance.v1'
CONFIG_PATH = Path(__file__).with_name('energy_monitor_config.json')
CAP = 100000
ROLES = ('production', 'grid_import', 'grid_export')


def configuration(path=CONFIG_PATH):
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if (not isinstance(value, dict) or value.get('enabled') is not True
            or value.get('topology') != 'grid_pv_no_storage'
            or value.get('estimate_accepted') is not True
            or type(value.get('pv_entity_id')) is not int or value['pv_entity_id'] <= 0
            or any(not isinstance(value.get(k), str) or not value[k].strip()
                   for k in ('revision', 'boundary_id', 'p1_source_id', 'pv_topic'))):
        return None
    return value


def number(value):
    try:
        if isinstance(value, bool):
            return None
        result = Decimal(str(value))
        return result if result.is_finite() and result >= 0 and math.isfinite(float(result)) else None
    except (InvalidOperation, ValueError, TypeError, OverflowError):
        return None


def observed_balance(p1, pv, start, now):
    edges = {role: [] for role in ROLES}
    previous = {}
    # Barriers survive even when a new segment abuts the previous one.
    barriers = set()

    def clear(role, stamp):
        previous.pop(role, None)
        if isinstance(stamp, datetime):
            barriers.add(stamp.timestamp())

    def counter(role, stamp, value, context, limit):
        old = previous.get(role)
        previous[role] = (stamp, value, context, limit)
        if old is None:
            return
        a, b, identity, gap = old
        seconds = (stamp-a).total_seconds()
        if identity != context or seconds <= 0 or seconds > max(limit, gap) or value < b:
            barriers.add(stamp.timestamp())
            return
        left, right = max(start, a), min(stamp, now)
        if left < right:
            edges[role].append((left.timestamp(), right.timestamp(), (value-b)/Decimal(str(seconds))))

    excluded = {'p1': 0, 'pv': 0}
    for row in p1:
        stamp = row.get('received_at')
        fields = row.get('field_values') or {}
        evidence = dict(row, meter_serial_number=row.get('meter_serial_number') or fields.get('meter_serial_number'))
        if (not isinstance(stamp, datetime) or stamp.tzinfo is None or stamp > now
                or not usable_utility_row(evidence) or row_provenance(evidence)['origin'] != 'measured'):
            excluded['p1'] += 1
            for role in ROLES[1:]:
                clear(role, stamp)
            continue
        if row.get('continuity_break'):
            for role in ROLES[1:]:
                clear(role, stamp)
        for role, key in [('grid_import', 'active_import_energy_total'), ('grid_export', 'active_export_energy_total')]:
            if key not in fields:
                continue
            value = number(fields[key])
            if value is None or key in (row.get('invalid_fields') or []):
                clear(role, stamp)
                excluded['p1'] += 1
                continue
            context = row_context(evidence) + (fields.get('meter_serial_number'),)
            counter(role, stamp, value, context, 360 if row.get('recording_mode') in ('thinned', 'checkpoint') else 60)
    for row in pv:
        stamp, meta = row.get('ts'), row.get('meta') or {}
        value = number(row.get('v_num'))
        # Unknown legacy cloud origin is admitted only by this explicit estimate.
        # Explicit simulated/estimated/retained/replayed evidence still breaks it.
        if (not isinstance(stamp, datetime) or stamp.tzinfo is None or stamp > now or value is None
                or not isinstance(meta, dict) or any(meta.get(k) in (True, 'true', 1) for k in ('retained', 'replayed', 'simulated'))
                or meta.get('origin') not in (None, 'unknown', 'measured')
                or meta.get('invalid') in (True, 'true', 1) or bool(meta.get('invalid_fields'))
                or meta.get('unit') not in (None, 'kWh')):
            clear('production', stamp)
            excluded['pv'] += 1
            continue
        context = tuple(json.dumps(meta.get(k), sort_keys=True) for k in
                        ('origin', 'source_id', 'source', 'device_id', 'measurement_point', 'configuration_version', 'unit', 'topic', 'metric', 'entity_id'))
        counter('production', stamp, value, context, 7200)
    runs = []
    for left, right, values in intersect_intervals(edges):
        # A barrier inside another role's interval also splits the common run.
        if not runs or runs[-1]['end'] != left or left in barriers:
            runs.append(dict(start=left, end=right, values=dict(values)))
        else:
            runs[-1]['end'] = right
            for role, value in values.items():
                runs[-1]['values'][role] += value
    result = dict(state='insufficient_evidence', available=False, period=None, channels_kwh=None,
                  house_kwh=None, self_consumption_kwh=None, self_consumption_ratio=None,
                  self_sufficiency_ratio=None, grid_balance_kwh=None, excluded=excluded,
                  common_runs=len(runs), ratio_reason=None)
    if not runs:
        return result
    run = runs[-1]
    values = run['values']
    production, imported, exported = (values[r] for r in ROLES)
    if not all(math.isfinite(float(v)) for v in values.values()):
        result['state'] = 'inconsistent_counters'
        return result
    house, own = production+imported-exported, production-exported
    result.update(period=dict(start=run['start'], end=run['end'], partial=True,
                              covered_seconds=run['end']-run['start']),
                  channels_kwh={k: float(v) for k, v in values.items()},
                  grid_balance_kwh=float(exported-imported))
    if house < 0 or not math.isfinite(float(house)):
        result['state'] = 'inconsistent_counters'
        return result
    result.update(state='available', available=True, house_kwh=float(house))
    if own < 0 or own > house:
        result['ratio_reason'] = 'inconsistent_self_consumption'
    else:
        result.update(self_consumption_kwh=float(own),
                      self_consumption_ratio=float(own/production) if production else None,
                      self_sufficiency_ratio=float(own/house) if house else None,
                      ratio_reason='zero_denominator' if not production or not house else None)
    return result


class EnergyMonitorService:
    def __init__(self, fetch_all, *, config=None, now=None):
        self.fetch_all = fetch_all
        self.config = configuration() if config is None else config
        self.now = now or datetime.now(timezone.utc)

    def build(self):
        now = self.now
        start = period_bounds('day', now)[0]
        payload = dict(schema=SCHEMA, generated_at=now.isoformat(), window='day',
                       requested_start=start.isoformat(), estimated=True, partial=True,
                       physical_balance_verified=False, time_basis='common_receipt_observation_intervals',
                       state='disabled', available=False, configuration=None)
        config = self.config
        if not config:
            return payload
        payload['configuration'] = {k: config[k] for k in ('revision', 'boundary_id', 'topology')}
        # Explicit single inverter binding. Never sum plant + inverter duplicates.
        bound = self.fetch_all("""select e.id from hc.entity e join hc.device d on d.id=e.device_id
            where d.platform='growatt' and e.id=%s and e.topic_base=%s and e.is_active=true and d.is_active=true order by e.id limit 2""",
            (config['pv_entity_id'], config['pv_topic']))
        if len(bound) != 1:
            payload['state'] = 'binding_unavailable'
            return payload
        p1 = self.fetch_all("""select p.* from hc.utility_p1_sample_with_provenance p
            where source_id=%s and received_at >= %s and received_at <= %s
            order by received_at,sample_id limit 100001""",
            (config['p1_source_id'], start-timedelta(seconds=360), now))
        pv = self.fetch_all("""select ts,v_num,meta from hc.measurement
            where entity_id=%s and key='lifetime_energy_kwh' and ts >= %s and ts <= %s
            order by ts limit 100001""", (bound[0]['id'], start-timedelta(hours=2), now))
        payload['sample_counts'] = dict(p1=len(p1), pv=len(pv))
        if max(len(p1), len(pv)) > CAP:
            payload['state'] = 'sample_limit_exceeded'
            return payload
        payload.update(observed_balance(p1, pv, start, now))
        return payload
