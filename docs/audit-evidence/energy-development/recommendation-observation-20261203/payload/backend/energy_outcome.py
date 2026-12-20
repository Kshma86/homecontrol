"""Recorded consumer energy for a pinned run interval, without causal savings."""
from decimal import Decimal,InvalidOperation
from energy_consumer_simulation import instant


def summarize(rows,*,start,end):
    left,right=instant(start),instant(end)
    if not 0<(right-left).total_seconds()<=21600 or len(rows)>40000:raise ValueError('outcome_period_or_row_limit')
    anchor=None;total=Decimal(0);seconds=0.;issues=[];topic=None
    counts={}
    for row in rows:
        key=row['ts'].isoformat() if hasattr(row['ts'],'isoformat') else row['ts']
        stamp=instant(key);counts[stamp]=counts.get(stamp,0)+1
    previous=None
    for row in rows:
        stamp=instant(row['ts'].isoformat() if hasattr(row['ts'],'isoformat') else row['ts'])
        if not left<=stamp<=right:raise ValueError('outcome_row_outside_period')
        if previous is not None and stamp<previous:raise ValueError('outcome_rows_not_ordered')
        previous=stamp
        if counts[stamp]>1:anchor=None;issues.append('duplicate_timestamp');continue
        meta=row.get('meta')
        if not isinstance(meta,dict) or meta.get('retained') is not False or not meta.get('topic_base'):
            anchor=None;issues.append('unverified_or_retained_row');continue
        try:
            value=Decimal(str(row['v_num']))
            if not value.is_finite() or not 0<=value<=Decimal('1000000000000'):raise InvalidOperation
        except (InvalidOperation,ValueError):anchor=None;issues.append('invalid_counter');continue
        if topic is not None and meta['topic_base']!=topic:anchor=None;issues.append('source_changed')
        topic=meta['topic_base']
        if anchor:
            duration=(stamp-anchor[0]).total_seconds()
            if not 0<duration<=7200:issues.append('counter_gap_or_duplicate')
            elif value<anchor[1]:issues.append('counter_reset')
            else:total+=value-anchor[1];seconds+=duration
        anchor=(stamp,value)
    return dict(schema='hc.energy.consumer.outcome.evidence.v1',period=dict(start=start,end=end),
                known_energy_kwh=float(total) if seconds else None,covered_seconds=seconds,
                partial=seconds<(right-left).total_seconds(),rows=len(rows),issues=sorted(set(issues)),
                method='saved_consumer_counter_differences',physical_time_verified=False,
                causal_savings_verified=False)


class ConsumptionEvidence:
    def __init__(self,connection,clock):self.connection=connection;self.clock=clock
    def __call__(self,entity,start,end,*,metric_key='energy_kwh'):
        if metric_key not in ('energy_kwh','energy_calc_kwh'):raise ValueError('outcome_metric')
        if not 0<(instant(end)-instant(start)).total_seconds()<=21600:raise ValueError('outcome_period_or_row_limit')
        if instant(end)>instant(self.clock()):return dict(known_energy_kwh=None,partial=True,reason='run_period_not_completed')
        with self.connection() as conn:
            conn.execute('set transaction isolation level repeatable read read only')
            conn.execute("set local statement_timeout='3s'")
            rows=conn.execute("select ts,v_num,meta from hc.measurement where entity_id=%s and key=%s and ts>=%s and ts<=%s order by ts limit 40001",(entity,metric_key,instant(start),instant(end))).fetchall()
        return summarize(rows,start=start,end=end)
