"""Real PostgreSQL and Flask tests. Synthetic identities only; no HC app import."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from flask import Flask
import psycopg

from identity_http import COOKIE, POLICY, install_identity_boundary
from identity_login_http import AUTH_METHODS, LOGIN_COOKIE, LoginProtocol
from identity_login_store import (AuthFailure, BOOTSTRAP_LOCK, KDF_LOCK, LocalBootstrap,
    LoginStore, encode_password, password_shape, session_csrf, valid_hash)
from identity_store import StoreUnavailable, digest

ORIGIN='https://hc.test'
INSTALLATION='00000000-0000-0000-0000-000000000001'
GENERATION='00000000-0000-0000-0000-000000000003'
PASSWORD='Synthetic test password 2026!'
WRONG='Wrong synthetic password 2026!'


class LoginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base=os.environ['HC_IDENTITY_LAB_DSN']
        if 'host=hc-identity-session-db' not in base:raise RuntimeError('isolated_lab_required')
        cls.admin_dsn=base.replace('dbname=identity_lab','dbname=identity_login_lab')
        cls.runtime_dsn=cls.admin_dsn.replace('user=postgres','user=login_runtime')
        with psycopg.connect(base,autocommit=True) as c:c.execute('CREATE DATABASE identity_login_lab')
        with psycopg.connect(cls.admin_dsn) as c:
            for name in ('082_identity_foundation.sql','083_identity_login.sql'):
                c.execute((Path('/src/infra/db/candidates')/name).read_text())
            for role in ('login_runtime','login_ingest','login_sql'):
                c.execute(f'CREATE ROLE {role} LOGIN NOINHERIT')
            c.execute('GRANT USAGE ON SCHEMA hc_identity TO login_runtime')
            c.execute('GRANT SELECT ON ALL TABLES IN SCHEMA hc_identity TO login_runtime')
            c.execute('REVOKE ALL ON hc_identity.bootstrap,hc_identity.event FROM login_runtime')
            c.execute('GRANT INSERT,UPDATE ON hc_identity.session,hc_identity.service_token TO login_runtime')
            c.execute('GRANT INSERT,UPDATE,DELETE ON hc_identity.login_challenge,hc_identity.rate_bucket TO login_runtime')
            c.execute('GRANT INSERT ON hc_identity.event TO login_runtime')
            c.execute('GRANT USAGE ON ALL SEQUENCES IN SCHEMA hc_identity TO login_runtime')
        cls.hashed=encode_password(PASSWORD)

    def sql(self,query,params=()):
        with psycopg.connect(self.admin_dsn) as c:
            result=c.execute(query,params)
            return result.fetchall() if result.description else None

    def setUp(self):
        self.sql('TRUNCATE hc_identity.event,hc_identity.session,hc_identity.service_token,hc_identity.binding,hc_identity.credential,hc_identity.principal,hc_identity.bootstrap,hc_identity.rate_bucket,hc_identity.login_challenge RESTART IDENTITY CASCADE')
        self.person=str(uuid4())
        self.sql("INSERT INTO hc_identity.principal(id,kind) VALUES (%s,'human')",(self.person,))
        self.sql('INSERT INTO hc_identity.credential(principal_id,login_name,password_hash) VALUES (%s,%s,%s)',(self.person,'owner',self.hashed))
        self.sql("INSERT INTO hc_identity.binding(principal_id,installation_id,role,resource,actions) VALUES (%s,%s,'owner','*',%s)",
                 (self.person,INSTALLATION,POLICY['human_roles']['owner']['permissions']))
        self.store=LoginStore(lambda:psycopg.connect(self.runtime_dsn,connect_timeout=2),GENERATION,INSTALLATION)
        self.other=LoginStore(lambda:psycopg.connect(self.runtime_dsn,connect_timeout=2),GENERATION,INSTALLATION)
        self.bootstrap=LocalBootstrap(lambda:psycopg.connect(self.admin_dsn,connect_timeout=2),GENERATION,INSTALLATION)
        self.effects=[]
        self.app=self.make_app(self.store)
        self.client=self.app.test_client()

    def make_app(self,store):
        from identity_http import Resource
        app=Flask('login-lab',static_folder=None)
        protocol=LoginProtocol(store,ORIGIN)
        install_identity_boundary(app,store,origin=ORIGIN,
            resolve_resource=lambda *args:Resource(INSTALLATION,'installation'),auth_protocol=protocol)
        @app.before_request
        def late_hook():self.effects.append('startup')
        @app.post('/api/admin/metrics')
        def admin():self.effects.append('handler');return {'ok':True}
        return app

    def post(self,path,body=None,*,client=None,origin=ORIGIN,headers=None,**kwargs):
        headers=dict(headers or {})
        if origin is not None:headers['Origin']=origin
        return (client or self.client).post(path,base_url=ORIGIN,json={} if body is None else body,headers=headers,**kwargs)

    def challenge(self,client=None,**kwargs):
        response=self.post('/api/auth/challenge',client=client,**kwargs)
        self.assertEqual(response.status_code,200,response.get_data(as_text=True))
        return response.get_json()['login_csrf']

    def login(self,username='owner',password=PASSWORD,*,client=None,**kwargs):
        client=client or self.client
        csrf=self.challenge(client)
        return self.post('/api/auth/login',{'username':username,'password':password},client=client,
                         headers={'X-HC-Login-CSRF':csrf},**kwargs)

    def session(self,client=None):
        return (client or self.client).get('/api/auth/session',base_url=ORIGIN)

    def no_effect(self,response,status):
        self.assertEqual(response.status_code,status,response.get_data(as_text=True))
        self.assertEqual(self.effects,[])
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    def clear_owner(self):
        self.sql('DELETE FROM hc_identity.binding')
        self.sql('DELETE FROM hc_identity.credential')
        self.sql('DELETE FROM hc_identity.principal')

    def test_password_hash_parameters_and_no_plaintext(self):
        self.assertTrue(valid_hash(self.hashed))
        self.assertTrue(self.hashed.startswith('scrypt:32768:8:3$'))
        self.assertNotIn(PASSWORD,str(self.sql('SELECT * FROM hc_identity.credential')))
        self.assertNotEqual(encode_password(PASSWORD),self.hashed)

    def test_password_and_username_validation(self):
        for value in ('short','x'*129,'\ud800'*15,None,{}):self.assertFalse(password_shape(value))
        with self.assertRaises(ValueError):encode_password('short')
        self.assertEqual(self.login(username=' OWNER ').status_code,200)
        self.no_effect(self.login(username='bad name'),400)

    def test_challenge_cookie_security_and_hashed_storage(self):
        csrf=self.challenge()
        cookie=self.client.get_cookie(LOGIN_COOKIE,domain='hc.test').value
        values=str(self.sql('SELECT * FROM hc_identity.login_challenge'))
        self.assertNotIn(cookie,values);self.assertNotIn(csrf,values)
        response=self.post('/api/auth/challenge')
        for flag in ('Secure','HttpOnly','SameSite=Strict','Path=/'):
            self.assertIn(flag,response.headers['Set-Cookie'])
        self.assertNotIn('Domain=',response.headers['Set-Cookie'])

    def test_login_session_and_csrf_restore_after_browser_reload(self):
        response=self.login()
        self.no_effect(response,200)
        cookie=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.assertNotIn(cookie,response.get_data(as_text=True))
        self.assertEqual(response.get_json()['csrf'],session_csrf(cookie))
        status=self.session()
        self.assertEqual(status.status_code,200)
        self.assertEqual(status.get_json()['principal_id'],self.person)
        self.assertEqual(status.get_json()['csrf'],response.get_json()['csrf'])
        self.assertTrue(status.get_json()['fresh'])

    def test_authenticated_cookie_reaches_existing_boundary(self):
        response=self.login()
        csrf=response.get_json()['csrf']
        response=self.post('/api/admin/metrics',headers={'X-HC-CSRF':csrf})
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.effects,['startup','handler'])

    def test_missing_challenge_and_borrowed_csrf_denied_before_kdf(self):
        with patch('identity_login_store.check_password_hash',side_effect=AssertionError('KDF must not run')):
            self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD}),403)
            csrf=self.challenge()
            stranger=self.app.test_client();self.challenge(stranger)
            self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD},client=stranger,
                                    headers={'X-HC-Login-CSRF':csrf}),403)

    def test_login_csrf_cookie_is_required_even_with_correct_header(self):
        csrf=self.challenge()
        self.client.delete_cookie(LOGIN_COOKIE,domain='hc.test')
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD},headers={'X-HC-Login-CSRF':csrf}),403)

    def test_consumed_challenge_cannot_replay_after_failure(self):
        csrf=self.challenge();cookie=self.client.get_cookie(LOGIN_COOKIE,domain='hc.test').value
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':WRONG},headers={'X-HC-Login-CSRF':csrf}),401)
        self.client.set_cookie(LOGIN_COOKIE,cookie,domain='hc.test',secure=True)
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD},headers={'X-HC-Login-CSRF':csrf}),403)

    def test_challenge_expiry_and_generation(self):
        csrf=self.challenge()
        self.sql("UPDATE hc_identity.login_challenge SET expires_at=clock_timestamp()-interval '1 second'")
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD},headers={'X-HC-Login-CSRF':csrf}),403)
        csrf=self.challenge()
        self.sql('UPDATE hc_identity.login_challenge SET generation=%s',(str(uuid4()),))
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD},headers={'X-HC-Login-CSRF':csrf}),403)

    def test_unknown_wrong_and_disabled_have_same_error_and_kdf_cost_path(self):
        from identity_login_store import check_password_hash
        with patch('identity_login_store.check_password_hash',wraps=check_password_hash) as kdf:
            responses=[self.login(username='missing'),self.login(password=WRONG)]
            self.sql('UPDATE hc_identity.principal SET active=false')
            responses.append(self.login())
            self.assertEqual(kdf.call_count,3)
            for response in responses:
                self.no_effect(response,401)
                self.assertEqual(response.get_json(),{'ok':False,'error':'invalid_credentials'})

    def test_service_principal_credential_cannot_become_browser(self):
        self.sql("UPDATE hc_identity.principal SET kind='service'")
        self.no_effect(self.login(),401)

    def test_bearer_never_converts_to_session_on_auth_paths(self):
        for path,method in AUTH_METHODS.items():
            response=self.client.open(path,method=method,base_url=ORIGIN,
                headers={'Authorization':'Bearer hct_'+'a'*43,'Origin':ORIGIN},json={})
            self.no_effect(response,401)

    def test_all_auth_posts_require_exact_origin(self):
        for path,method in AUTH_METHODS.items():
            if method!='POST':continue
            for origin in (None,'https://evil.test',ORIGIN+'/',ORIGIN+'/foo','null'):
                self.no_effect(self.post(path,origin=origin),403)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.login_challenge')[0][0],0)

    def test_session_get_rejects_foreign_origin_and_cross_site_metadata(self):
        self.assertEqual(self.login().status_code,200)
        for headers in ({'Origin':'https://evil.test'},{'Sec-Fetch-Site':'cross-site'},{'Sec-Fetch-Site':'same-site'}):
            self.no_effect(self.client.get('/api/auth/session',base_url=ORIGIN,headers=headers),403)

    def test_implicit_methods_and_unknown_auth_paths_deny(self):
        for path,method in AUTH_METHODS.items():
            for other in {'OPTIONS','HEAD','PUT','DELETE','GET','POST'}-{method}:
                self.no_effect(self.client.open(path,method=other,base_url=ORIGIN,json={},headers={'Origin':ORIGIN}),403)
        self.no_effect(self.post('/api/auth/bootstrap'),403)
        self.no_effect(self.post('/api/auth/login/future'),403)

    def test_http_and_forwarded_headers_are_not_tls(self):
        response=self.client.post('/api/auth/challenge',base_url='http://hc.test',json={},
            headers={'Origin':ORIGIN,'X-Forwarded-Proto':'https','X-Forwarded-For':'127.0.0.1'})
        self.no_effect(response,403)

    def test_json_type_size_and_forged_principal_fields_deny(self):
        self.no_effect(self.client.post('/api/auth/challenge',base_url=ORIGIN,data='{}',headers={'Origin':ORIGIN}),415)
        self.no_effect(self.post('/api/auth/challenge',[]),400)
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':PASSWORD,'role':'owner'}),400)
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':'x'*5000}),413)
        self.no_effect(self.post('/api/auth/login',{'username':'owner','password':'\ud800'*15}),400)

    def test_login_rate_limit_shared_across_store_instances(self):
        app2=self.make_app(self.other);client2=app2.test_client()
        for i in range(5):self.no_effect(self.login(password=WRONG,client=self.client if i%2 else client2),401)
        self.no_effect(self.login(client=client2),429)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.session')[0][0],0)

    def test_rate_limit_expires_by_database_time(self):
        for _ in range(5):self.login(password=WRONG)
        self.no_effect(self.login(),429)
        self.sql("UPDATE hc_identity.rate_bucket SET expires_at=clock_timestamp()-interval '1 second'")
        self.assertEqual(self.login().status_code,200)

    def test_forwarded_source_cannot_bypass_rate_limit(self):
        for i in range(6):
            csrf=self.challenge()
            response=self.post('/api/auth/login',{'username':'owner','password':WRONG},
                headers={'X-HC-Login-CSRF':csrf,'X-Forwarded-For':f'198.51.100.{i}'})
            self.no_effect(response,401 if i<5 else 429)

    def test_challenge_creation_has_shared_limit(self):
        for _ in range(20):self.challenge()
        self.no_effect(self.post('/api/auth/challenge'),429)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.login_challenge')[0][0],20)

    def test_kdf_global_admission_is_nonblocking_and_releases(self):
        csrf=self.challenge()
        with psycopg.connect(self.admin_dsn) as connection:
            connection.execute('SELECT pg_advisory_xact_lock(%s,%s)',KDF_LOCK)
            with patch('identity_login_store.check_password_hash',side_effect=AssertionError('KDF must not run')):
                response=self.post('/api/auth/login',{'username':'owner','password':PASSWORD},headers={'X-HC-Login-CSRF':csrf})
                self.no_effect(response,429)
                self.assertEqual(response.get_json()['error'],'authentication_busy')
                self.assertEqual(response.headers['Retry-After'],'1')
        self.assertEqual(self.login().status_code,200)

    def test_successful_login_rotates_and_revokes_previous_cookie(self):
        self.assertEqual(self.login().status_code,200)
        before=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.assertEqual(self.login().status_code,200)
        after=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.assertNotEqual(before,after)
        self.assertIsNone(self.other.resolve(before))
        self.assertIsNotNone(self.other.resolve(after))

    def test_independent_python_process_observes_shared_login_rate_limit(self):
        for _ in range(5):self.no_effect(self.login(password=WRONG),401)
        csrf=self.challenge();cookie=self.client.get_cookie(LOGIN_COOKIE,domain='hc.test').value
        code="""import json,sys,psycopg
sys.path.insert(0,'/src/infra/backend')
from identity_login_store import LoginStore,AuthFailure
d=json.load(sys.stdin)
s=LoginStore(lambda:psycopg.connect(d['dsn']),d['generation'],d['installation'])
r=s.authenticate('owner',d['password'],d['cookie'],d['csrf'],'127.0.0.1')
print(r.status if isinstance(r,AuthFailure) else 200)
"""
        result=subprocess.run([sys.executable,'-B','-c',code],
            input=json.dumps({'dsn':self.runtime_dsn,'generation':GENERATION,'installation':INSTALLATION,
                              'password':PASSWORD,'cookie':cookie,'csrf':csrf}),
            capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.strip(),'429')
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.session')[0][0],0)

    def test_logout_requires_csrf_and_revokes_across_workers(self):
        csrf=self.login().get_json()['csrf']
        token=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.no_effect(self.post('/api/auth/logout'),403)
        self.assertIsNotNone(self.other.resolve(token))
        self.no_effect(self.post('/api/auth/logout',headers={'X-HC-CSRF':csrf}),200)
        self.assertIsNone(self.other.resolve(token))
        self.assertIsNone(self.client.get_cookie(COOKIE,domain='hc.test'))
        self.no_effect(self.session(),401)

    def test_reauthentication_rotates_and_preserves_absolute_deadline(self):
        csrf=self.login().get_json()['csrf']
        old=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.sql("UPDATE hc_identity.session SET authenticated_at=clock_timestamp()-interval '6 minutes'")
        deadline=self.sql('SELECT expires_at,created_at FROM hc_identity.session WHERE token_hash=%s',(digest('session',old),))[0]
        self.assertFalse(self.session().get_json()['fresh'])
        response=self.post('/api/auth/reauthenticate',{'password':PASSWORD},headers={'X-HC-CSRF':csrf})
        self.no_effect(response,200)
        new=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.assertNotEqual(old,new);self.assertIsNone(self.other.resolve(old))
        self.assertEqual(deadline,self.sql('SELECT expires_at,created_at FROM hc_identity.session WHERE token_hash=%s',(digest('session',new),))[0])
        self.assertTrue(self.session().get_json()['fresh'])
        self.assertNotEqual(response.get_json()['csrf'],csrf)

    def test_wrong_reauth_password_and_missing_csrf_never_refresh(self):
        csrf=self.login().get_json()['csrf']
        self.sql("UPDATE hc_identity.session SET authenticated_at=clock_timestamp()-interval '6 minutes'")
        self.no_effect(self.post('/api/auth/reauthenticate',{'password':PASSWORD}),403)
        self.no_effect(self.post('/api/auth/reauthenticate',{'password':WRONG},headers={'X-HC-CSRF':csrf}),401)
        self.assertFalse(self.session().get_json()['fresh'])

    def test_revoked_disabled_expired_and_version_changed_sessions_are_rejected(self):
        self.assertEqual(self.login().status_code,200)
        self.sql('UPDATE hc_identity.principal SET auth_version=auth_version+1')
        self.no_effect(self.session(),401)
        self.assertEqual(self.login().status_code,200)
        self.sql('UPDATE hc_identity.principal SET active=false')
        self.no_effect(self.session(),401)

    def test_principal_changed_during_password_check_cannot_get_new_session(self):
        from identity_login_store import check_password_hash
        def concurrent_change(hashed,password):
            self.sql('UPDATE hc_identity.principal SET auth_version=auth_version+1')
            return check_password_hash(hashed,password)
        with patch('identity_login_store.check_password_hash',side_effect=concurrent_change):
            self.no_effect(self.login(),401)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.session')[0][0],0)

    def test_malformed_stored_hash_never_falls_back_to_success(self):
        self.sql("UPDATE hc_identity.credential SET password_hash='plaintext-not-a-hash'")
        self.no_effect(self.login(),503)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.session')[0][0],0)

    def test_store_and_audit_failure_never_issue_session(self):
        self.sql('REVOKE INSERT ON hc_identity.event FROM login_runtime')
        try:
            self.no_effect(self.login(),503)
            self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.session')[0][0],0)
        finally:self.sql('GRANT INSERT ON hc_identity.event TO login_runtime')
        bad=LoginStore(lambda:psycopg.connect(self.runtime_dsn+' port=1',connect_timeout=1),GENERATION,INSTALLATION)
        self.no_effect(self.post('/api/auth/challenge',client=self.make_app(bad).test_client()),503)

    def test_bootstrap_complete_then_real_login(self):
        self.clear_owner()
        token=self.bootstrap.prepare()
        self.assertNotIn(token,str(self.sql('SELECT * FROM hc_identity.bootstrap')))
        person=self.bootstrap.complete(token,'new-owner',PASSWORD)
        self.assertEqual(self.sql("SELECT role FROM hc_identity.binding WHERE principal_id=%s",(person,)),[('owner',)])
        self.no_effect(self.login(username='new-owner'),200)
        self.assertEqual(self.session().get_json()['principal_id'],person)

    def test_bootstrap_single_use_expiry_and_no_existing_owner(self):
        with self.assertRaises(ValueError):self.bootstrap.prepare()
        self.clear_owner();token=self.bootstrap.prepare()
        with self.assertRaises(ValueError):self.bootstrap.prepare()
        self.sql("UPDATE hc_identity.bootstrap SET expires_at=clock_timestamp()-interval '1 second'")
        with self.assertRaises(ValueError):self.bootstrap.complete(token,'new-owner',PASSWORD)
        new=self.bootstrap.prepare()
        self.bootstrap.complete(new,'new-owner',PASSWORD)
        with self.assertRaises(ValueError):self.bootstrap.complete(new,'new-owner',PASSWORD)
        self.sql("UPDATE hc_identity.principal SET active=false")
        with self.assertRaises(ValueError):self.bootstrap.prepare()

    def test_bootstrap_wrong_installation_or_generation_denied(self):
        self.clear_owner();token=self.bootstrap.prepare()
        for gen,installation in [(str(uuid4()),INSTALLATION),(GENERATION,str(uuid4()))]:
            wrong=LocalBootstrap(lambda:psycopg.connect(self.admin_dsn),gen,installation)
            with self.assertRaises(ValueError):wrong.complete(token,'new-owner',PASSWORD)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.principal')[0][0],0)

    def test_bootstrap_audit_failure_rolls_back_owner_and_token_consumption(self):
        self.clear_owner();token=self.bootstrap.prepare()
        self.sql("ALTER TABLE hc_identity.event ADD CONSTRAINT lab_reject_bootstrap CHECK(action<>'identity.bootstrap.complete')")
        try:
            with self.assertRaises(StoreUnavailable):self.bootstrap.complete(token,'new-owner',PASSWORD)
            self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.principal')[0][0],0)
            self.assertEqual(self.sql('SELECT consumed_at FROM hc_identity.bootstrap'),[(None,)])
        finally:self.sql('ALTER TABLE hc_identity.event DROP CONSTRAINT lab_reject_bootstrap')
        self.assertIsInstance(self.bootstrap.complete(token,'new-owner',PASSWORD),str)

    def test_bootstrap_concurrent_completion_creates_one_owner(self):
        self.clear_owner();token=self.bootstrap.prepare()
        def complete(name):
            try:return self.bootstrap.complete(token,name,PASSWORD)
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=2) as pool:people=list(pool.map(complete,['first-owner','second-owner']))
        self.assertEqual(sum(p is not None for p in people),1)
        self.assertEqual(self.sql("SELECT count(*) FROM hc_identity.binding WHERE role='owner'")[0][0],1)

    def test_runtime_cannot_bootstrap_or_modify_credentials(self):
        self.clear_owner()
        runtime=LocalBootstrap(lambda:psycopg.connect(self.runtime_dsn),GENERATION,INSTALLATION)
        with self.assertRaises(StoreUnavailable):runtime.prepare()
        for query in ('SELECT * FROM hc_identity.bootstrap','DELETE FROM hc_identity.credential',
                      'UPDATE hc_identity.credential SET password_hash=password_hash',
                      'DELETE FROM hc_identity.binding','UPDATE hc_identity.principal SET active=false'):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with psycopg.connect(self.runtime_dsn) as c:c.execute(query)

    def test_ingest_and_sql_cannot_read_login_credentials_or_challenges(self):
        for role in ('login_ingest','login_sql'):
            for table in ('credential','bootstrap','login_challenge','session','rate_bucket'):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with psycopg.connect(self.admin_dsn.replace('user=postgres','user='+role)) as c:c.execute('SELECT * FROM hc_identity.'+table)

    def test_audit_has_no_password_cookie_csrf_or_raw_name_in_rate_table(self):
        response=self.login();token=self.client.get_cookie(COOKIE,domain='hc.test').value
        csrf=response.get_json()['csrf']
        data=str(self.sql('SELECT * FROM hc_identity.event'))
        for secret in (PASSWORD,token,csrf,self.hashed):self.assertNotIn(secret,data)
        rate=str(self.sql('SELECT * FROM hc_identity.rate_bucket'))
        self.assertNotIn('owner',rate);self.assertNotIn('127.0.0.1',rate)
        self.assertIn('identity.login',data)

    def test_cli_private_files_and_prepare_output_do_not_disclose_token(self):
        self.clear_owner()
        spec=importlib.util.spec_from_file_location('bootstrap_cli','/src/scripts/identity_bootstrap.py')
        cli=importlib.util.module_from_spec(spec);spec.loader.exec_module(cli)
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);dsn=root/'dsn';generation=root/'generation';token=root/'bootstrap'
            cli.private_write(dsn,self.admin_dsn);cli.private_write(generation,GENERATION)
            result=subprocess.run([sys.executable,'-B','/src/scripts/identity_bootstrap.py','prepare',
                '--dsn-file',str(dsn),'--generation-file',str(generation),'--installation-id',INSTALLATION,
                '--bootstrap-file',str(token)],capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue(json.loads(result.stdout)['ok'])
            secret=cli.private_read(token);self.assertNotIn(secret,result.stdout)
            self.assertEqual(token.stat().st_mode&0o777,0o600)
            link=root/'link';link.symlink_to(token)
            with self.assertRaises(OSError):cli.private_read(link)
            token.chmod(0o644)
            with self.assertRaises(ValueError):cli.private_read(token)


if __name__=='__main__':unittest.main(verbosity=2)
