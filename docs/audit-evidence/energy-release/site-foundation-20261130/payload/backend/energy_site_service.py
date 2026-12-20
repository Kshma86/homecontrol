"""Bounded, read-only common physical intervals from immutable site samples."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from energy_balance import energy_balance, SCHEMA
from energy_sample_contract import utc
from energy_site_contract import SiteConfiguration

MAX_ROWS = 100000


def period_bounds(window, now):
    local = utc(now).astimezone(ZoneInfo('Europe/Budapest'))
    if window not in ('day', 'month', 'year'):
        raise ValueError('window must be day, month or year')
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if window in ('month', 'year'):
        start = start.replace(day=1)
    if window == 'year':
        start = start.replace(month=1)
    return start.astimezone(timezone.utc), utc(now)


def counter_intervals(samples, config, role, start, end):
    """Edges retain actual physical times. Never bridge gaps/context/reset."""
    from energy_counter import advance_counter, empty_counter_state, edge_interval
    state=empty_counter_state();intervals=[]
    for raw in samples:
        state,edge=advance_counter(raw,config,role,state,now=end)
        if edge:
            interval=edge_interval(edge,start,end)
            if interval:intervals.append(interval)
    return intervals,{k:state[k] for k in ('excluded_samples','unknown_origin','unknown_time')}


def intersect_intervals(channels):
    """Linear sweep of non-overlapping per-channel edges; no scalar overlap guess."""
    roles = tuple(channels)
    indexes = {role:0 for role in roles}
    intersections = []
    while roles and all(indexes[r] < len(channels[r]) for r in roles):
        edges = {r:channels[r][indexes[r]] for r in roles}
        left, right = max(e[0] for e in edges.values()), min(e[1] for e in edges.values())
        if left < right:
            intersections.append((left, right, {r:edges[r][2]*Decimal(str(right-left)) for r in roles}))
        for role in roles:
            if edges[role][1] == right:
                indexes[role] += 1
    return intersections


def common_balance(config, intervals, requested_start, requested_end, *, barriers=()):
    """Report the latest contiguous common run, explicitly partial if truncated."""
    doc = config.document
    runs = []
    for left, right, values in intersect_intervals(intervals):
        if not runs or runs[-1]['end'] != left or left in barriers:
            runs.append(dict(start=left, end=right, values=dict(values)))
        else:
            runs[-1]['end'] = right
            for role, value in values.items():
                runs[-1]['values'][role] += value
    if not runs:
        return dict(input=None, balance=energy_balance(None), start=None, end=None,
                    coverage_seconds=0, partial=True, common_run_count=0)
    run = runs[-1]
    start, end = run['start'], run['end']
    data = dict(schema=SCHEMA, unit='kWh', start=start, end=end, topology=doc['topology'],
                boundary_id=doc['boundary_id'], configuration_version=doc['revision'], channels={})
    for role, value in run['values'].items():
        data['channels'][role] = dict(value=float(value), unit='kWh', start=start, end=end,
            covered_seconds=end-start, origin='measured', time_basis='physical',
            boundary_id=doc['boundary_id'], configuration_version=doc['revision'])
    return dict(input=data, balance=energy_balance(data), start=start, end=end, coverage_seconds=end-start,
                partial=start != requested_start.timestamp() or end != requested_end.timestamp(), common_run_count=len(runs))


class EnergySiteService:
    def __init__(self, fetch_all, *, now=None, enabled=False, aggregation_enabled=False):
        self.fetch_all = fetch_all
        self.now = now or (lambda:datetime.now(timezone.utc))
        self.enabled = enabled
        self.aggregation_enabled = aggregation_enabled

    def build(self, *, window='day'):
        start, end = period_bounds(window, self.now())
        result = dict(schema='hc.energy.site.balance.v1', ok=True, window=window, generated_at=end.isoformat(),
            requested=dict(start=start.isoformat(), end=end.isoformat(), seconds=(end-start).total_seconds()),
            state='disabled', configuration=None, house=None, grid=None, quality={}, allocation_estimated=True)
        if not self.enabled:
            return result
        rows = self.fetch_all('''select configuration,configuration_sha256 from hc.energy_site_revision
          where effective_from <= %s order by effective_from desc limit 1''', (end,))
        if not rows:
            result['state'] = 'unconfigured'
            return result
        config = SiteConfiguration.parse(rows[0]['configuration'])
        if config.digest != rows[0]['configuration_sha256']:
            raise ValueError('Stored site revision digest mismatch')
        doc = config.document
        result['configuration'] = {k:doc[k] for k in ('revision', 'effective_from', 'boundary_id', 'topology')}
        result['configuration']['channels'] = doc['channels']
        if self.aggregation_enabled and window in ('month','year'):
            from energy_site_aggregate_service import aggregate_period
            return aggregate_period(self.fetch_all,config,result,start,end)
        selected = list(doc['channels'].values())
        # Fixed-size query; no unbounded yearly raw history or silent truncation.
        samples = self.fetch_all('''select sample from hc.energy_site_sample
          where revision=%s and configuration_sha256=%s and boundary_id=%s
            and received_at >= %s and received_at <= %s
            and ((source_id=%s and metric=%s) or (source_id=%s and metric=%s) or (source_id=%s and metric=%s))
          order by received_at,sample_id limit %s''',
          (doc['revision'],config.digest,doc['boundary_id'],max(start-timedelta(hours=2),utc(doc['effective_from'])),end,
           *(v for c in selected for v in (c['source_id'],c['metric'])),MAX_ROWS+1))
        if len(samples) > MAX_ROWS:
            result.update(state='sample_limit_exceeded', ok=False)
            return result
        edges = {}
        for role in doc['channels']:
            edges[role], result['quality'][role] = counter_intervals([r['sample'] for r in samples],config,role,start,end)
        result['house'] = common_balance(config,edges,start,end)
        result['grid'] = common_balance(config,{r:edges[r] for r in ('grid_import','grid_export')},start,end)
        result['state'] = 'available' if result['house']['balance']['house_kwh'] is not None else 'insufficient_evidence'
        return result
