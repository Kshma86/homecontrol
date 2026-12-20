"""Bounded retrospective read of the latest stored local midnight; no worker imports."""
import json,subprocess
from pathlib import Path
work=Path('/tmp/hc-utility-periods-work-20261201')
code='''import datetime,hashlib,json,os,sys
from collections import Counter
from zoneinfo import ZoneInfo
import psycopg
from psycopg.rows import dict_row
sys.path.insert(0,'/app')
from electricity_saldo_service import COLUMNS,REAL,counter_rows,point,daily_balance,midnight
from energy_monitor_service import EnergyMonitorService,configuration
zone=ZoneInfo('Europe/Budapest');now=datetime.datetime.now(datetime.timezone.utc);start=midnight(now.astimezone(zone).date());end=start+datetime.timedelta(minutes=10)
assert end<now,'midnight_window_not_complete'
with psycopg.connect(os.environ['DATABASE_URL'],row_factory=dict_row,connect_timeout=4) as conn:
 conn.set_read_only(True)
 with conn.cursor() as cur:
  cur.execute('SET LOCAL statement_timeout=7000')
  cur.execute('show transaction_read_only');assert cur.fetchone()['transaction_read_only']=='on'
  cur.execute(f'select {COLUMNS} from hc.utility_p1_sample_with_provenance where {REAL} and received_at>=%s and received_at<=%s order by received_at,sample_id limit 1001',(start-datetime.timedelta(seconds=360),end))
  rows=cur.fetchall();assert len(rows)<1001,'bounded_sample_limit'
  reconstructed=counter_rows(rows);closing=point(reconstructed[-1]) if reconstructed else None;balance=daily_balance(rows,start,closing)
  def fetch(sql,params):
   assert sql.lstrip().lower().startswith('select'),'read_only_queries_required';cur.execute(sql,params);return cur.fetchall()
  monitor=EnergyMonitorService(fetch,config=configuration(),now=end).build()
  cur.execute('show transaction_read_only');assert cur.fetchone()['transaction_read_only']=='on'
  result=dict(ok=True,checked_at=now.isoformat(),scope='retrospective_current_configuration_stored_midnight_window',local_day=start.astimezone(zone).date().isoformat(),boundary_utc=start.isoformat(),cutoff_utc=end.isoformat(),stored_p1_rows=len(rows),before_midnight_rows=sum(r['received_at']<start for r in rows),after_midnight_rows=sum(r['received_at']>=start for r in rows),p1_origin_counts=dict(Counter(r.get('origin') or 'unknown' for r in rows)),p1_daily={k:balance.get(k) for k in ('balance_kwh','import_kwh','export_kwh','estimated','partial','reason','start','end','observed_start','observed_end')},estimated_monitor={k:monitor.get(k) for k in ('state','available','estimated','partial','physical_balance_verified','sample_counts','period','channels_kwh','house_kwh','excluded')},read_only_transaction_verified=True,live_midnight_observation=False,physical_balance_verified=False,production_changed=False)
print(json.dumps(result,allow_nan=False))
'''
p=subprocess.run(['docker','exec','-i','homecontrol-backend','python','-B','-'],input=code.encode(),capture_output=True,timeout=45)
if p.returncode:print(json.dumps({'ok':False,'phase':'read_only_midnight_probe','error_tail':p.stderr.decode()[-1500:]}));raise SystemExit(p.returncode)
r=json.loads(p.stdout);(work/'real-midnight.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
