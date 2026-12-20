import copy
import json
from datetime import datetime,timezone
from uuid import uuid4
import unittest
from threading import Thread
from urllib.request import Request,urlopen
from flask import Flask,request
from werkzeug.serving import make_server
import psycopg

from energy_tariff_store import TariffSnapshots
from energy_tariff_p1_provider import P1TariffProvider
from energy_tariff_annual_store import P1DayArtifacts
from energy_tariff_annual import make_manifest
from energy_tariff_service import CostService,DayCatalogue
from energy_tariff_api import cost_workflow
from energy_tariff_model import _hash
from test_energy_tariff_store import connection
from test_energy_tariff_p1_provider import insert_row
from test_energy_tariff_p1 import SOURCE,at,row,short_tariff
from test_energy_tariff_annual import chain_days,DAY,END

PREFIX='/api/utility/energy-cost'


class CostAPITests(unittest.TestCase):
    def setUp(self):
        self.key='synthetic-api-'+uuid4().hex;self.path=PREFIX+'/contracts/'+self.key
        self.tariffs=TariffSnapshots(connection)
        self.days=P1DayArtifacts(connection)
        self.service=CostService(self.tariffs,P1TariffProvider(lambda:connection('tariff_reader')),self.days,
                                 clock=lambda:'2026-12-02T13:00:00Z')
        self.catalogue=DayCatalogue(lambda:connection('tariff_reader'))
        self.app=Flask(__name__);self.app.config.update(TESTING=True,LAB_ACTOR='server-shared-operator',DENIED_CONTRACT=None)
        def authorize(contract,action):
            # Fixture of an EXISTING server boundary. No actor is read from body
            # or caller identity header. No production authorization is installed.
            if not self.app.config['LAB_ACTOR'] or contract==self.app.config['DENIED_CONTRACT']:return None
            if request.method=='POST' and (request.headers.get('Origin')!=request.host_url.rstrip('/')
                    or request.headers.get('X-HC-Cost-Editor')!='1'
                    or request.headers.get('Sec-Fetch-Site') not in (None,'same-origin')):return None
            return self.app.config['LAB_ACTOR']
        # None is the valid catalogue resource; don't accidentally deny it.
        self.app.config['DENIED_CONTRACT']='forbidden'
        self.app.register_blueprint(cost_workflow(self.service,self.catalogue,authorize))
        self.client=self.app.test_client();self.headers={'Origin':'http://localhost','X-HC-Cost-Editor':'1'}

    def post(self,path,data,**kwargs):return self.client.post(path,json=data,headers=kwargs.get('headers',self.headers))

    def save(self,mode='gross_interval',revision=1,document=None,request_id=None):
        doc=document or short_tariff(mode=mode);doc.update(contract_id=self.key,revision=revision)
        r=self.post(self.path,dict(expected_revision=revision-1,document=doc,reason='Synthetic API laboratory',request_id=request_id or str(uuid4())))
        self.assertEqual(r.status_code,200,r.json);return r.json['snapshot']

    def raw_request(self,record):
        return dict(mode='raw_p1',source_id=SOURCE,start=record['document']['start'],end=record['document']['end'],
                    tariff_revision=record['revision'],tariff_sha256=record['document_sha256'])

    def insert_short(self):
        with connection('postgres') as c:c.execute('truncate hc.tariff_p1_fixture')
        insert_row(row(0));insert_row(row(20,'102','20.5'))

    def test_factory_requires_explicit_authorizer(self):
        with self.assertRaises(TypeError):cost_workflow(self.service,self.catalogue,None)

    def test_capability_describes_limits_and_no_collection_or_commands(self):
        r=self.client.get(PREFIX+'/capabilities');self.assertEqual(r.status_code,200)
        self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertFalse(r.json['collection_enabled']);self.assertFalse(r.json['preview_persisted']);self.assertFalse(r.json['can_issue_energy_commands'])

    def test_save_uses_trusted_server_actor_and_no_store(self):
        record=self.save();self.assertEqual(record['actor'],'server-shared-operator')
        r=self.client.get(self.path);self.assertEqual(r.status_code,200);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(r.json['latest']['document_sha256'],record['document_sha256'])
        self.assertFalse(r.json['latest_is_automatic_price_selection'])

    def test_idempotent_http_save(self):
        rid=str(uuid4());first=self.save(request_id=rid);second=self.save(request_id=rid)
        self.assertEqual(first,second);self.assertEqual(len(self.tariffs.history(self.key)['snapshots']),1)

    def test_conflict_returns_409(self):
        self.save();doc=short_tariff();doc['contract_id']=self.key
        r=self.post(self.path,dict(expected_revision=0,document=doc,reason='stale version',request_id=str(uuid4())))
        self.assertEqual(r.status_code,409);self.assertEqual(r.json['error'],'revision_conflict')

    def test_http_history_pagination_does_not_claim_old_page_head_is_latest(self):
        self.save();self.save(revision=2)
        first=self.client.get(self.path+'?limit=1').json
        self.assertEqual(first['latest']['revision'],2);self.assertEqual(first['history']['next_before_revision'],2)
        second=self.client.get(self.path+'?before_revision=2&limit=1').json
        self.assertIsNone(second['latest']);self.assertTrue(second['is_history_page']);self.assertEqual(second['history']['snapshots'][0]['revision'],1)

    def test_contract_mismatch_and_actor_injection_rejected(self):
        doc=short_tariff();doc['contract_id']='different'
        data=dict(expected_revision=0,document=doc,reason='reason',request_id=str(uuid4()))
        self.assertEqual(self.post(self.path,data).status_code,400)
        doc['contract_id']=self.key;data['actor']='client-owner'
        self.assertEqual(self.post(self.path,data).status_code,400)
        self.assertEqual(self.tariffs.history(self.key)['snapshots'],[])

    def test_missing_operator_cannot_read_or_save(self):
        self.app.config['LAB_ACTOR']=None
        for path in [PREFIX+'/capabilities',self.path]:
            r=self.client.get(path);self.assertEqual(r.status_code,403);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(self.post(self.path,{}).status_code,403)

    def test_contract_resource_denial(self):
        self.app.config['DENIED_CONTRACT']=self.key
        self.assertEqual(self.client.get(self.path).status_code,403)
        self.assertEqual(self.post(self.path+'/estimate',{}).status_code,403)

    def test_same_origin_boundary_mandatory_for_browser_post(self):
        for headers in [{},{'Origin':'https://foreign.example','X-HC-Cost-Editor':'1'},
                        {'Origin':'http://localhost','X-HC-Cost-Editor':'1','Sec-Fetch-Site':'cross-site'}]:
            with self.subTest(headers=headers):self.assertEqual(self.post(self.path,{},headers=headers).status_code,403)

    def test_duplicate_keys_nonfinite_and_non_object_json_rejected(self):
        for payload in ['{"x":1,"x":2}','{"x":NaN}','[]','null','{"nested":{"x":1,"x":2}}','{']:
            with self.subTest(payload=payload):
                r=self.client.post(self.path,data=payload,content_type='application/json',headers=self.headers)
                self.assertEqual(r.status_code,400);self.assertEqual(r.json['error'],'invalid_json' if payload not in ['[]','null'] else 'request_fields')

    def test_content_type_and_body_bound(self):
        r=self.client.post(self.path,data='{}',content_type='text/plain',headers=self.headers);self.assertEqual(r.status_code,415)
        r=self.client.post(self.path,data=' '*1_000_001,content_type='application/json',headers=self.headers);self.assertEqual(r.status_code,413)

    def test_query_duplicate_unknown_and_out_of_range_rejected(self):
        for query in ['?limit=1&limit=2','?other=1','?limit=true','?limit=101','?before_revision=0']:
            with self.subTest(query=query):self.assertEqual(self.client.get(self.path+query).status_code,400)

    def test_raw_estimate_reads_real_p1_and_is_nonpersisting(self):
        record=self.save();self.insert_short()
        r=self.post(self.path+'/estimate',self.raw_request(record));self.assertEqual(r.status_code,200,r.json)
        value=r.json['preview'];self.assertEqual(value['estimate']['model_total'],'75.00')
        self.assertFalse(value['persisted']);self.assertFalse(value['can_issue_energy_commands'])
        self.assertEqual(value['generated_at'],'2026-12-02T13:00:00Z')
        self.assertEqual(value['snapshot_ref']['document_sha256'],value['estimate']['tariff_sha256'])
        self.assertFalse(value['estimate']['supplier_invoice']);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(len(self.tariffs.history(self.key)['snapshots']),1)

    def test_missing_p1_data_is_not_zero_cost(self):
        record=self.save()
        with connection('postgres') as c:c.execute('truncate hc.tariff_p1_fixture')
        r=self.post(self.path+'/estimate',self.raw_request(record));self.assertEqual(r.status_code,200)
        self.assertIsNone(r.json['preview']['estimate']['model_total'])
        self.assertIn('energy_values_missing',r.json['preview']['estimate']['missing'])

    def test_required_hash_revision_and_no_client_energy(self):
        record=self.save();base=self.raw_request(record)
        for extra in ['energy_input','actor','estimate','model_total']:
            data={**base,extra:{}}
            with self.subTest(extra=extra):self.assertEqual(self.post(self.path+'/estimate',data).status_code,400)
        for key,value in [('tariff_revision',True),('tariff_sha256','bad')]:
            data={**base,key:value};self.assertEqual(self.post(self.path+'/estimate',data).status_code,400)
        data={**base,'tariff_sha256':'0'*64}
        self.assertEqual(self.post(self.path+'/estimate',data).status_code,409)

    def daily_setup(self,mode='net_period'):
        reports=chain_days(2)
        for i,r in enumerate(reports):r['input_sha256']=_hash([self.key,i])
        for r in reports:self.days.put(r)
        t=short_tariff(mode=mode);t.update(start=reports[0]['bucket_start'],end=reports[-1]['bucket_end']);t['rates'][0].update(start=t['start'],end=t['end'])
        record=self.save(document=t)
        data=dict(mode='daily_artifacts',source_id=SOURCE,start=t['start'],end=t['end'],tariff_revision=1,
                  tariff_sha256=record['document_sha256'],daily_references={r['bucket_start']:_hash(r) for r in reports})
        return reports,record,data

    def test_pinned_daily_estimate_http(self):
        reports,record,data=self.daily_setup();response=self.post(self.path+'/estimate',data)
        self.assertEqual(response.status_code,200,response.json);value=response.json['preview']
        self.assertEqual(value['estimate']['model_total'],'60.00')
        self.assertEqual(value['manifest']['days'][0]['sha256'],_hash(reports[0]))
        self.assertEqual(value['evidence']['days_pinned'],2)

    def test_daily_preview_old_manifest_survives_late_artifact(self):
        reports,record,data=self.daily_setup();before=self.post(self.path+'/estimate',data).json
        changed=copy.deepcopy(reports[0]);changed['input_sha256']=_hash('changed-'+self.key);self.days.put(changed)
        self.assertEqual(self.post(self.path+'/estimate',data).json,before)

    def test_daily_missing_declared_pin_conflict_not_latest(self):
        reports,record,data=self.daily_setup();data['daily_references'][reports[0]['bucket_start']]=_hash('absent-'+self.key)
        r=self.post(self.path+'/estimate',data);self.assertEqual(r.status_code,409);self.assertEqual(r.json['error'],'pinned_day_missing')

    def test_explicit_missing_daily_data_incomplete(self):
        reports,record,data=self.daily_setup();data['daily_references']={}
        response=self.post(self.path+'/estimate',data);self.assertEqual(response.status_code,200)
        self.assertIsNone(response.json['preview']['estimate']['model_total'])
        self.assertEqual(response.json['preview']['evidence']['days_missing'],2)

    def test_long_gross_does_not_invent_intraday_allocation(self):
        _,_,data=self.daily_setup(mode='gross_interval');r=self.post(self.path+'/estimate',data)
        self.assertEqual(r.status_code,422);self.assertEqual(r.json['error'],'long_period_gross_requires_tariff_aligned_evidence')

    def test_catalogue_is_paginated_metadata_with_explicit_variants(self):
        reports=chain_days(1)
        a=reports[0];a['input_sha256']=_hash(self.key);b=copy.deepcopy(a);b['input_sha256']=_hash(self.key+'second')
        a_id=self.days.put(a)['artifact_sha256'];b_id=self.days.put(b)['artifact_sha256']
        args=dict(source_id=SOURCE,start=a['bucket_start'],end=a['bucket_end'],limit=1,after=None)
        found=[]
        while True:
            r=self.post(PREFIX+'/p1-days/catalogue',args);self.assertEqual(r.status_code,200,r.json)
            result=r.json['catalogue'];self.assertEqual(result['raw_p1_rows_read'],0)
            self.assertEqual(result['selection_policy'],'explicit_hash_per_day')
            for item in result['artifacts']:
                self.assertNotIn('document',item);found.append(item['sha256'])
            if result['next_after'] is None:break
            args['after']=result['next_after']
        self.assertIn(a_id,found);self.assertIn(b_id,found);self.assertEqual(len(found),len(set(found)))

    def test_catalogue_invalid_limit_cursor_and_source_rejected(self):
        base=dict(source_id=SOURCE,start=DAY,end=END,limit=20,after=None)
        for key,value in [('limit',True),('limit',101),('source_id',"' or 1=1 --"),
                          ('after',dict(bucket_start='2026-12-10T00:00:00Z',sha256='a'*64))]:
            with self.subTest(key=key):self.assertIn(self.post(PREFIX+'/p1-days/catalogue',{**base,key:value}).status_code,[400,422])

    def test_database_error_does_not_echo_credentials_or_query(self):
        original=self.service.raw_provider
        class Failed:
            def snapshot(self,*args):raise psycopg.OperationalError('postgres://secret-user:secret-password@private-host query-secret')
        record=self.save();self.service.raw_provider=Failed()
        try:r=self.post(self.path+'/estimate',self.raw_request(record))
        finally:self.service.raw_provider=original
        self.assertEqual(r.status_code,503);self.assertEqual(r.json,dict(ok=False,error='cost_database_unavailable'))
        self.assertEqual(r.headers['Retry-After'],'1');self.assertNotIn('secret',r.get_data(as_text=True))

    def test_unexpected_error_is_sanitized(self):
        original=self.service.preview
        def fail(*args):raise RuntimeError('private-runtime-detail')
        self.service.preview=fail
        try:r=self.post(self.path+'/estimate',{})
        finally:self.service.preview=original
        self.assertEqual(r.status_code,500);self.assertNotIn('private-runtime-detail',r.get_data(as_text=True))

    def test_real_tcp_http_save_and_preview_with_postgres(self):
        self.insert_short();server=make_server('127.0.0.1',0,self.app);worker=Thread(target=server.serve_forever,daemon=True);worker.start()
        base='http://127.0.0.1:'+str(server.server_port)
        def send(path,data=None):
            raw=json.dumps(data).encode() if data is not None else None
            request=Request(base+path,data=raw,headers={'Content-Type':'application/json','Origin':base,'X-HC-Cost-Editor':'1'})
            with urlopen(request,timeout=10) as response:
                self.assertEqual(response.headers['Cache-Control'],'no-store');return json.load(response)
        try:
            self.assertTrue(send(PREFIX+'/capabilities')['available'])
            doc=short_tariff();doc['contract_id']=self.key
            record=send(self.path,dict(expected_revision=0,document=doc,reason='Real HTTP synthetic laboratory',request_id=str(uuid4())))['snapshot']
            result=send(self.path+'/estimate',self.raw_request(record))
            self.assertEqual(result['preview']['estimate']['model_total'],'75.00')
        finally:server.shutdown();worker.join(timeout=5);server.server_close()


if __name__=='__main__':unittest.main()
