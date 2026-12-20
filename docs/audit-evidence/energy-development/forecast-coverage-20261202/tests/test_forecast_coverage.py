import unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
import energy_workbench_provider as module
from energy_forecast import project

class Cursor:
 def __init__(self,db):self.db=db
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def execute(self,sql,params=()):self.sql=sql;self.params=params;self.db.calls.append((sql,params))
 def fetchmany(self,n):
  if 'select e.id entity_id' in self.sql:
   return [dict(entity_id=220,role='production',display_name='PV',platform='growatt'),dict(entity_id=9,role='consumption',display_name='Load',platform='zigbee')]
  if 'from hc.measurement' in self.sql:
   if self.db.excess:return [self.db.rows[0]]*40001
   return [row for row in self.db.rows if self.params[1]<=row['ts']<=self.params[2]]
  return []
class Connection:
 def __init__(self,clock):
  self.calls=[];self.excess=False;anchor=clock.replace(minute=0,second=0,microsecond=0)
  self.rows=[dict(entity_id=220,key='energy_today_kwh',ts=anchor-timedelta(hours=76)+timedelta(minutes=10+30*i),v_num=i*.1) for i in range(160)]
 def __enter__(self):return self
 def __exit__(self,*args):pass
 def execute(self,*args):pass
 def cursor(self):return Cursor(self)
class CoverageTests(unittest.TestCase):
 def run_provider(self,minute=15,date='2026-12-02T22:00:00+00:00',transform=None):
  now=datetime.fromisoformat(date).replace(minute=minute);db=Connection(now)
  if transform:transform(db)
  records=[]
  def capture(rows,**options):records.extend(rows);return project(rows,**options)
  with patch.object(module,'project',capture):result=module.ForecastProvider(lambda:db,clock=lambda:now)()
  return now,db,records,result
 def test_72_unique_completed_rolling_hours(self):
  now,db,rows,f=self.run_provider();self.assertEqual(len(rows),72);self.assertEqual(len({r['start'] for r in rows}),72)
  self.assertEqual(min(datetime.fromisoformat(r['start']) for r in rows),now.replace(minute=0)-timedelta(hours=72))
  self.assertEqual(max(datetime.fromisoformat(r['end']) for r in rows),now.replace(minute=0))
 def test_no_query_reads_future(self):
  now,db,rows,f=self.run_provider()
  for sql,params in db.calls:
   if 'from hc.measurement' in sql or 'from hc.utility_p1_sample_with_provenance' in sql:self.assertLessEqual(params[-1],now)
 def test_counter_right_anchor_recovers_hour_end(self):
  now,db,rows,f=self.run_provider();end=now.replace(minute=0);row=next(r for r in rows if datetime.fromisoformat(r['end'])==end)
  self.assertAlmostEqual(row['production']['coverage'],1);self.assertAlmostEqual(row['production']['kwh'],.2,places=5)
 def test_no_future_anchor_manufactured_before_its_receipt(self):
  now,db,rows,f=self.run_provider(minute=5);row=next(r for r in rows if datetime.fromisoformat(r['end'])==now.replace(minute=0))
  self.assertLess(row['production']['coverage'],.9)
 def test_all_24_pv_slots_supported_by_retrospective_anchors(self):
  self.assertTrue(all(row['production'] is not None for row in self.run_provider()[3]['slots']))
 def test_empty_pv_does_not_become_zero(self):
  f=self.run_provider(transform=lambda db:db.rows.clear())[3];self.assertTrue(all(row['production'] is None for row in f['slots']))
 def test_all_consumer_measurements_excluded(self):
  db=self.run_provider()[1]
  for sql,params in db.calls:
   if 'from hc.measurement' in sql:self.assertEqual(params[0],[220]);self.assertIn("meta->>'retained'",sql)
 def test_query_row_limit_kept(self):
  with self.assertRaisesRegex(ValueError,'row_limit'):self.run_provider(transform=lambda db:setattr(db,'excess',True))
 def test_dst_does_not_duplicate_hours(self):
  for date in ['2026-03-29T22:00:00+00:00','2026-10-25T22:00:00+00:00']:
   self.assertEqual(len({row['start'] for row in self.run_provider(date=date)[2]}),72)
 def test_history_window_excludes_in_progress_hour(self):
  now,db,rows,f=self.run_provider();self.assertEqual(f['history_window']['end'],now.replace(minute=0).isoformat())

if __name__=='__main__':unittest.main()
