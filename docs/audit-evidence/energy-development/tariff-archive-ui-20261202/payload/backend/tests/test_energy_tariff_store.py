import copy
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb
from energy_tariff_store import TariffSnapshots, TariffStoreError
from energy_tariff_model import TariffError, validate_tariff, _hash, _dt
from test_energy_tariff_model import tariff, energy, START, MID, END

DSN=os.environ['LAB_DSN']


def connection(role='tariff_writer',**kwargs):
    return psycopg.connect(make_conninfo(DSN,user=role),row_factory=dict_row,**kwargs)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.key='synthetic-'+uuid4().hex
        self.store=TariffSnapshots(connection)

    def doc(self,revision=1,mode='net_period'):
        t=tariff(mode);t.update(contract_id=self.key,revision=revision);return t

    def save(self,expected=0,document=None,**kwargs):
        return self.store.save(expected,document or self.doc(expected+1),actor=kwargs.get('actor','test-shared-operator'),
                               reason=kwargs.get('reason','Synthetic laboratory test'),request_id=kwargs.get('request_id',str(uuid4())))

    def error(self,fn,code,status):
        with self.assertRaises(TariffStoreError) as c:fn()
        self.assertEqual((c.exception.code,c.exception.status),(code,status))

    def test_save_and_resolve_pins_hash_and_provenance(self):
        r=self.save();resolved=self.store.resolve(self.key,START,END)
        self.assertEqual(r,resolved);self.assertEqual(r['revision'],1);self.assertEqual(r['document_sha256'],_hash(r['document']))
        self.assertFalse(r['supplier_contract_verified']);self.assertFalse(r['can_issue_energy_commands'])
        self.assertEqual(self.store.history(self.key)['snapshots'],[r])

    def test_same_request_is_idempotent(self):
        rid=str(uuid4());r=self.save(request_id=rid);self.assertEqual(self.save(request_id=rid),r)
        self.assertEqual(len(self.store.history(self.key)['snapshots']),1)

    def test_changed_request_reuse_rejected(self):
        rid=str(uuid4());self.save(request_id=rid)
        for change in [dict(actor='other'),dict(reason='different')]:
            self.error(lambda:self.save(request_id=rid,**change),'request_id_reused',409)
        doc=self.doc();doc['fixed_charge']='0'
        self.error(lambda:self.save(document=doc,request_id=rid),'request_id_reused',409)

    def test_old_request_retry_after_new_revision(self):
        rid=str(uuid4());old=self.save(request_id=rid);self.save(1)
        self.assertEqual(self.save(request_id=rid),old)

    def test_stale_revision_rejected(self):
        self.save();self.error(lambda:self.save(),'revision_conflict',409)

    def test_mismatched_document_revision(self):
        self.error(lambda:self.save(document=self.doc(2)),'document_revision_mismatch',400)

    def test_concurrent_first_save_one_wins(self):
        gate=Barrier(2)
        def save():
            gate.wait()
            try:return ('saved',self.save()['revision'])
            except TariffStoreError as e:return (e.code,e.status)
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:save(),range(2)))
        self.assertCountEqual(results,[('saved',1),('revision_conflict',409)])

    def test_concurrent_same_request_one_row(self):
        gate=Barrier(2);rid=str(uuid4())
        def save():gate.wait();return self.save(request_id=rid)
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:save(),range(2)))
        self.assertEqual(results[0],results[1]);self.assertEqual(len(self.store.history(self.key)['snapshots']),1)

    def test_contract_namespaces_independent(self):
        self.save();other=self.doc();other['contract_id']+='-other'
        r=self.save(document=other);self.assertEqual(r['revision'],1)

    def test_same_period_multiple_revisions_require_pin(self):
        old=self.save();new=self.save(1)
        self.error(lambda:self.store.resolve(self.key,START,END),'explicit_revision_required',409)
        self.assertEqual(self.store.resolve(self.key,START,END,revision=1),old)
        self.assertEqual(self.store.resolve(self.key,START,END,revision=2),new)

    def test_old_net_result_reproduces_after_gross_correction(self):
        old=self.save();first=self.store.estimate(self.key,START,END,energy(),revision=1,expected_sha256=old['document_sha256'])
        self.save(1,self.doc(2,'gross_interval'))
        self.assertEqual(self.store.estimate(self.key,START,END,energy(),revision=1,expected_sha256=old['document_sha256']),first)
        second=self.store.estimate(self.key,START,END,energy(),revision=2)
        self.assertEqual((first['estimate']['model_total'],second['estimate']['model_total']),('420.00','480.00'))
        self.assertNotEqual(first['snapshot_ref']['document_sha256'],second['snapshot_ref']['document_sha256'])

    def test_disjoint_future_gross_period_does_not_change_old_net(self):
        old=self.save();future=self.doc(2,'gross_interval');future['start']='2027-01-01T00:00:00Z';future['end']='2027-01-02T00:00:00Z'
        future['rates'][0].update(start=future['start'],end=future['end']);new=self.save(1,future)
        self.assertEqual(self.store.resolve(self.key,START,END),old)
        self.assertEqual(self.store.resolve(self.key,future['start'],future['end']),new)
        self.error(lambda:self.store.resolve(self.key,END,future['start']),'snapshot_period_not_found',404)
        self.error(lambda:self.store.resolve(self.key,START,future['end']),'snapshot_period_not_found',404)

    def test_partial_or_mismatched_period_not_prorated(self):
        self.save()
        self.error(lambda:self.store.resolve(self.key,START,MID),'snapshot_period_not_found',404)
        self.error(lambda:self.store.resolve(self.key,START,END,revision=2),'snapshot_period_not_found',404)

    def test_hash_pin_checked(self):
        r=self.save();self.assertEqual(self.store.resolve(self.key,START,END,expected_sha256=r['document_sha256']),r)
        self.error(lambda:self.store.resolve(self.key,START,END,expected_sha256='0'*64),'snapshot_hash_mismatch',409)

    def test_equivalent_offsets_select_same_snapshot(self):
        r=self.save();self.assertEqual(self.store.resolve(self.key,'2026-12-01T01:00:00+01:00',END),r)

    def test_history_keyset_pages(self):
        for i in range(5):self.save(i)
        page=self.store.history(self.key,limit=2);self.assertEqual([r['revision'] for r in page['snapshots']],[5,4])
        page=self.store.history(self.key,limit=2,before_revision=page['next_before_revision'])
        self.assertEqual([r['revision'] for r in page['snapshots']],[3,2])
        page=self.store.history(self.key,limit=2,before_revision=page['next_before_revision'])
        self.assertEqual([r['revision'] for r in page['snapshots']],[1]);self.assertIsNone(page['next_before_revision'])

    def test_metadata_validation(self):
        for actor,reason in [('', 'reason'),('a\nb','reason'),('actor',''),('actor','x'*501)]:
            with self.subTest(actor=actor):
                with self.assertRaises(TariffStoreError):self.save(actor=actor,reason=reason)
        for rid in ['bad',None,1]:
            with self.subTest(rid=rid):self.error(lambda:self.save(request_id=rid),'request_uuid_required',400)
        with self.assertRaises(TariffStoreError):self.save(True)
        self.assertEqual(self.store.history(self.key)['snapshots'],[])

    def test_resolver_and_pagination_validation(self):
        for kwargs in [dict(revision=True),dict(revision=0),dict(expected_sha256='a'),dict(expected_sha256=1)]:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(TariffStoreError):self.store.resolve(self.key,START,END,**kwargs)
        with self.assertRaises(TariffStoreError):self.store.resolve(self.key,END,START)
        for kwargs in [dict(limit=0),dict(limit=101),dict(limit=True),dict(before_revision=0)]:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(TariffStoreError):self.store.history(self.key,**kwargs)

    def test_autocommit_rejected_before_write(self):
        store=TariffSnapshots(lambda:connection(autocommit=True))
        self.error(lambda:store.save(0,self.doc(),actor='actor',reason='reason',request_id=str(uuid4())),
                   'fresh_transactional_connection_required',500)
        self.assertEqual(self.store.history(self.key)['snapshots'],[])

    def test_used_connection_rejected(self):
        def used():
            c=connection();c.execute('select 1');return c
        store=TariffSnapshots(used)
        self.error(lambda:store.history(self.key),'fresh_transactional_connection_required',500)

    def test_read_only_role_reads_but_cannot_save(self):
        saved=self.save();reader=TariffSnapshots(lambda:connection('tariff_reader'))
        self.assertEqual(reader.resolve(self.key,START,END),saved)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            reader.save(1,self.doc(2),actor='reader',reason='forbidden',request_id=str(uuid4()))
        self.assertEqual(len(self.store.history(self.key)['snapshots']),1)

    def test_runtime_is_not_owner_and_only_select_insert(self):
        with connection() as conn:
            row=conn.execute("""select pg_get_userbyid(c.relowner)<>current_user as not_owner,
                has_table_privilege(current_user,c.oid,'SELECT') as can_select,
                has_table_privilege(current_user,c.oid,'INSERT') as can_insert,
                has_table_privilege(current_user,c.oid,'UPDATE,DELETE,TRUNCATE') as can_mutate
                from pg_class c where c.oid='hc.energy_tariff_snapshot'::regclass""").fetchone()
        self.assertEqual(row,dict(not_owner=True,can_select=True,can_insert=True,can_mutate=False))

    def test_owner_mutations_blocked_by_trigger(self):
        self.save()
        for statement in ['update hc.energy_tariff_snapshot set reason=reason where contract_id=%s',
                          'delete from hc.energy_tariff_snapshot where contract_id=%s',
                          'truncate hc.energy_tariff_snapshot cascade']:
            with self.subTest(statement=statement):
                with self.assertRaises(psycopg.errors.ObjectNotInPrerequisiteState):
                    with connection('postgres') as conn:conn.execute(statement,(self.key,) if '%s' in statement else None)
        self.assertEqual(len(self.store.history(self.key)['snapshots']),1)

    def test_hash_integrity_rechecked_on_read(self):
        doc=validate_tariff(self.doc())
        with connection('postgres') as conn:
            conn.execute('''insert into hc.energy_tariff_snapshot
                (contract_id,revision,base_revision,document,document_sha256,period_start,period_end,actor,reason,request_id)
                values (%s,1,0,%s,%s,%s,%s,'synthetic','integrity test',%s)''',
                (self.key,Jsonb(doc),'0'*64,_dt(START),_dt(END),uuid4()))
        self.error(lambda:self.store.resolve(self.key,START,END),'stored_snapshot_integrity_failed',500)
        self.error(lambda:self.store.history(self.key),'stored_snapshot_integrity_failed',500)

    def test_database_enforces_document_identity(self):
        doc=validate_tariff(self.doc());doc['contract_id']='spoof'
        with self.assertRaises(psycopg.errors.CheckViolation):
            with connection('postgres') as conn:
                conn.execute('''insert into hc.energy_tariff_snapshot
                    (contract_id,revision,base_revision,document,document_sha256,period_start,period_end,actor,reason,request_id)
                    values (%s,1,0,%s,%s,%s,%s,'synthetic','identity test',%s)''',
                    (self.key,Jsonb(doc),_hash(doc),_dt(START),_dt(END),uuid4()))

    def test_lock_timeout_does_not_append_partial_row(self):
        with connection('postgres') as locker:
            locker.execute("select pg_advisory_xact_lock(hashtextextended('hc.energy.tariff:' || %s,0))",(self.key,))
            with self.assertRaises(psycopg.errors.LockNotAvailable):self.save()
        self.assertEqual(self.store.history(self.key)['snapshots'],[])

    def test_real_deferred_commit_failure_rolls_back(self):
        # Real database failure AT COMMIT, after INSERT RETURNING produced a row.
        with connection('postgres') as conn:
            conn.execute("""create function hc.tariff_lab_commit_failure() returns trigger language plpgsql as $$
                begin if new.reason='synthetic-deferred-failure' then
                raise exception 'lab_deferred_commit_failure' using errcode='23514'; end if; return new; end $$""")
            conn.execute('''create constraint trigger tariff_lab_commit_failure after insert on hc.energy_tariff_snapshot
                deferrable initially deferred for each row execute function hc.tariff_lab_commit_failure()''')
        try:
            opened=[]
            def tracked():
                conn=connection();opened.append(conn);return conn
            store=TariffSnapshots(tracked)
            with self.assertRaises(psycopg.errors.CheckViolation):
                store.save(0,self.doc(),actor='actor',reason='synthetic-deferred-failure',request_id=str(uuid4()))
            self.assertTrue(opened[0].closed)
            self.assertEqual(self.store.history(self.key)['snapshots'],[])
            self.assertEqual(self.save()['revision'],1)
        finally:
            with connection('postgres') as conn:
                conn.execute('drop trigger tariff_lab_commit_failure on hc.energy_tariff_snapshot')
                conn.execute('drop function hc.tariff_lab_commit_failure()')


if __name__=='__main__':unittest.main()
