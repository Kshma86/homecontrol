import ast
import os
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import unittest
from flask import Flask
from db_runtime import DatabaseRuntime
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from energy_tariff_integration import install_tariff_integration, install_from_environment, shared_operator
from test_energy_tariff_store import connection
from test_energy_tariff_p1 import short_tariff, row, at, SOURCE
from test_energy_tariff_p1_provider import insert_row

PREFIX='/api/utility/energy-cost'


class IntegrationTests(unittest.TestCase):
    def forbidden(self,*a,**kw):self.fail('Unexpected startup DB access')
    def install(self,**kw):
        app=Flask(__name__)
        cap=install_tariff_integration(app,db=SimpleNamespace(conn=self.forbidden),**kw)
        return app,app.test_client(),cap
    def test_default_disabled_capability_and_no_write_routes(self):
        app,c,cap=self.install()
        r=c.get(PREFIX+'/capabilities');self.assertEqual(r.status_code,200)
        self.assertFalse(r.json['available']);self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertEqual(c.post(PREFIX+'/contracts/test',json={}).status_code,404)
        self.assertEqual(cap['mode'],'disabled')
    def test_environment_defaults_disabled(self):
        cap=install_from_environment(Flask(__name__),db=None,environ={})
        self.assertFalse(cap['available'])
    def test_invalid_flags_fail_startup(self):
        for value in (1,0,'1',None):
            with self.assertRaises(ValueError):self.install(enabled=value)
        for value in ('true','yes','',True):
            with self.assertRaises(ValueError):install_from_environment(Flask(__name__),db=None,environ={'ENERGY_TARIFF_EDITOR_ENABLED':value})
    def test_enabled_requires_explicit_mode_and_callback(self):
        for kwargs in ({},{'operator_mode':'disabled'},{'operator_mode':'trusted_callback'},
                       {'operator_mode':'legacy_shared','authorize':lambda *_:'actor'}):
            with self.assertRaises(ValueError):self.install(enabled=True,**kwargs)
    def test_origin_configuration_validation(self):
        for origin in ('https://u:p@hc','http://hc/path','http://hc?x=1','http://hc#x','ftp://hc',
                       'http://hc:wrong','http://hc:99999','http://[bad','http://'):
            with self.subTest(origin=origin),self.assertRaises(ValueError):
                self.install(enabled=True,operator_mode='legacy_shared',public_origin=origin)
    def test_no_startup_or_capability_query_and_truthful_metadata(self):
        app,c,cap=self.install(enabled=True,operator_mode='legacy_shared')
        r=c.get(PREFIX+'/capabilities');self.assertEqual(r.status_code,200)
        self.assertEqual(r.json['mode'],'legacy_shared');self.assertFalse(r.json['individually_attributed'])
        self.assertFalse(r.json['collection_enabled']);self.assertFalse(r.json['preview_persisted'])
        self.assertFalse(r.json['can_issue_energy_commands'])
    def test_environment_install_and_duplicate_rejected(self):
        app=Flask(__name__)
        cap=install_from_environment(app,db=None,environ={'ENERGY_TARIFF_EDITOR_ENABLED':'1',
            'ENERGY_TARIFF_OPERATOR_MODE':'legacy_shared','ENERGY_TARIFF_PUBLIC_ORIGIN':'https://hc.example'})
        self.assertTrue(cap['available'])
        with self.assertRaises(ValueError):install_tariff_integration(app,db=None)
    def test_post_routes_reject_missing_foreign_or_invalid_browser_boundary(self):
        app,c,_=self.install(enabled=True,operator_mode='legacy_shared',public_origin='https://hc.example')
        headers=[{}, {'Origin':'https://evil','X-HC-Cost-Editor':'1'},
            {'Origin':'https://hc.example','X-HC-Cost-Editor':'0'},
            {'Origin':'https://hc.example','X-HC-Cost-Editor':'1','Sec-Fetch-Site':'cross-site'},
            {'Origin':'https://hc.example/path','X-HC-Cost-Editor':'1'},
            {'Origin':'https://u@hc.example','X-HC-Cost-Editor':'1'}]
        for path in ('/contracts/test','/contracts/test/estimate','/p1-days/catalogue'):
            for h in headers:
                r=c.post(PREFIX+path,json={},headers=h);self.assertEqual(r.status_code,403)
                self.assertEqual(r.headers['Cache-Control'],'no-store')
    def test_trusted_callback_receives_resource_and_action_and_can_deny(self):
        calls=[]
        def deny(resource,action):calls.append((resource,action));return None
        app,c,_=self.install(enabled=True,operator_mode='trusted_callback',authorize=deny)
        self.assertEqual(c.get(PREFIX+'/capabilities').status_code,403)
        self.assertEqual(c.post(PREFIX+'/contracts/denied/estimate',json={}).status_code,403)
        self.assertEqual(calls,[(None,'read'),('denied','estimate')])
    def test_shared_actor_not_client_header_and_unknown_action_denied(self):
        app=Flask(__name__)
        with app.test_request_context(headers={'X-Actor':'owner'}):
            self.assertEqual(shared_operator('test','read'),'hc:shared-operator')
            self.assertIsNone(shared_operator('test','approve'))
    def test_actual_current_app_hook_is_unconditional_install_after_existing_consumer(self):
        path=Path(__file__).parents[1]/'app.py';tree=ast.parse(path.read_text())
        imports=[n for n in tree.body if isinstance(n,ast.ImportFrom) and n.module=='energy_tariff_integration']
        self.assertEqual(len(imports),1);self.assertEqual(imports[0].names[0].asname,'install_tariff_editor')
        calls=[n.value for n in tree.body if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)
               and isinstance(n.value.func,ast.Name) and n.value.func.id=='install_tariff_editor']
        self.assertEqual(len(calls),1);self.assertEqual(ast.unparse(calls[0]),'install_tariff_editor(app, db=DB_RUNTIME)')


class IntegrationSQLTests(unittest.TestCase):
    def setUp(self):
        self.calls=0
        def conn(row_factory):
            self.assertIs(row_factory,dict_row);self.calls+=1;return DatabaseRuntime(make_conninfo(os.environ['LAB_DSN'],user='hc_app')).conn(row_factory)
        self.app=Flask(__name__)
        install_tariff_integration(self.app,db=SimpleNamespace(conn=conn),enabled=True,operator_mode='legacy_shared')
        self.client=self.app.test_client();self.key='synthetic-integration-'+uuid4().hex;self.path=PREFIX+'/contracts/'+self.key
        self.headers={'Origin':'http://localhost','X-HC-Cost-Editor':'1','X-Actor':'forged-owner'}
        self.doc=short_tariff();self.doc['contract_id']=self.key
    def save(self):
        data=dict(expected_revision=0,document=self.doc,reason='Synthetic integration',request_id=str(uuid4()))
        return self.client.post(self.path,json=data,headers=self.headers)
    def test_real_save_server_actor_history_and_no_command_flag(self):
        self.assertEqual(self.calls,0);r=self.save();self.assertEqual(r.status_code,200)
        self.assertEqual(r.json['snapshot']['actor'],'hc:shared-operator')
        self.assertFalse(r.json['snapshot']['can_issue_energy_commands']);self.assertGreater(self.calls,0)
        self.assertEqual(self.client.get(self.path).json['latest'],r.json['snapshot'])
    def test_real_provider_estimate_and_catalogue_read(self):
        with connection('postgres') as conn:
            conn.execute('delete from hc.tariff_p1_fixture')
        insert_row(row(0));insert_row(row(20,'102','20.5'))
        saved=self.save().json['snapshot']
        r=self.client.post(self.path+'/estimate',json=dict(mode='raw_p1',source_id=SOURCE,start=at(0),end=at(20),
            tariff_revision=1,tariff_sha256=saved['document_sha256']),headers=self.headers)
        self.assertEqual(r.status_code,200);self.assertEqual(r.json['preview']['estimate']['model_total'],'75.00')
        r=self.client.post(PREFIX+'/p1-days/catalogue',json=dict(source_id=SOURCE,start=at(0),end=at(20),limit=100,after=None),headers=self.headers)
        self.assertEqual(r.status_code,200);self.assertEqual(r.json['catalogue']['raw_p1_rows_read'],0)
    def test_denied_write_does_not_open_connection(self):
        r=self.client.post(self.path,json={},headers={'Origin':'https://evil','X-HC-Cost-Editor':'1'})
        self.assertEqual(r.status_code,403);self.assertEqual(self.calls,0)


if __name__=='__main__':unittest.main()
