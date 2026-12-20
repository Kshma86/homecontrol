import io
import json
import os
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from database_service import DatabaseService
from energy_tariff_collection import DayCollection,MAX_DAYS
from energy_tariff_collect_cli import main
from energy_tariff_annual_store import P1DayArtifacts,P1DayCollector
from energy_tariff_annual import AnnualError
from energy_tariff_model import _hash
from test_energy_tariff_annual import full_day,DAY,END
from test_energy_tariff_p1 import row,SOURCE
from test_energy_tariff_p1_provider import insert_row
from test_energy_tariff_store import connection

CLOCK=lambda:'2026-12-05T12:00:00Z'


class CollectionPlanTests(unittest.TestCase):
    def setUp(self):self.collection=DayCollection(None,None,clock=CLOCK)
    def test_plan_is_pure_bounded_and_stable_across_clock_changes(self):
        plan=self.collection.plan(SOURCE,DAY,END)
        self.assertEqual(plan['plan']['days'],[DAY]);self.assertEqual(plan['plan']['max_days'],31)
        self.collection.clock=lambda:'2026-12-06T12:00:00Z'
        self.assertEqual(self.collection.plan(SOURCE,DAY,END),plan)
    def test_current_and_future_utc_days_rejected(self):
        for start,end in [('2026-12-05T00:00:00Z','2026-12-06T00:00:00Z'),('2026-12-06T00:00:00Z','2026-12-07T00:00:00Z')]:
            with self.assertRaises(AnnualError):self.collection.plan(SOURCE,start,end)
    def test_completed_day_cutoff_uses_utc_even_for_offset_clock(self):
        c=DayCollection(None,None,clock=lambda:'2026-12-05T00:30:00+02:00')
        with self.assertRaises(AnnualError):c.plan(SOURCE,'2026-12-04T00:00:00Z','2026-12-05T00:00:00Z')
        c.plan(SOURCE,'2026-12-03T00:00:00Z','2026-12-04T00:00:00Z')
    def test_bad_source_bounds_or_nonmidnight_rejected(self):
        for source,start,end in [('bad',DAY,END),(SOURCE,END,DAY),(SOURCE,DAY,DAY),
            (SOURCE,'2026-10-01T00:00:00Z','2026-12-01T00:00:00Z'),(SOURCE,'2026-12-02T01:00:00Z',END)]:
            with self.assertRaises(ValueError):self.collection.plan(source,start,end)
    def test_plan_hash_mismatch_never_accesses_collector(self):
        with self.assertRaises(AnnualError):self.collection.apply(SOURCE,DAY,END,'a'*64)
    def test_partial_progress_is_reported_and_next_day_not_attempted(self):
        calls=[]
        def snapshot(source,day):
            calls.append(day)
            if len(calls)==2:raise RuntimeError('secret-dsn-not-for-output')
            return full_day(day)
        collection=DayCollection(SimpleNamespace(snapshot=snapshot),SimpleNamespace(put=lambda d:{'artifact_sha256':_hash(d)}),clock=CLOCK)
        start='2026-12-01T00:00:00Z';end='2026-12-04T00:00:00Z';plan=collection.plan(SOURCE,start,end)
        r=collection.apply(SOURCE,start,end,plan['plan_sha256'])
        self.assertFalse(r['ok']);self.assertEqual(len(r['completed']),1);self.assertEqual(len(calls),2)
        self.assertEqual(r['failed_day'],DAY);self.assertNotIn('secret',json.dumps(r));self.assertTrue(r['retry_safe'])
    def test_cli_plan_without_dsn_or_write_acceptance(self):
        output=io.StringIO()
        with patch.dict(os.environ,{},clear=True),redirect_stdout(output):
            status=main(['plan','--source',SOURCE,'--start','2000-01-01T00:00:00Z','--end','2000-01-02T00:00:00Z'])
        self.assertEqual(status,0);r=json.loads(output.getvalue());self.assertTrue(r['ok']);self.assertFalse(r['production_changed'])
    def test_cli_apply_requires_acceptance_plan_and_dsn(self):
        args=['--source',SOURCE,'--start','2000-01-01T00:00:00Z','--end','2000-01-02T00:00:00Z']
        plan=DayCollection(None,None).plan(SOURCE,'2000-01-01T00:00:00Z','2000-01-02T00:00:00Z')
        for extra in ([],['--accept-write','--plan-sha256','bad'],['--accept-write','--plan-sha256',plan['plan_sha256']]):
            output=io.StringIO()
            with patch.dict(os.environ,{},clear=True),redirect_stdout(output):status=main(['apply',*args,*extra])
            self.assertEqual(status,1);self.assertFalse(json.loads(output.getvalue())['ok'])


class CollectionSQLTests(unittest.TestCase):
    def setUp(self):
        self.db=DatabaseService(make_conninfo(os.environ['LAB_DSN'],user='hc_energy_materializer'),expected_role='hc_energy_materializer')
        self.connection=lambda:self.db.conn(dict_row)
        self.days=P1DayArtifacts(self.connection)
        self.collection=DayCollection(P1DayCollector(self.connection),self.days,clock=CLOCK)
        with connection('postgres') as conn:conn.execute('truncate hc.tariff_p1_fixture')
        insert_row(row(0));insert_row(row(20,'102','20.5'))
    def test_actual_restricted_role_collects_and_rerun_is_idempotent(self):
        plan=self.collection.plan(SOURCE,DAY,END)
        a=self.collection.apply(SOURCE,DAY,END,plan['plan_sha256']);b=self.collection.apply(SOURCE,DAY,END,plan['plan_sha256'])
        self.assertTrue(a['ok']);self.assertEqual(a,b);self.assertEqual(a['completed'][0]['rows_examined'],2)
        from energy_tariff_annual import make_manifest
        sha=a['completed'][0]['sha256'];manifest=make_manifest(SOURCE,DAY,END,{DAY:sha})
        self.assertEqual(self.days.read(manifest)[0]['rows_examined'],2)
    def test_late_data_adds_variant_preserves_previous_pin(self):
        p=self.collection.plan(SOURCE,DAY,END);a=self.collection.apply(SOURCE,DAY,END,p['plan_sha256'])
        insert_row(row(10,'101','20.2'));b=self.collection.apply(SOURCE,DAY,END,p['plan_sha256'])
        self.assertNotEqual(a['completed'][0]['sha256'],b['completed'][0]['sha256'])
        from energy_tariff_annual import make_manifest
        for result,rows in [(a,2),(b,3)]:
            manifest=make_manifest(SOURCE,DAY,END,{DAY:result['completed'][0]['sha256']})
            self.assertEqual(self.days.read(manifest)[0]['rows_examined'],rows)
    def test_materializer_cannot_write_tariff_results_or_raw_data(self):
        for sql in ('select * from hc.energy_tariff_snapshot','select * from hc.energy_tariff_cost_result',
                    'delete from hc.energy_tariff_p1_day','delete from hc.tariff_p1_fixture'):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with self.connection() as conn:conn.execute(sql)
    def test_current_runtime_cannot_materialize(self):
        from db_runtime import DatabaseRuntime
        db=DatabaseRuntime(make_conninfo(os.environ['LAB_DSN'],user='hc_app'))
        store=P1DayArtifacts(lambda:db.conn(dict_row));report=full_day();report['input_sha256']=_hash(str(uuid4()))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):store.put(report)
    def test_cli_actual_apply_uses_dedicated_guarded_role(self):
        args=['--source',SOURCE,'--start','2000-01-01T00:00:00Z','--end','2000-01-02T00:00:00Z']
        plan=DayCollection(None,None).plan(SOURCE,'2000-01-01T00:00:00Z','2000-01-02T00:00:00Z')
        output=io.StringIO()
        with patch.dict(os.environ,{'ENERGY_TARIFF_COLLECTOR_DSN':self.db.database_url}),redirect_stdout(output):
            status=main(['apply',*args,'--accept-write','--plan-sha256',plan['plan_sha256']])
        self.assertEqual(status,0);self.assertTrue(json.loads(output.getvalue())['ok'])
    def test_cli_wrong_role_fails_without_exposing_dsn(self):
        args=['--source',SOURCE,'--start','2000-01-01T00:00:00Z','--end','2000-01-02T00:00:00Z']
        plan=DayCollection(None,None).plan(SOURCE,'2000-01-01T00:00:00Z','2000-01-02T00:00:00Z')
        output=io.StringIO()
        with patch.dict(os.environ,{'ENERGY_TARIFF_COLLECTOR_DSN':os.environ['LAB_DSN']}),redirect_stdout(output):
            status=main(['apply',*args,'--accept-write','--plan-sha256',plan['plan_sha256']])
        self.assertEqual(status,1);r=json.loads(output.getvalue());self.assertEqual(r['error'],'day_collection_failed')
        self.assertNotIn('dbname',output.getvalue())


if __name__=='__main__':unittest.main()
