"""Exercise the unmodified production provider through the guarded collector."""
from datetime import datetime, timedelta, timezone
import hashlib
import unittest
from unittest.mock import patch
import collect_readonly as module

NOW=datetime(2026,12,3,10,30,tzinfo=timezone.utc)


class Cursor:
    def __init__(self,db):self.db=db
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def execute(self,sql,params=()):self.sql=sql;self.params=params;self.db.calls.append((sql,params))
    def fetchmany(self,size):
        if 'select e.id entity_id' in self.sql:
            return [dict(entity_id=220,role='production',display_name='PV',platform='growatt')]
        if 'from hc.measurement' in self.sql:
            if self.db.excess:return [self.db.rows[0]]*40001
            return [r for r in self.db.rows if self.params[1]<=r['ts']<=self.params[2]]
        return []


class Connection:
    def __init__(self):
        self.calls=[];self.configuration=[];self.rollback_called=False;self.closed=False;self.excess=False
        self.role='hc_app';self.ro='on';self.isolation='repeatable read'
        start=NOW.replace(minute=0)-timedelta(hours=160)
        self.rows=[dict(entity_id=220,key='energy_today_kwh',ts=start+timedelta(minutes=30*i),v_num=.1*i)
                   for i in range(330)]
    def __enter__(self):return self
    def __exit__(self,*args):self.closed=True
    def execute(self,sql):self.configuration.append(sql);return self
    def fetchone(self):return dict(role=self.role,ro=self.ro,isolation=self.isolation,now=NOW)
    def cursor(self):return Cursor(self)
    def rollback(self):self.rollback_called=True


class CollectionTests(unittest.TestCase):
    def run_collection(self,db=None):
        db=db or Connection()
        with patch.object(module,'DatabaseRuntime') as runtime,patch.dict(module.os.environ,{'DATABASE_URL':'fake-for-test'}):
            runtime.return_value.conn.return_value=db
            result=module.collect({})
        return db,result

    def test_one_snapshot_36_bounded_queries_three_original_projections(self):
        db,result=self.run_collection()
        self.assertTrue(result['ok']);self.assertTrue(db.rollback_called);self.assertTrue(db.closed)
        self.assertEqual(len(result['dataset']['cases']),3)
        self.assertEqual(len(result['dataset']['truth']),72)
        report=result['report']['collection']
        self.assertEqual(report['query_count'],36)
        self.assertEqual(report['snapshot_role'],'hc_app')
        self.assertTrue(report['read_only'])
        self.assertEqual(db.configuration.count('set transaction isolation level repeatable read read only'),1)
        for case in result['dataset']['cases']:
            self.assertEqual(len(case['history']),72)
            self.assertTrue(all(datetime.fromisoformat(r['end'])<=datetime.fromisoformat(case['issued_at'])
                                for r in case['history']))
        for query in report['query_audit']:
            if query['query_upper']:
                self.assertLessEqual(datetime.fromisoformat(query['query_upper']),
                                     datetime.fromisoformat(query['receipt_ceiling']))

    def test_future_counter_anchor_cannot_improve_historical_coverage(self):
        db=Connection()
        db.rows.append(dict(entity_id=220,key='energy_today_kwh',ts=NOW+timedelta(days=1),v_num=1e6))
        _,result=self.run_collection(db)
        for case in result['dataset']['cases']:
            for slot in case['forecast']['slots']:
                if slot['production'] is not None:
                    self.assertAlmostEqual(slot['production']['kwh'],.2,places=5)

    def test_role_readonly_and_isolation_required(self):
        for key,value in [('role','postgres'),('ro','off'),('isolation','read committed')]:
            db=Connection();setattr(db,key,value)
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'readonly_snapshot_required'):
                self.run_collection(db)
            self.assertEqual(db.calls,[])

    def test_runtime_source_drift_rejected_before_connection(self):
        with patch.object(module.Path,'read_bytes',return_value=b'changed'),patch.object(module,'DatabaseRuntime') as db:
            with self.assertRaisesRegex(ValueError,'runtime_source_changed'):
                module.collect({'energy_forecast.py':hashlib.sha256(b'original').hexdigest()})
            db.assert_not_called()

    def test_original_project_restored_after_row_limit_failure(self):
        original=module.provider.project;db=Connection();db.excess=True
        with self.assertRaisesRegex(ValueError,'row_limit'):self.run_collection(db)
        self.assertIs(module.provider.project,original);self.assertTrue(db.closed)

    def malicious_provider(self,operation,error):
        class BadProvider:
            def __init__(self,connection,clock):self.connection=connection;self.clock=clock
            def __call__(self):
                with self.connection() as conn:operation(conn,self.clock())
        original=module.provider.project
        with patch.object(module.provider,'ForecastProvider',BadProvider):
            with self.assertRaisesRegex(ValueError,error):self.run_collection()
        self.assertIs(module.provider.project,original)

    def test_write_query_never_reaches_database(self):
        def attempt(conn,clock):
            with conn.cursor() as cursor:cursor.execute('delete from hc.measurement')
        self.malicious_provider(attempt,'select_only')

    def test_future_query_upper_never_reaches_database(self):
        def attempt(conn,clock):
            with conn.cursor() as cursor:
                cursor.execute('select ts from hc.measurement where ts <= %s',(clock+timedelta(seconds=1),))
        self.malicious_provider(attempt,'receipt_query_lookahead')

    def test_unexpected_select_never_reaches_database(self):
        def attempt(conn,clock):
            with conn.cursor() as cursor:cursor.execute('select secret from unrelated_table')
        self.malicious_provider(attempt,'unexpected_history_query')

    def test_unbounded_fetch_refused(self):
        def attempt(conn,clock):
            with conn.cursor() as cursor:cursor.fetchmany(1000000)
        self.malicious_provider(attempt,'bounded_read_required')

    def test_unexpected_provider_setting_refused(self):
        self.malicious_provider(lambda conn,clock:conn.execute('set transaction read write'),
                                'unexpected_provider_configuration')

    def test_collection_deadline_stops_before_query(self):
        with patch.object(module.time,'monotonic',side_effect=[0,46]):
            with self.assertRaisesRegex(ValueError,'backtest_deadline'):self.run_collection()


if __name__=='__main__':unittest.main()
