import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from types import SimpleNamespace
from flask import Flask
import psycopg
from psycopg.types.json import Jsonb
from energy_tariff_store import TariffSnapshots,TariffStoreError
from energy_tariff_archive import CostArchives,ArchiveService,preview_fingerprint
from energy_tariff_service import CostService
from energy_tariff_annual_store import P1DayArtifacts
from energy_tariff_p1_provider import P1TariffProvider
from energy_tariff_integration import install_tariff_integration
from energy_tariff_model import _hash
from test_energy_tariff_store import connection
from test_energy_tariff_annual import full_day,DAY,END
from test_energy_tariff_p1 import short_tariff,SOURCE


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.key='synthetic-archive-'+uuid4().hex;self.tariffs=TariffSnapshots(connection)
        self.doc=short_tariff(mode='net_period');self.doc.update(contract_id=self.key,start=DAY,end=END)
        self.doc['rates'][0].update(start=DAY,end=END)
        self.tariff=self.tariffs.save(0,self.doc,actor='server',reason='Synthetic',request_id=str(uuid4()))
        self.day=full_day();self.day['input_sha256']=_hash(str(uuid4()));self.days=P1DayArtifacts(connection)
        self.pin=self.days.put(self.day)['artifact_sha256']
        self.cost=CostService(self.tariffs,P1TariffProvider(connection),self.days,clock=lambda:'2026-12-05T00:00:00Z')
        self.store=CostArchives(connection);self.service=ArchiveService(self.cost,self.store)
        self.request=dict(mode='daily_artifacts',source_id=SOURCE,start=DAY,end=END,tariff_revision=1,
            tariff_sha256=self.tariff['document_sha256'],daily_references={DAY:self.pin})
        self.data=dict(preview_request=self.request,expected_fingerprint=preview_fingerprint(self.cost.preview(self.key,self.request)),
            request_id=str(uuid4()),reason='Synthetic archive')
    def save(self,data=None):return self.service.save(self.key,data or self.data,actor='hc:shared-operator')
    def test_roundtrip_pins_result_tariff_manifest_and_partial_flags(self):
        r=self.save();self.assertEqual(self.store.get(self.key,r['result_id']),r)
        self.assertTrue(r['persisted']);self.assertFalse(r['can_issue_energy_commands'])
        p=r['document']['preview'];self.assertEqual(p['estimate']['model_total'],'30.00')
        self.assertEqual(p['manifest']['days'][0]['sha256'],self.pin)
        self.assertEqual(p['snapshot_ref']['document_sha256'],self.tariff['document_sha256'])
    def test_retry_returns_identical_initial_time_and_id(self):
        r=self.save();self.cost.clock=lambda:'2026-12-06T00:00:00Z';self.assertEqual(self.save(),r)
        self.assertEqual(len(self.store.history(self.key)['records']),1)
    def test_concurrent_same_request_one_result(self):
        with ThreadPoolExecutor(max_workers=2) as pool:records=list(pool.map(lambda _:self.save(),range(2)))
        self.assertEqual(records[0],records[1]);self.assertEqual(len(self.store.history(self.key)['records']),1)
    def test_request_uuid_reuse_with_changed_reason_or_actor_rejected(self):
        self.save()
        for kwargs in (dict(data={**self.data,'reason':'changed'},actor='hc:shared-operator'),dict(data=self.data,actor='other')):
            with self.assertRaises(TariffStoreError) as c:self.service.save(self.key,**kwargs)
            self.assertEqual(c.exception.code,'archive_request_reused')
    def test_changed_fingerprint_rejected_without_result(self):
        with self.assertRaises(TariffStoreError) as c:self.save({**self.data,'expected_fingerprint':'a'*64})
        self.assertEqual(c.exception.code,'archive_preview_changed');self.assertEqual(self.store.history(self.key)['records'],[])
    def test_raw_input_cannot_be_archived(self):
        for data in ({**self.data,'preview_request':{**self.request,'mode':'raw_p1'}}, {**self.data,'preview_request':None}):
            with self.assertRaises(TariffStoreError) as c:self.save(data)
            self.assertEqual(c.exception.code,'archive_requires_pinned_daily_input')
    def test_client_preview_result_or_actor_fields_rejected(self):
        for key in ('preview','estimate','actor','document'):
            with self.assertRaises(TariffStoreError):self.save({**self.data,key:{}})
    def test_malformed_request_uuid_fingerprint_and_reason(self):
        for key,value in [('request_id',False),('request_id','bad'),('expected_fingerprint','bad'),('reason','')]:
            with self.assertRaises(TariffStoreError):self.save({**self.data,key:value})
    def test_missing_pinned_day_never_substitutes_latest(self):
        data=copy.deepcopy(self.data);data['preview_request']['daily_references'][DAY]=_hash(str(uuid4()))
        with self.assertRaises(ValueError):self.save(data)
        self.assertEqual(self.store.history(self.key)['records'],[])
    def test_partial_missing_days_archived_as_unknown_not_zero(self):
        request={**self.request,'daily_references':{}}
        data={**self.data,'preview_request':request,'expected_fingerprint':preview_fingerprint(self.cost.preview(self.key,request))}
        p=self.save(data)['document']['preview'];self.assertIsNone(p['estimate']['model_total'])
        self.assertGreater(p['evidence']['days_missing'],0)
    def test_old_archive_survives_new_price_and_new_day_variant(self):
        r=self.save();doc=copy.deepcopy(self.doc);doc['revision']=2;doc['fixed_charge']='999'
        self.tariffs.save(1,doc,actor='server',reason='Synthetic later',request_id=str(uuid4()))
        later=copy.deepcopy(self.day);later['input_sha256']=_hash(str(uuid4()));self.days.put(later)
        self.assertEqual(self.store.get(self.key,r['result_id']),r)
        self.assertTrue(self.service.verify(self.key,r['result_id'])['matches'])
    def test_verification_reports_algorithm_difference_without_overwrite(self):
        r=self.save();original=self.cost.preview
        def changed(*args):
            p=original(*args);p['estimate']['model_total']='999.00';return p
        self.cost.preview=changed
        v=self.service.verify(self.key,r['result_id']);self.assertFalse(v['matches'])
        self.assertEqual(self.store.get(self.key,r['result_id']),r)
    def test_owner_update_delete_truncate_are_blocked(self):
        r=self.save()
        for sql in ('update hc.energy_tariff_cost_result set reason=reason','delete from hc.energy_tariff_cost_result','truncate hc.energy_tariff_cost_result'):
            with self.assertRaises(psycopg.errors.ObjectNotInPrerequisiteState):
                with connection('postgres') as conn:conn.execute(sql)
        self.assertEqual(self.store.get(self.key,r['result_id']),r)
    def test_reader_can_get_but_not_insert(self):
        r=self.save();reader=CostArchives(lambda:connection('tariff_reader'))
        self.assertEqual(reader.get(self.key,r['result_id']),r)
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            reader.put(self.key,str(uuid4()),'a'*64,r['document'],actor='reader',reason='Synthetic denied')
    def test_parent_plain_truncate_is_blocked_by_archive_foreign_key(self):
        self.save()
        with self.assertRaises(psycopg.errors.FeatureNotSupported):
            with connection('postgres') as conn:conn.execute('truncate hc.energy_tariff_snapshot')
    def test_hash_corruption_detected(self):
        r=self.save();doc=copy.deepcopy(r['document']);doc['preview']['estimate']['model_total']='1234.00';rid=str(uuid4())
        with connection('postgres') as conn:
            conn.execute('''insert into hc.energy_tariff_cost_result(contract_id,result_id,request_id,tariff_revision,
                request_sha256,document_sha256,document,actor,reason) values(%s,%s,%s,1,%s,%s,%s,'synthetic','corrupt')''',
                (self.key,rid,str(uuid4()),'a'*64,r['document_sha256'],Jsonb(doc)))
        with self.assertRaises(TariffStoreError) as c:self.store.get(self.key,rid)
        self.assertEqual(c.exception.code,'stored_cost_archive_integrity_failed')
    def test_contract_scoped_lookup_cannot_fetch_other_result(self):
        r=self.save()
        with self.assertRaises(TariffStoreError) as c:self.store.get('other-'+self.key,r['result_id'])
        self.assertEqual(c.exception.status,404)
    def test_history_keyset_metadata_no_document_and_no_duplicates(self):
        for _ in range(3):self.save({**self.data,'request_id':str(uuid4())})
        seen=[];before=None
        while True:
            page=self.store.history(self.key,limit=1,before=before)
            self.assertNotIn('document',page['records'][0]);seen+= [r['result_id'] for r in page['records']]
            before=page['next_before']
            if before is None:break
        self.assertEqual(len(set(seen)),3)
    def test_history_and_get_validation(self):
        for kwargs in ({'limit':True},{'limit':101},{'before':{}},{'before':dict(created_at='bad',result_id=str(uuid4()))}):
            with self.assertRaises(ValueError):self.store.history(self.key,**kwargs)
        with self.assertRaises(ValueError):self.store.get(self.key,'bad')
    def test_history_cursor_requires_explicit_offset_timestamp(self):
        for value in ('2026-12-02T00:00:00',None,42):
            with self.assertRaises(TariffStoreError):
                self.store.history(self.key,before=dict(created_at=value,result_id=str(uuid4())))
    def test_http_actual_integration_archive_get_verify_and_history(self):
        from db_runtime import DatabaseRuntime
        from psycopg.conninfo import make_conninfo
        import os
        app=Flask(__name__);db=DatabaseRuntime(make_conninfo(os.environ['LAB_DSN'],user='hc_app'))
        install_tariff_integration(app,db=db,enabled=True,operator_mode='legacy_shared')
        client=app.test_client();headers={'Origin':'http://localhost','X-HC-Cost-Editor':'1'}
        base='/api/utility/energy-cost/contracts/'+self.key
        cap=client.get('/api/utility/energy-cost/capabilities').json
        self.assertTrue(cap['archive_enabled']);self.assertFalse(cap['collection_enabled'])
        p=client.post(base+'/estimate',json=self.request,headers=headers).json['preview']
        self.assertTrue(p['archive_supported']);self.assertEqual(p['archive_fingerprint'],self.data['expected_fingerprint'])
        r=client.post(base+'/archives',json=self.data,headers=headers);self.assertEqual(r.status_code,200,r.json)
        record=r.json['archive'];self.assertEqual(record['actor'],'hc:shared-operator')
        path=base+'/archives/'+record['result_id']
        self.assertEqual(client.get(path).json['archive'],record)
        self.assertTrue(client.post(path+'/verify',json={},headers=headers).json['verification']['matches'])
        self.assertEqual(len(client.post(base+'/archives/history',json={'limit':20,'before':None},headers=headers).json['history']['records']),1)
        self.assertEqual(client.post(base+'/archives',json=self.data,headers=headers).json['archive'],record)
        self.assertEqual(client.get(path).headers['Cache-Control'],'no-store')
        for endpoint,payload in [('/archives',self.data),('/archives/history',{'limit':20,'before':None}),('/archives/'+record['result_id']+'/verify',{})]:
            self.assertEqual(client.post(base+endpoint,json=payload).status_code,403)
    def test_fingerprint_ignores_response_time_but_preserves_missing_data(self):
        p=self.cost.preview(self.key,self.request);old=preview_fingerprint(p)
        p['generated_at']='2026-12-06T00:00:00Z';self.assertEqual(preview_fingerprint(p),old)
        p['estimate']['model_total']=None;self.assertNotEqual(preview_fingerprint(p),old)


if __name__=='__main__':unittest.main()
