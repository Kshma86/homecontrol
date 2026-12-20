import copy,unittest
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from flask import Flask
from energy_tariff_model import _hash
from energy_tariff_annual import DAY_SCHEMA,ALGORITHM
from energy_daily_coverage import DailyCoverage,summarize_record
from energy_workbench_api import workflow
NOW=datetime(2026,12,3,9,tzinfo=timezone.utc)
DAY='2026-12-02T00:00:00Z';END='2026-12-03T00:00:00Z'
def record(seconds=86400,value='1'):
 end=(datetime.fromisoformat(DAY.replace('Z','+00:00'))+timedelta(seconds=seconds)).isoformat().replace('+00:00','Z')
 doc=dict(schema=DAY_SCHEMA,algorithm=ALGORITHM,source_id='esp-p1-1',bucket_start=DAY,bucket_end=END,scan_start='2026-12-01T23:54:00Z',input_sha256='a'*64,rows_examined=2,issues={},segments=[dict(start=DAY,end=end,import_kwh=value,export_kwh='0',left_import='100',right_import=str(Decimal(100)+Decimal(value)),left_export='0',right_export='0',context_sha256='b'*64)])
 return dict(source_id='esp-p1-1',bucket_start=datetime.fromisoformat(DAY.replace('Z','+00:00')),artifact_sha256=_hash(doc),document=doc,created_at=NOW)
class Result:
 def __init__(self,rows):self.rows=rows
 def fetchmany(self,n):return self.rows[:n]
class Connection:
 def __init__(self,rows):self.rows=rows;self.calls=[]
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def execute(self,sql,params=()):
  self.calls.append((sql,params))
  if sql.startswith('set '):return Result([])
  if sql.startswith('select bucket_start,count'):
   source,left,right=params;groups={}
   for row in self.rows:
    if row['source_id']==source and left<=row['bucket_start']<right:groups.setdefault(row['bucket_start'],[]).append(row)
   return Result([dict(bucket_start=key,variants=len(rows),artifact_sha256=rows[0]['artifact_sha256'] if len(rows)==1 else None) for key,rows in sorted(groups.items())])
  if sql.startswith('select d.*'):
   times,hashes,source=params;pins=set(zip(times,hashes));return Result([row for row in self.rows if row['source_id']==source and (row['bucket_start'],row['artifact_sha256']) in pins])
  raise AssertionError('unexpected query')
class DailyTests(unittest.TestCase):
 def read(self,rows,now=NOW,days=1,source=None):
  db=Connection(rows);return DailyCoverage(lambda:db,clock=lambda:now)(days=days,source=source),db
 def test_full_saved_day(self):
  row=self.read([record()])[0]['days'][0];self.assertEqual(row['state'],'complete');self.assertEqual(row['known_import_kwh'],'1');self.assertEqual(row['coverage_ratio'],1)
 def test_partial_is_not_scaled_to_whole_day(self):
  row=self.read([record(3600)])[0]['days'][0];self.assertEqual(row['state'],'partial');self.assertEqual(row['known_import_kwh'],'1');self.assertEqual(row['covered_seconds'],'3600')
 def test_known_zero_remains_zero(self):self.assertEqual(self.read([record(value='0')])[0]['days'][0]['known_import_kwh'],'0')
 def test_missing_is_not_zero(self):
  row=self.read([])[0]['days'][0];self.assertEqual(row['state'],'missing');self.assertIsNone(row['known_import_kwh'])
 def test_first_hour_waits_for_collection_grace(self):self.assertEqual(self.read([],now=NOW.replace(hour=0,minute=30))[0]['days'][0]['state'],'awaiting_collection')
 def test_current_day_never_included(self):self.assertEqual(self.read([])[0]['period']['end'],END)
 def test_empty_saved_report_is_distinct_from_missing(self):
  row=record();row['document']['segments']=[];row['artifact_sha256']=_hash(row['document']);day=self.read([row])[0]['days'][0];self.assertEqual(day['state'],'empty');self.assertIsNone(day['known_import_kwh'])
 def test_ambiguous_day_never_picks_newest(self):
  row=self.read([record(value='1'),record(value='2')])[0]['days'][0];self.assertEqual(row['state'],'ambiguous');self.assertIsNone(row['artifact_sha256']);self.assertIsNone(row['known_import_kwh'])
 def test_hash_corruption_is_invalid(self):
  row=record();row['artifact_sha256']='f'*64;self.assertEqual(self.read([row])[0]['days'][0]['state'],'invalid')
 def test_source_rows_not_mixed(self):
  self.assertEqual(self.read([record()],source='ada-1')[0]['days'][0]['state'],'missing')
 def test_days_must_be_bounded_integer(self):
  for days in [0,32,True,1.5]:
   with self.assertRaises(ValueError):self.read([],days=days)
 def test_unknown_source_is_rejected(self):
  with self.assertRaises(ValueError):self.read([],source='other')
 def test_only_readonly_summary_and_exact_pin_queries(self):
  result,db=self.read([record()]);self.assertIn('repeatable read read only',db.calls[0][0]);self.assertTrue(all('hc.utility_p1_sample' not in sql for sql,p in db.calls));self.assertFalse(any(sql.lower().startswith(('insert','update','delete')) for sql,p in db.calls));self.assertFalse(result['can_collect'])
 def test_31_days_and_dst_use_utc_days(self):
  result,_=self.read([],now=datetime(2026,10,26,12,tzinfo=timezone.utc),days=31);self.assertEqual(len(result['days']),31);self.assertEqual(len({row['day'] for row in result['days']}),31)
 def test_cross_midnight_segment_is_excluded_not_prorated(self):
  row=record(3600);part=row['document']['segments'][0];part['start']='2026-12-01T23:59:50Z';row['artifact_sha256']=_hash(row['document']);day=self.read([row])[0]['days'][0];self.assertEqual(day['state'],'empty');self.assertEqual(day['boundary_edges_excluded'],1);self.assertIsNone(day['known_import_kwh'])
 def test_summary_counts_days_exactly(self):
  report,_=self.read([record(3600)],days=7);self.assertEqual(sum(report['summary'].values()),7);self.assertEqual(report['summary']['partial'],1);self.assertEqual(report['summary']['missing'],6)
class ApiTests(unittest.TestCase):
 def client(self,daily=True,deny=False):
  app=Flask(__name__);db=Connection([record()])
  def actor(*args):
   if deny:raise PermissionError()
   return 'synthetic-operator'
  app.register_blueprint(workflow(None,None,None,None,actor,daily_coverage=DailyCoverage(lambda:db,clock=lambda:NOW) if daily else None))
  return app.test_client()
 def test_get_only_route(self):self.assertEqual(self.client().post('/api/energy-workbench/daily-coverage').status_code,405)
 def test_actual_get_reports_complete(self):
  response=self.client().get('/api/energy-workbench/daily-coverage?days=1');self.assertEqual(response.status_code,200);self.assertEqual(response.json['report']['days'][0]['state'],'complete');self.assertEqual(response.headers['Cache-Control'],'no-store')
 def test_unknown_query_rejected(self):self.assertEqual(self.client().get('/api/energy-workbench/daily-coverage?other=1').status_code,400)
 def test_duplicate_query_rejected(self):self.assertEqual(self.client().get('/api/energy-workbench/daily-coverage?days=1&days=2').status_code,400)
 def test_invalid_days_rejected(self):self.assertEqual(self.client().get('/api/energy-workbench/daily-coverage?days=1e2').status_code,400)
 def test_disabled_provider_is_explicit(self):self.assertFalse(self.client(daily=False).get('/api/energy-workbench/daily-coverage').json['available'])
 def test_authorization_boundary_kept(self):self.assertEqual(self.client(deny=True).get('/api/energy-workbench/daily-coverage').status_code,403)
if __name__=='__main__':unittest.main()
