"""Version-1 derived UTC hours; raw samples/configuration stay immutable."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, localcontext
import json

from energy_counter import advance_counter, empty_counter_state
from energy_provenance_storage import require_transaction

ALGORITHM_VERSION = 1
AGGREGATION_LOCK = 721950081


class AggregationBusy(RuntimeError):
    """Another transaction owns the derived-rollup maintenance lock."""


def try_aggregation_lock(cur):
    """Never wait for a replay; the caller can retain unprocessed raw evidence."""
    require_transaction(cur)
    cur.execute('select pg_try_advisory_xact_lock(%s)',(AGGREGATION_LOCK,))
    return cur.fetchone()[0]


def split_edge_hours(edge):
    left, stop = edge['left'], edge['right']
    duration = Decimal(str((stop-left).total_seconds()))
    result = []; allocated=Decimal(0)
    while left < stop:
        bucket = left.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0)
        right = min(stop,bucket+timedelta(hours=1))
        seconds = Decimal(str((right-left).total_seconds()))
        with localcontext() as context:
            context.prec = 100
            # Allocate the final residual instead of independently rounding all
            # fractions; the edge's original counter delta remains conserved.
            energy = edge['delta']-allocated if right==stop else edge['delta']*seconds/duration
            allocated += energy
        result.append(dict(bucket_start=bucket,first_at=left,last_at=right,coverage_seconds=seconds,
            energy_kwh=energy,run_token=edge['token'],last_received_at=edge['received_at']))
        left = right
    return result


def merge_hour(before, part):
    """Reference merge for replay tests; SQL uses the same additive operations."""
    if before is None:
        return dict(part,mixed_context=False,edge_count=1)
    if before['bucket_start'] != part['bucket_start']:
        raise ValueError('Different UTC buckets')
    merged = dict(before)
    merged.update(energy_kwh=before['energy_kwh']+part['energy_kwh'],
        coverage_seconds=before['coverage_seconds']+part['coverage_seconds'],
        first_at=min(before['first_at'],part['first_at']),last_at=max(before['last_at'],part['last_at']),
        last_received_at=max(before['last_received_at'],part['last_received_at']),
        mixed_context=before['mixed_context'] or before['run_token'] != part['run_token'],edge_count=before['edge_count']+1)
    if merged['coverage_seconds'] > 3600:
        raise ValueError('Overlapping coverage is not a valid hour')
    return merged


def aggregation_lock(cur):
    if not try_aggregation_lock(cur):
        raise AggregationBusy('Energy rollup is busy; retry the rebuild in a new transaction')


def aggregate_sample(cur, config, sample_id, raw):
    """Caller holds the aggregate lock and owns the parent sample transaction."""
    _aggregate_sample(cur, config, sample_id, raw)


def _aggregate_sample(cur, config, sample_id, raw, replay_states=None):
    require_transaction(cur)
    doc = config.document
    role = next((r for r,c in doc['channels'].items()
                 if c['source_id']==raw['source_id'] and c['metric']==raw['metric']),None)
    if role is None:
        return
    channel = doc['channels'][role]
    key = (doc['revision'],config.digest,doc['boundary_id'],channel['source_id'],channel['metric'],ALGORITHM_VERSION)
    if replay_states is None:
        cur.execute('''select cursor_state,last_received_at,last_sample_id,dirty from hc.energy_site_counter_rollup
          where revision=%s and configuration_sha256=%s and boundary_id=%s and source_id=%s and metric=%s and algorithm_version=%s
          for update''',key)
        row = cur.fetchone()
    else:
        # A rebuild has deleted this revision's cursors while holding the same
        # transaction lock as live aggregation. Only three channel cursors are
        # retained; repeatedly updating their SQL rows creates growing work in
        # one long transaction. Live writes still use the locked SQL cursor.
        row = replay_states.get(key)
    receipt = datetime.fromisoformat(raw['received_at'].replace('Z','+00:00'))
    state = row[0] if row else empty_counter_state()
    dirty = bool(row and row[3])
    if row and (receipt,str(sample_id)) <= (row[1],str(row[2])):
        # A late insert can change an already materialized edge. Never add it on
        # top of old contributions; quarantine the stream until ordered rebuild.
        dirty = True
    if dirty:
        # Keep quality counters current during quarantine, but publish no new
        # energy. Ordered replay remains the only way to clear the dirty flag.
        next_state, ignored = advance_counter(raw,config,role,state,sample_id=sample_id)
        edge = None
    else:
        next_state, edge = advance_counter(raw,config,role,state,sample_id=sample_id)
    if edge:
        for part in split_edge_hours(edge):
            cur.execute('''insert into hc.energy_site_hour_rollup
              (revision,configuration_sha256,boundary_id,source_id,metric,algorithm_version,bucket_start,
               energy_kwh,coverage_seconds,first_at,last_at,run_token,mixed_context,edge_count,last_received_at)
              values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::uuid,false,1,%s)
              on conflict(revision,source_id,metric,algorithm_version,bucket_start) do update set
                energy_kwh=hc.energy_site_hour_rollup.energy_kwh+excluded.energy_kwh,
                coverage_seconds=hc.energy_site_hour_rollup.coverage_seconds+excluded.coverage_seconds,
                first_at=least(hc.energy_site_hour_rollup.first_at,excluded.first_at),
                last_at=greatest(hc.energy_site_hour_rollup.last_at,excluded.last_at),
                mixed_context=hc.energy_site_hour_rollup.mixed_context or hc.energy_site_hour_rollup.run_token<>excluded.run_token,
                edge_count=hc.energy_site_hour_rollup.edge_count+1,
                last_received_at=greatest(hc.energy_site_hour_rollup.last_received_at,excluded.last_received_at)''',
                (*key,part['bucket_start'],part['energy_kwh'],part['coverage_seconds'],part['first_at'],part['last_at'],part['run_token'],part['last_received_at']))
    last_receipt,last_id = max((receipt,str(sample_id)),(row[1],str(row[2]))) if row else (receipt,str(sample_id))
    row = (next_state, last_receipt, last_id, dirty)
    if replay_states is None:
        _store_counter(cur, key, row)
    else:
        replay_states[key] = row


def _store_counter(cur, key, row):
    next_state, last_receipt, last_id, dirty = row
    cur.execute('''insert into hc.energy_site_counter_rollup
      (revision,configuration_sha256,boundary_id,source_id,metric,algorithm_version,cursor_state,last_received_at,last_sample_id,dirty)
      values(%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s::uuid,%s)
      on conflict(revision,source_id,metric,algorithm_version) do update set
        cursor_state=excluded.cursor_state,last_received_at=excluded.last_received_at,last_sample_id=excluded.last_sample_id,dirty=excluded.dirty''',
      (*key,json.dumps(next_state,sort_keys=True),last_receipt,last_id,dirty))


def rebuild_site_rollups(cur, config, *, batch_size=1000, max_rows=1000000):
    """Operator-only all-or-nothing replay; never deletes source evidence."""
    if type(batch_size) is not int or not 1 <= batch_size <= 5000 or type(max_rows) is not int or max_rows < 1:
        raise ValueError('Explicit bounded rebuild required')
    aggregation_lock(cur)
    doc=config.document
    params=(doc['revision'],config.digest,doc['boundary_id'],ALGORITHM_VERSION)
    cur.execute('delete from hc.energy_site_hour_rollup where revision=%s and configuration_sha256=%s and boundary_id=%s and algorithm_version=%s',params)
    cur.execute('delete from hc.energy_site_counter_rollup where revision=%s and configuration_sha256=%s and boundary_id=%s and algorithm_version=%s',params)
    selected=list(doc['channels'].values())
    cursor=None;count=0;replay_states={}
    while True:
        after_sql=' and (received_at,sample_id)>(%s,%s::uuid)' if cursor else ''
        cur.execute('''select sample_id,received_at,sample from hc.energy_site_sample
          where revision=%s and configuration_sha256=%s and boundary_id=%s
            and ((source_id=%s and metric=%s) or (source_id=%s and metric=%s) or (source_id=%s and metric=%s))'''
          +after_sql+' order by received_at,sample_id limit %s',
          (doc['revision'],config.digest,doc['boundary_id'],*(v for c in selected for v in (c['source_id'],c['metric'])),
           *((cursor[0],cursor[1]) if cursor else ()),batch_size))
        rows=cur.fetchall()
        if not rows:
            break
        if count+len(rows)>max_rows:
            raise ValueError('Rebuild row budget exceeded; roll back this transaction')
        for sample_id,received_at,raw in rows:
            _aggregate_sample(cur,config,sample_id,raw,replay_states)
        cur.execute('update hc.energy_site_sample set rollup_version=%s where sample_id=any(%s::uuid[])',
                    (ALGORITHM_VERSION,[str(r[0]) for r in rows]))
        cursor=(rows[-1][1],str(rows[-1][0]));count+=len(rows)
    # Publish the final channel cursors in the same all-or-nothing transaction
    # as hours and markers. Raw-only concurrent writers remain pending.
    for key, row in replay_states.items():
        _store_counter(cur, key, row)
    return dict(processed_samples=count,algorithm_version=ALGORITHM_VERSION,revision=doc['revision'])
