"""Independent, read-only estimate from saved power points inside the pinned interval."""
import json,os,math
from datetime import datetime
from db_runtime import DatabaseRuntime
from psycopg.rows import dict_row
from energy_history_service import hourly_energy, POWER_GAP
from energy_consumer_simulation import fingerprint

start=datetime.fromisoformat('2026-12-03T10:15:00+00:00')
end=datetime.fromisoformat('2026-12-03T10:45:00+00:00')
with DatabaseRuntime(os.environ['DATABASE_URL']).conn(dict_row) as conn:
 conn.execute('set transaction isolation level repeatable read read only')
 conn.execute("set local statement_timeout='3s'")
 rows=conn.execute('select ts,v_num,meta from hc.measurement where entity_id=%s and key=%s and ts>=%s and ts<=%s order by ts limit 40001',(123,'power_w',start,end)).fetchall()
 counters=conn.execute('select ts,v_num from hc.measurement where entity_id=%s and key=%s and ts>=%s and ts<=%s order by ts limit 100',(123,'energy_kwh','2026-12-03T06:00:00Z',end)).fetchall()
 if len(rows)>40000:raise ValueError('row_limit')
 stamps=[r['ts'] for r in rows]
 assert len(stamps)==len(set(stamps))
 assert all(type(r['meta']) is dict and r['meta'].get('retained') is False and r['meta'].get('topic_base') for r in rows)
 assert len({r['meta']['topic_base'] for r in rows})==1
 assert all(r['v_num'] is not None and math.isfinite(float(r['v_num'])) and float(r['v_num'])>=0 for r in rows)
 covered=[]
 values,coverage,resets=hourly_energy(rows,start.timestamp(),end.timestamp(),counter=False,max_gap=POWER_GAP,bucket_count=1,coverage_seconds=covered)
 span=covered[0]
 result=dict(ok=True,entity_id=123,period=dict(start=start.isoformat(),end=end.isoformat()),
   source='saved_power_w_points',method='existing_hourly_energy_left_hold_between_observed_points',
   not_stored_energy_calc_kwh=True,estimated=True,read_only=True,rows=len(rows),
   first=stamps[0].isoformat(),last=stamps[-1].isoformat(),
   minimum_w=min(float(r['v_num']) for r in rows),maximum_w=max(float(r['v_num']) for r in rows),
   maximum_gap_seconds=max((b-a).total_seconds() for a,b in zip(stamps,stamps[1:])),
   max_allowed_gap_seconds=POWER_GAP,known_energy_kwh=values[0],covered_seconds=span,
   coverage_ratio=span/(end-start).total_seconds(),partial=span<(end-start).total_seconds(),
   average_power_w=values[0]*3600000/span if span else None,
   outside_period_anchors_used=False,missing_edges_filled=False,
   power_rows_sha256=fingerprint([dict(ts=r['ts'].isoformat(),watts=r['v_num'],meta=r['meta']) for r in rows]),
   preceding_native_counters=[dict(ts=r['ts'].isoformat(),kwh=r['v_num']) for r in counters],
   task_execution_verified=False,actual_savings_kwh=None,physical_time_verified=False,
   can_issue_energy_commands=False,production_changed=False)
 print(json.dumps(result,allow_nan=False))
