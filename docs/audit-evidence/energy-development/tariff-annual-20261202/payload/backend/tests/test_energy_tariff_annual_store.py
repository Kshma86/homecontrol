import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from datetime import datetime,timedelta,timezone
import time
import json
from pathlib import Path
import psycopg
from psycopg.types.json import Jsonb
from energy_tariff_annual_store import P1DayArtifacts,P1DayCollector
from energy_tariff_annual import make_manifest,assemble_period,estimate_net_period,AnnualError
from energy_tariff_model import _hash,_dt
from test_energy_tariff_store import connection
from test_energy_tariff_p1_provider import insert_row
from test_energy_tariff_p1 import row,SOURCE,short_tariff
from test_energy_tariff_annual import full_day,chain_days,manifest,DAY,END


class AnnualStoreTests(unittest.TestCase):
    def setUp(self):
        self.store=P1DayArtifacts(connection)
        # Unique synthetic content to avoid relying on DELETE/TRUNCATE of evidence.
        self.report=full_day();self.report['input_sha256']=_hash(str(uuid4()))

    def test_put_idempotent_and_exact_pinned_read(self):
        r=self.store.put(self.report);self.assertEqual(self.store.put(self.report),r)
        m=manifest([self.report]);self.assertEqual(self.store.read(m),[self.report])

    def test_concurrent_same_content_only_one_artifact(self):
        gate=Barrier(2)
        def put():gate.wait();return self.store.put(self.report)
        with ThreadPoolExecutor(max_workers=2) as pool:records=list(pool.map(lambda _:put(),range(2)))
        self.assertEqual(records[0],records[1])

    def test_late_changed_evidence_does_not_replace_old_pin(self):
        old=self.store.put(self.report);m=manifest([self.report]);changed=copy.deepcopy(self.report);changed['input_sha256']=_hash('late-'+str(uuid4()))
        new=self.store.put(changed);self.assertNotEqual(old['artifact_sha256'],new['artifact_sha256'])
        self.assertEqual(self.store.read(m),[self.report])
        self.assertEqual(self.store.read(manifest([changed])),[changed])

    def test_missing_pin_is_error_not_latest(self):
        m=make_manifest(SOURCE,DAY,END,{DAY:_hash('absent-'+str(uuid4()))})
        with self.assertRaises(AnnualError):self.store.read(m)

    def test_no_database_for_explicit_missing_days(self):
        def forbidden():raise AssertionError('no DB needed for null-only manifest')
        self.assertEqual(P1DayArtifacts(forbidden).read(make_manifest(SOURCE,DAY,END,{})),[])

    def test_reader_can_read_not_put(self):
        self.store.put(self.report);reader=P1DayArtifacts(lambda:connection('tariff_reader'))
        self.assertEqual(reader.read(manifest([self.report])),[self.report])
        changed=copy.deepcopy(self.report);changed['input_sha256']=_hash('reader-'+str(uuid4()))
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):reader.put(changed)

    def test_owner_mutations_blocked(self):
        self.store.put(self.report)
        for statement in ['update hc.energy_tariff_p1_day set document=document where artifact_sha256=%s',
                          'delete from hc.energy_tariff_p1_day where artifact_sha256=%s','truncate hc.energy_tariff_p1_day']:
            with self.subTest(statement=statement):
                with self.assertRaises(psycopg.errors.ObjectNotInPrerequisiteState):
                    with connection('postgres') as conn:conn.execute(statement,(_hash(self.report),) if '%s' in statement else None)
        self.assertEqual(self.store.read(manifest([self.report])),[self.report])

    def test_stored_hash_integrity_rechecked(self):
        fake=_hash('corrupt-'+str(uuid4()))
        with connection('postgres') as conn:
            conn.execute('insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document) values(%s,%s,%s,%s)',
                         (SOURCE,_dt(DAY),fake,Jsonb(self.report)))
        with self.assertRaises(AnnualError):self.store.read(make_manifest(SOURCE,DAY,END,{DAY:fake}))

    def test_database_metadata_check(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            with connection('postgres') as conn:
                conn.execute('insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document) values(%s,%s,%s,%s)',
                             ('ada-1',_dt(DAY),_hash(self.report),Jsonb(self.report)))

    def test_annual_read_works_without_raw_p1_privilege(self):
        # Persisted, synthetic daily artifacts; no raw P1 rows are generated or
        # queried for the annual read. Year preparation is fixture insertion.
        reports=chain_days(366,'2024-01-01T00:00:00Z')
        with connection('postgres') as conn:
            with conn.cursor() as cur:
                cur.executemany('''insert into hc.energy_tariff_p1_day(source_id,bucket_start,artifact_sha256,document)
                    values(%s,%s,%s,%s) on conflict do nothing''',
                    [(SOURCE,_dt(r['bucket_start']),_hash(r),Jsonb(r)) for r in reports])
            conn.execute('revoke select on hc.utility_p1_sample_with_provenance from tariff_reader')
        started=time.monotonic()
        try:
            m=manifest(reports);loaded=P1DayArtifacts(lambda:connection('tariff_reader')).read(m)
            result=assemble_period(m,loaded)
        finally:
            with connection('postgres') as conn:conn.execute('grant select on hc.utility_p1_sample_with_provenance to tariff_reader')
        self.assertEqual(len(loaded),366);self.assertEqual(result['diagnostics']['known_import_kwh'],'366')
        print('ANNUAL_SCALE_JSON='+json.dumps(dict(ok=True,synthetic_daily_artifacts=True,
            days_loaded=len(loaded),raw_p1_select_privilege=False,raw_p1_rows_read=0,
            seconds=time.monotonic()-started,result_intervals=len(result['energy_input']['intervals']))))

    def test_real_daily_collector_uses_bounded_readonly_p1_query(self):
        with connection('postgres') as conn:conn.execute('truncate hc.tariff_p1_fixture')
        base=datetime(2026,12,2,tzinfo=timezone.utc)
        for i in range(289):
            r=row(0,str(100+i),str(20+i));stamp=(base+timedelta(seconds=300*i)).isoformat().replace('+00:00','Z')
            r.update(received_at=stamp,source_time=stamp,source_timestamp=stamp,recording_mode='checkpoint');insert_row(r)
        report=P1DayCollector(lambda:connection('tariff_reader')).snapshot(SOURCE,DAY)
        self.assertEqual(len(report['segments']),1);self.assertEqual(report['segments'][0]['import_kwh'],'288')
        self.store.put(report);loaded=self.store.read(manifest([report]))
        t=short_tariff(mode='net_period');t.update(start=DAY,end=END);t['rates'][0].update(start=DAY,end=END)
        result=estimate_net_period(t,manifest([report]),loaded)
        self.assertEqual(result['estimate']['model_total'],'0.00')

    def test_real_commit_failure_rolls_back_artifact_and_closes(self):
        with connection('postgres') as conn:
            conn.execute('''create function hc.annual_lab_fail() returns trigger language plpgsql as $$
                begin raise exception 'lab_commit_failure' using errcode='23514'; end $$''')
            conn.execute('''create constraint trigger annual_lab_fail after insert on hc.energy_tariff_p1_day
                deferrable initially deferred for each row execute function hc.annual_lab_fail()''')
        opened=[]
        def tracked():c=connection();opened.append(c);return c
        try:
            with self.assertRaises(psycopg.errors.CheckViolation):P1DayArtifacts(tracked).put(self.report)
            self.assertTrue(opened[0].closed)
            with self.assertRaises(AnnualError):self.store.read(manifest([self.report]))
        finally:
            with connection('postgres') as conn:
                conn.execute('drop trigger annual_lab_fail on hc.energy_tariff_p1_day');conn.execute('drop function hc.annual_lab_fail()')


if __name__=='__main__':unittest.main()
