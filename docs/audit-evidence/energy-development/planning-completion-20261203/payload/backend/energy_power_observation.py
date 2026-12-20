"""A separate, labelled estimate from saved power samples; no counter fallback."""
from collections import Counter
from decimal import Decimal, InvalidOperation
from energy_consumer_simulation import instant

MAX_GAP_SECONDS=60
MAX_POWER_W=1000000


def summarize_power(rows, *, start, end, max_gap_seconds=MAX_GAP_SECONDS):
    if type(max_gap_seconds) is not int or not 1<=max_gap_seconds<=600:raise ValueError("power_gap_policy")
    left,right=instant(start),instant(end)
    if not 0<(right-left).total_seconds()<=21600 or len(rows)>40000:
        raise ValueError('power_observation_period_or_row_limit')
    stamps=[instant(r['ts'].isoformat() if hasattr(r['ts'],'isoformat') else r['ts']) for r in rows]
    counts=Counter(stamps)
    if any(not left<=t<=right for t in stamps):raise ValueError('power_observation_row_outside_period')
    if stamps!=sorted(stamps):raise ValueError('power_observation_rows_not_ordered')
    total=Decimal(0);covered_us=0;previous=None;issues=set()
    for row,stamp in zip(rows,stamps):
        if counts[stamp]>1:
            previous=None;issues.add('duplicate_timestamp');continue
        meta=row.get('meta')
        if (type(meta) is not dict or meta.get('retained') is not False
                or type(meta.get('topic_base')) is not str or not meta['topic_base']):
            previous=None;issues.add('unverified_or_retained_row');continue
        try:
            if isinstance(row['v_num'],bool):raise InvalidOperation
            watts=Decimal(str(row['v_num']))
            if not watts.is_finite() or not 0<=watts<=MAX_POWER_W:raise InvalidOperation
        except (InvalidOperation,ValueError,TypeError):
            previous=None;issues.add('invalid_power');continue
        topic=meta['topic_base']
        if previous is not None:
            before,power,source=previous
            delta=stamp-before
            microseconds=(delta.days*86400+delta.seconds)*1000000+delta.microseconds
            if source!=topic:issues.add('source_changed')
            elif not 0<microseconds<=max_gap_seconds*1000000:issues.add('power_sample_gap')
            else:
                # Zero-order hold only BETWEEN two valid observed samples.
                # No filling period edges, interpolation or scaling to a full run.
                total+=power*Decimal(microseconds)/Decimal(3600000000000)
                covered_us+=microseconds
        previous=(stamp,watts,topic)
    return dict(known_energy_kwh=float(total) if covered_us else None,
        covered_seconds=covered_us/1000000,rows=len(rows),issues=sorted(issues),
        method='left_hold_between_saved_power_samples',max_gap_seconds=max_gap_seconds)


class PowerObservation:
    def __init__(self,connection,clock):self.connection=connection;self.clock=clock
    def __call__(self,entity,start,end):
        if not 0<(instant(end)-instant(start)).total_seconds()<=21600:
            raise ValueError('power_observation_period_or_row_limit')
        if instant(end)>instant(self.clock()):return dict(reason='run_period_not_completed')
        with self.connection() as conn:
            conn.execute('set transaction isolation level repeatable read read only')
            conn.execute("set local statement_timeout='3s'")
            mapping=conn.execute("select d.platform,array(select metric_key from hc.entity_metric where entity_id=e.id and metric_key in ('power','power_w')) as keys from hc.entity e join hc.device d on d.id=e.device_id where e.id=%s",(entity,)).fetchone()
            if not mapping or len(mapping['keys'])!=1:return dict(reason='power_mapping_missing_or_ambiguous',known_energy_kwh=None,covered_seconds=0,rows=0,issues=['power_mapping_missing_or_ambiguous'])
            metric=mapping['keys'][0];gap=600 if mapping['platform']=='zigbee' else 60
            rows=conn.execute("select ts,v_num,meta from hc.measurement where entity_id=%s and key=%s and ts>=%s and ts<=%s order by ts limit 40001",(entity,metric,instant(start),instant(end))).fetchall()
        return dict(summarize_power(rows,start=start,end=end,max_gap_seconds=gap),source_metric_key=metric,mapping_basis='current_configured_single_power_metric',historical_mapping_verified=False)
