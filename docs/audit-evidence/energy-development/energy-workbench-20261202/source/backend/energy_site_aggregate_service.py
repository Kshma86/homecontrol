"""Bounded yearly reads from complete, single-continuity UTC hours."""
from datetime import timedelta
from decimal import Decimal
from energy_sample_contract import utc

MAX_AGGREGATE_ROWS = 30000  # Three channels x at most 8785 UTC hours in this API.


def aggregate_period(fetch_all,config,result,start,end):
    from energy_site_service import common_balance
    doc=config.document
    selected=list(doc['channels'].items())
    completed_until=end.replace(minute=0,second=0,microsecond=0)
    # One statement/snapshot for dirty/pending state and all selected hours.
    # The partial index answers the unprocessed-prefix check without loading it.
    # Materialize the three stream states BEFORE expanding hours. Otherwise a
    # correlated pending-prefix probe can execute once per hour (26k/year),
    # repeatedly walking recently updated/dead entries in the partial index.
    rows=fetch_all('''with channels(role,source_id,metric) as (values(%s,%s,%s),(%s,%s,%s),(%s,%s,%s)),
      streams as materialized (
      select c.role,c.source_id,c.metric,s.revision,s.configuration_sha256,s.boundary_id,s.algorithm_version,s.cursor_state,s.dirty,
        exists(select 1 from hc.energy_site_sample p where p.revision=%s
          and p.source_id=c.source_id and p.metric=c.metric and p.rollup_version is distinct from 1
          and p.received_at<=%s) as unprocessed
      from channels c
      left join hc.energy_site_counter_rollup s on s.revision=%s and s.configuration_sha256=%s
        and s.boundary_id=%s and s.source_id=c.source_id and s.metric=c.metric and s.algorithm_version=1)
      select c.role,c.cursor_state,c.dirty,c.unprocessed,
        h.bucket_start,h.energy_kwh,h.coverage_seconds,h.first_at,h.last_at,h.run_token,h.mixed_context
      from streams c
      left join hc.energy_site_hour_rollup h on h.revision=c.revision and h.configuration_sha256=c.configuration_sha256
        and h.boundary_id=c.boundary_id and h.source_id=c.source_id and h.metric=c.metric and h.algorithm_version=c.algorithm_version
        and h.bucket_start>=%s and h.bucket_start+interval '1 hour'<=%s and h.last_received_at<=%s
      order by c.role,h.bucket_start limit %s''',
      (*(v for role,c in selected for v in (role,c['source_id'],c['metric'])),doc['revision'],end,
       doc['revision'],config.digest,doc['boundary_id'],start,completed_until,end,MAX_AGGREGATE_ROWS+1))
    result['aggregation']=dict(algorithm_version=1,resolution_seconds=3600,completed_until=completed_until.isoformat(),
        quality_scope='processed_samples_in_current_revision',source='hour_rollup',current_hour_included=False)
    if len(rows)>MAX_AGGREGATE_ROWS:
        result.update(state='aggregate_limit_exceeded',ok=False)
        return result
    edges={r:[] for r in doc['channels']};barriers={r:set() for r in doc['channels']};previous={};status={}
    for row in rows:
        role=row['role']
        state=row.get('cursor_state') or {}
        result['quality'][role]={k:state.get(k,0) for k in ('excluded_samples','unknown_origin','unknown_time')}
        status[role]=dict(unprocessed=bool(row.get('unprocessed')),dirty=bool(row.get('dirty')),
                          started=row.get('cursor_state') is not None)
        if row.get('unprocessed') or row.get('dirty') or row.get('bucket_start') is None or not state:
            continue
        left=utc(row['bucket_start']);right=left+timedelta(hours=1)
        seconds=Decimal(str(row['coverage_seconds']));energy=Decimal(str(row['energy_kwh']))
        if (row['mixed_context'] or not seconds.is_finite() or seconds!=3600 or not energy.is_finite() or energy<0
            or utc(row['first_at'])!=left or utc(row['last_at'])!=right or left<start or right>completed_until):
            continue
        old=previous.get(role)
        if old and old[0]==left and old[1]!=str(row['run_token']):
            barriers[role].add(left.timestamp())
        previous[role]=(right,str(row['run_token']))
        edges[role].append((left.timestamp(),right.timestamp(),energy/Decimal(3600)))
    result['aggregation']['streams']=status
    result['house']=common_balance(config,edges,start,end,barriers=set().union(*barriers.values()))
    result['grid']=common_balance(config,{r:edges[r] for r in ('grid_import','grid_export')},start,end,
        barriers=barriers['grid_import']|barriers['grid_export'])
    if any(s['dirty'] for s in status.values()):
        result['state']='aggregate_rebuild_required'
    elif any(s['unprocessed'] for s in status.values()):
        result['state']='aggregate_incomplete'
    else:
        result['state']='available' if result['house']['balance']['house_kwh'] is not None else 'insufficient_evidence'
    return result
