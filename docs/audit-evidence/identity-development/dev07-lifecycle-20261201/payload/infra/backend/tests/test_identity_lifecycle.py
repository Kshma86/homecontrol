"""Isolated PostgreSQL/Flask lifecycle acceptance; synthetic fixtures only."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import UUID,uuid4

from flask import Flask
import psycopg

from identity_http import COOKIE,POLICY,install_identity_boundary
from identity_lifecycle_http import LIFECYCLE_METHODS,LifecycleProtocol
from identity_lifecycle_store import GrantScope,LifecycleStore,LIFECYCLE_LOCK
from identity_login_http import LOGIN_COOKIE
from identity_login_store import encode_password,session_csrf,AuthFailure
from identity_store import StoreUnavailable,digest

ORIGIN='https://hc.test'
INSTALLATION='00000000-0000-0000-0000-000000000001'
OTHER='00000000-0000-0000-0000-000000000002'
GENERATION='00000000-0000-0000-0000-000000000003'
PASSWORD='Synthetic lifecycle password 2026!'
NEW_PASSWORD='Changed synthetic password 2026!'


class LifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base=os.environ['HC_IDENTITY_LAB_DSN']
        if 'host=hc-identity-session-db' not in base:raise RuntimeError('isolated_lab_required')
        cls.admin_dsn=base.replace('dbname=identity_lab','dbname=identity_lifecycle_lab')
        cls.reader_dsn=cls.admin_dsn.replace('user=postgres','user=lifecycle_reader')
        cls.writer_dsn=cls.admin_dsn.replace('user=postgres','user=lifecycle_writer')
        with psycopg.connect(base,autocommit=True) as c:c.execute('CREATE DATABASE identity_lifecycle_lab')
        with psycopg.connect(cls.admin_dsn) as c:
            for name in ('082_identity_foundation.sql','083_identity_login.sql','084_identity_lifecycle.sql'):
                c.execute((Path('/src/infra/db/candidates')/name).read_text())
            for role in ('lifecycle_reader','lifecycle_writer','lifecycle_ingest','lifecycle_sql'):
                c.execute(f'CREATE ROLE {role} LOGIN NOINHERIT')
            for role in ('lifecycle_reader','lifecycle_writer'):
                c.execute(f'GRANT USAGE ON SCHEMA hc_identity TO {role}')
                c.execute(f'GRANT SELECT ON ALL TABLES IN SCHEMA hc_identity TO {role}')
                c.execute(f'REVOKE ALL ON hc_identity.bootstrap,hc_identity.event FROM {role}')
                c.execute(f'GRANT INSERT,UPDATE ON hc_identity.session,hc_identity.service_token TO {role}')
                c.execute(f'GRANT INSERT,UPDATE,DELETE ON hc_identity.login_challenge,hc_identity.rate_bucket TO {role}')
                c.execute(f'GRANT INSERT ON hc_identity.event TO {role}')
                c.execute(f'GRANT USAGE ON ALL SEQUENCES IN SCHEMA hc_identity TO {role}')
            c.execute('GRANT INSERT ON hc_identity.principal,hc_identity.credential,hc_identity.binding,hc_identity.invitation TO lifecycle_writer')
            c.execute('GRANT UPDATE(password_hash) ON hc_identity.credential TO lifecycle_writer')
            c.execute('GRANT UPDATE(active,auth_version) ON hc_identity.principal TO lifecycle_writer')
            c.execute('GRANT UPDATE(consumed_at,revoked_at) ON hc_identity.invitation TO lifecycle_writer')
        cls.hashed=encode_password(PASSWORD)

    def sql(self,query,params=()):
        with psycopg.connect(self.admin_dsn) as c:
            result=c.execute(query,params)
            return result.fetchall() if result.description else None

    def user(self,name,role='family',*,actions=None,resource='device:1',installation=INSTALLATION,seconds=None):
        person=str(uuid4())
        self.sql("INSERT INTO hc_identity.principal(id,kind) VALUES (%s,'human')",(person,))
        self.sql('INSERT INTO hc_identity.credential(principal_id,login_name,password_hash) VALUES (%s,%s,%s)',(person,name,self.hashed))
        if seconds is None and role in ('guest','support'):seconds=86400
        self.sql("""INSERT INTO hc_identity.binding(principal_id,installation_id,role,resource,actions,expires_at)
            VALUES (%s,%s,%s,%s,%s,CASE WHEN %s::integer IS NULL THEN NULL ELSE clock_timestamp()+(%s*interval '1 second') END)""",
            (person,installation,role,resource,actions if actions is not None else POLICY['human_roles'][role]['permissions'],seconds,seconds))
        return person

    def setUp(self):
        self.sql('TRUNCATE hc_identity.event,hc_identity.session,hc_identity.service_token,hc_identity.invitation,hc_identity.binding,hc_identity.credential,hc_identity.principal,hc_identity.bootstrap,hc_identity.rate_bucket,hc_identity.login_challenge RESTART IDENTITY CASCADE')
        self.owner=self.user('owner','owner',resource='*')
        self.store=self.make_store();self.other=self.make_store()
        self.effects=[];self.app=self.make_app(self.store);self.client=self.app.test_client()
        response=self.login(self.client,'owner');self.assertEqual(response.status_code,200)
        self.csrf=response.get_json()['csrf']
        self.token=self.client.get_cookie(COOKIE,domain='hc.test').value

    def make_store(self,writer=None):
        return LifecycleStore(lambda:psycopg.connect(self.reader_dsn,connect_timeout=2),GENERATION,INSTALLATION,
            writer_connect=writer or (lambda:psycopg.connect(self.writer_dsn,connect_timeout=2)),
            invitation_scopes={'all':GrantScope(INSTALLATION,'*'),'device':GrantScope(INSTALLATION,'device:1'),
                'other-device':GrantScope(INSTALLATION,'device:2'),'installation':GrantScope(INSTALLATION,'installation'),
                'foreign':GrantScope(OTHER,'device:1')})

    def make_app(self,store):
        app=Flask('lifecycle-lab',static_folder=None)
        protocol=LifecycleProtocol(store,ORIGIN)
        install_identity_boundary(app,store,origin=ORIGIN,resolve_resource=lambda *args:None,auth_protocol=protocol)
        @app.before_request
        def late_hook():self.effects.append('startup')
        return app

    def post(self,path,body=None,*,client=None,csrf=None,origin=ORIGIN,headers=None):
        headers=dict(headers or {})
        if origin is not None:headers['Origin']=origin
        if csrf is not None:headers['X-HC-CSRF']=csrf
        return (client or self.client).post(path,base_url=ORIGIN,json={} if body is None else body,headers=headers)

    def login(self,client,name,password=PASSWORD):
        challenge=self.post('/api/auth/challenge',client=client)
        if challenge.status_code!=200:return challenge
        return self.post('/api/auth/login',{'username':name,'password':password},client=client,
                         headers={'X-HC-Login-CSRF':challenge.get_json()['login_csrf']})

    def get(self,path,client=None,headers=None):return (client or self.client).get(path,base_url=ORIGIN,headers=headers or {})

    def expect(self,response,status):
        self.assertEqual(response.status_code,status,response.get_data(as_text=True))
        self.assertEqual(self.effects,[])
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    def invite(self,*,client=None,csrf=None,role='family',scope='device',actions=None,seconds=3600):
        return self.post('/api/auth/invitations',{'role':role,'scope':scope,'actions':actions or ['device.read'],
            'duration_seconds':seconds},client=client,csrf=self.csrf if csrf is None else csrf)

    def accept(self,token,*,client=None,name='new-user'):
        client=client or self.app.test_client()
        response=self.post('/api/auth/challenge',client=client)
        self.assertEqual(response.status_code,200)
        return self.post('/api/auth/invitations/accept',{'token':token,'username':name,'password':PASSWORD},
            client=client,headers={'X-HC-Login-CSRF':response.get_json()['login_csrf']})

    def test_self_session_listing_has_opaque_ids_and_no_secrets(self):
        response=self.get('/api/auth/sessions');self.expect(response,200)
        item=response.get_json()['items'][0]
        self.assertTrue(item['current']);self.assertIn('id',item)
        for secret in (self.token,self.csrf,digest('session',self.token),'password_hash','token_hash'):
            self.assertNotIn(secret,response.get_data(as_text=True))

    def test_targeted_self_session_revocation_seen_by_second_store(self):
        extra=self.app.test_client();self.assertEqual(self.login(extra,'owner').status_code,200)
        extra_token=extra.get_cookie(COOKIE,domain='hc.test').value
        session_id=self.sql('SELECT public_id FROM hc_identity.session WHERE token_hash=%s',(digest('session',extra_token),))[0][0]
        self.expect(self.post('/api/auth/sessions/revoke',{'session_id':str(session_id)},csrf=self.csrf),200)
        self.assertIsNone(self.other.resolve(extra_token));self.assertIsNotNone(self.other.resolve(self.token))

    def test_foreign_session_id_is_hidden_and_unchanged(self):
        person=self.user('family');other=self.app.test_client();self.login(other,'family')
        token=other.get_cookie(COOKIE,domain='hc.test').value
        sid=str(self.sql('SELECT public_id FROM hc_identity.session WHERE token_hash=%s',(digest('session',token),))[0][0])
        self.expect(self.post('/api/auth/sessions/revoke',{'session_id':sid},csrf=self.csrf),404)
        self.assertEqual(self.other.resolve(token).principal_id,person)

    def test_revoke_others_keeps_current_and_current_revoke_deletes_cookie(self):
        extra=self.app.test_client();self.login(extra,'owner')
        old=extra.get_cookie(COOKIE,domain='hc.test').value
        self.expect(self.post('/api/auth/sessions/revoke',{'others':True},csrf=self.csrf),200)
        self.assertIsNone(self.other.resolve(old));self.assertIsNotNone(self.other.resolve(self.token))
        sid=str(self.sql('SELECT public_id FROM hc_identity.session WHERE token_hash=%s',(digest('session',self.token),))[0][0])
        self.expect(self.post('/api/auth/sessions/revoke',{'session_id':sid},csrf=self.csrf),200)
        self.assertIsNone(self.client.get_cookie(COOKIE,domain='hc.test'))
        self.assertIsNone(self.other.resolve(self.token))

    def test_password_change_rotates_version_and_all_old_sessions(self):
        extra=self.app.test_client();self.login(extra,'owner');old=extra.get_cookie(COOKIE,domain='hc.test').value
        deadline=self.sql('SELECT expires_at,created_at FROM hc_identity.session WHERE token_hash=%s',(digest('session',self.token),))[0]
        response=self.post('/api/auth/password',{'current_password':PASSWORD,'new_password':NEW_PASSWORD},csrf=self.csrf)
        self.expect(response,200)
        new=self.client.get_cookie(COOKIE,domain='hc.test').value
        self.assertIsNone(self.other.resolve(old));self.assertIsNone(self.other.resolve(self.token))
        self.assertIsNotNone(self.other.resolve(new))
        self.assertEqual(deadline,self.sql('SELECT expires_at,created_at FROM hc_identity.session WHERE token_hash=%s',(digest('session',new),))[0])
        self.assertEqual(self.sql('SELECT auth_version FROM hc_identity.principal WHERE id=%s',(self.owner,))[0][0],2)
        self.expect(self.login(self.app.test_client(),'owner'),401)
        self.expect(self.login(self.app.test_client(),'owner',NEW_PASSWORD),200)

    def test_wrong_password_does_not_change_hash_version_or_session(self):
        before=self.sql('SELECT password_hash FROM hc_identity.credential WHERE principal_id=%s',(self.owner,))
        self.expect(self.post('/api/auth/password',{'current_password':NEW_PASSWORD,'new_password':NEW_PASSWORD},csrf=self.csrf),400)
        self.expect(self.post('/api/auth/password',{'current_password':'Wrong synthetic current password','new_password':NEW_PASSWORD},csrf=self.csrf),401)
        self.assertEqual(before,self.sql('SELECT password_hash FROM hc_identity.credential WHERE principal_id=%s',(self.owner,)))
        self.assertIsNotNone(self.other.resolve(self.token))

    def test_credential_trigger_alone_invalidates_old_sessions(self):
        self.sql('UPDATE hc_identity.credential SET password_hash=%s WHERE principal_id=%s',(encode_password(NEW_PASSWORD),self.owner))
        self.assertIsNone(self.other.resolve(self.token))
        self.assertEqual(self.sql('SELECT auth_version FROM hc_identity.principal WHERE id=%s',(self.owner,))[0][0],2)

    def test_password_change_revokes_pending_issued_invites(self):
        invitation=self.invite().get_json()['token']
        self.expect(self.post('/api/auth/password',{'current_password':PASSWORD,'new_password':NEW_PASSWORD},csrf=self.csrf),200)
        self.expect(self.accept(invitation),403)

    def test_password_audit_failure_rolls_back_everything(self):
        self.sql("ALTER TABLE hc_identity.event ADD CONSTRAINT lab_reject CHECK(action<>'identity.password.change')")
        try:
            self.expect(self.post('/api/auth/password',{'current_password':PASSWORD,'new_password':NEW_PASSWORD},csrf=self.csrf),503)
            self.assertEqual(self.sql('SELECT auth_version FROM hc_identity.principal WHERE id=%s',(self.owner,))[0][0],1)
            self.assertIsNotNone(self.other.resolve(self.token))
        finally:self.sql('ALTER TABLE hc_identity.event DROP CONSTRAINT lab_reject')

    def test_fresh_auth_required_for_sensitive_lifecycle_changes(self):
        self.sql("UPDATE hc_identity.session SET authenticated_at=clock_timestamp()-interval '6 minutes'")
        for path,body in [('/api/auth/sessions/revoke',{'others':True}),
            ('/api/auth/password',{'current_password':PASSWORD,'new_password':NEW_PASSWORD}),
            ('/api/auth/invitations',{'role':'family','scope':'device','actions':['device.read'],'duration_seconds':3600})]:
            self.expect(self.post(path,body,csrf=self.csrf),403)

    def test_invite_creates_new_scoped_human_then_normal_login(self):
        response=self.invite();self.expect(response,201);data=response.get_json()
        self.assertNotIn(data['token'],str(self.sql('SELECT * FROM hc_identity.invitation')))
        self.expect(self.accept(data['token']),201)
        client=self.app.test_client();self.expect(self.login(client,'new-user'),200)
        actor=self.other.resolve(client.get_cookie(COOKIE,domain='hc.test').value)
        self.assertEqual(actor.kind,'human')
        self.assertEqual(actor.grants,((INSTALLATION,'family','device:1',('device.read',)),))
        self.expect(self.accept(data['token'],name='second-user'),403)

    def test_invite_metadata_never_reveals_token_or_hash(self):
        issued=self.invite().get_json()
        response=self.get('/api/auth/invitations');self.expect(response,200)
        self.assertEqual(response.get_json()['items'][0]['id'],issued['id'])
        for secret in (issued['token'],digest('invitation',issued['token']),'token_hash'):
            self.assertNotIn(secret,response.get_data(as_text=True))

    def test_invitation_expiry_revocation_and_generation_deny_acceptance(self):
        issued=self.invite().get_json()
        self.expect(self.post('/api/auth/invitations/revoke',{'invitation_id':issued['id']},csrf=self.csrf),200)
        self.expect(self.accept(issued['token']),403)
        issued=self.invite().get_json()
        self.sql("UPDATE hc_identity.invitation SET expires_at=clock_timestamp()-interval '1 second' WHERE id=%s",(issued['id'],))
        self.expect(self.accept(issued['token']),403)
        issued=self.invite().get_json();self.sql('UPDATE hc_identity.invitation SET generation=%s WHERE id=%s',(str(uuid4()),issued['id']))
        self.expect(self.accept(issued['token']),403)

    def test_guest_support_expiry_and_no_wildcard_or_owner_invites(self):
        self.expect(self.invite(role='owner',scope='all'),403)
        self.expect(self.invite(role='guest',scope='all'),403)
        self.expect(self.invite(role='guest',scope='installation'),403)
        self.expect(self.invite(role='support',seconds=86401),403)
        issued=self.invite(role='guest').get_json();self.expect(self.accept(issued['token']),201)
        self.assertIsNotNone(self.sql("SELECT expires_at FROM hc_identity.binding WHERE role='guest'")[0][0])

    def test_unknown_actions_scope_and_cross_installation_cannot_be_granted(self):
        for kwargs in ({'actions':['unknown.superuser']},{'scope':'foreign'},{'scope':'missing'},
                       {'role':'family','actions':['identity.users.manage']},{'seconds':True}):
            self.expect(self.invite(**kwargs),403)

    def test_admin_cannot_exceed_own_action_or_resource_ceiling(self):
        person=self.user('admin','admin',resource='installation',actions=['identity.users.manage'])
        self.sql("INSERT INTO hc_identity.binding(principal_id,installation_id,role,resource,actions) VALUES (%s,%s,'admin','device:1',ARRAY['device.read'])",(person,INSTALLATION))
        client=self.app.test_client();csrf=self.login(client,'admin').get_json()['csrf']
        self.expect(self.invite(client=client,csrf=csrf),201)
        self.expect(self.invite(client=client,csrf=csrf,actions=['device.control']),403)
        self.expect(self.invite(client=client,csrf=csrf,scope='other-device'),403)
        self.expect(self.invite(client=client,csrf=csrf,role='admin',scope='all',actions=['identity.users.manage']),403)
        self.expect(self.invite(client=client,csrf=csrf,role='owner',scope='all'),403)

    def test_delegation_cannot_outlive_issuer_binding(self):
        self.user('admin','admin',resource='*',seconds=600)
        client=self.app.test_client();csrf=self.login(client,'admin').get_json()['csrf']
        self.expect(self.invite(client=client,csrf=csrf,seconds=3600),403)
        self.expect(self.invite(client=client,csrf=csrf,seconds=120),201)

    def test_acceptance_rechecks_issuer_grants_and_active_status(self):
        person=self.user('admin','admin',resource='*')
        client=self.app.test_client();csrf=self.login(client,'admin').get_json()['csrf']
        issued=self.invite(client=client,csrf=csrf).get_json()
        self.sql("UPDATE hc_identity.binding SET actions=ARRAY['identity.users.manage'] WHERE principal_id=%s",(person,))
        self.expect(self.accept(issued['token']),403)
        self.sql('UPDATE hc_identity.principal SET active=false WHERE id=%s',(person,))
        self.expect(self.accept(issued['token']),403)

    def test_logged_in_browser_and_missing_enrollment_challenge_are_rejected(self):
        issued=self.invite().get_json()
        self.expect(self.accept(issued['token'],client=self.client),409)
        self.expect(self.post('/api/auth/invitations/accept',{'token':issued['token'],'username':'new-user','password':PASSWORD},client=self.app.test_client()),403)

    def test_existing_login_name_cannot_be_taken_over_and_no_orphan_principal(self):
        issued=self.invite().get_json();before=self.sql('SELECT count(*) FROM hc_identity.principal')
        self.expect(self.accept(issued['token'],name='owner'),409)
        self.assertEqual(before,self.sql('SELECT count(*) FROM hc_identity.principal'))
        self.assertEqual(self.sql('SELECT consumed_at FROM hc_identity.invitation WHERE id=%s',(issued['id'],)),[(None,)])
        self.expect(self.accept(issued['token'],name='new-user'),201)

    def test_membership_deadline_is_not_extended_by_late_acceptance(self):
        issued=self.invite().get_json()
        deadline=self.sql('SELECT membership_expires_at FROM hc_identity.invitation WHERE id=%s',(issued['id'],))[0][0]
        self.expect(self.accept(issued['token']),201)
        actual=self.sql("SELECT b.expires_at FROM hc_identity.binding b JOIN hc_identity.credential c ON c.principal_id=b.principal_id WHERE c.login_name='new-user'")[0][0]
        self.assertEqual(actual,deadline)

    def test_invite_acceptance_audit_failure_is_atomic(self):
        issued=self.invite().get_json();before=self.sql('SELECT count(*) FROM hc_identity.principal')
        self.sql("ALTER TABLE hc_identity.event ADD CONSTRAINT lab_reject CHECK(action<>'identity.invitation.accept')")
        try:
            self.expect(self.accept(issued['token']),503)
            self.assertEqual(before,self.sql('SELECT count(*) FROM hc_identity.principal'))
            self.assertEqual(self.sql('SELECT consumed_at FROM hc_identity.invitation WHERE id=%s',(issued['id'],)),[(None,)])
        finally:self.sql('ALTER TABLE hc_identity.event DROP CONSTRAINT lab_reject')

    def test_simultaneous_invite_acceptance_has_one_winner(self):
        issued=self.invite().get_json()
        def accept(name):
            client=self.app.test_client()
            return self.accept(issued['token'],client=client,name=name).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:statuses=list(pool.map(accept,['first-user','second-user']))
        self.assertEqual(statuses.count(201),1)
        self.assertTrue(all(s in (201,403,429) for s in statuses),statuses)
        self.assertEqual(self.sql('SELECT count(*) FROM hc_identity.principal')[0][0],2)

    def test_disable_human_revokes_sessions_and_outgoing_invites(self):
        person=self.user('admin','admin',resource='*');client=self.app.test_client();csrf=self.login(client,'admin').get_json()['csrf']
        old=client.get_cookie(COOKIE,domain='hc.test').value;issued=self.invite(client=client,csrf=csrf).get_json()
        self.expect(self.post('/api/auth/users/disable',{'principal_id':person},csrf=self.csrf),200)
        self.assertIsNone(self.other.resolve(old));self.expect(self.accept(issued['token']),403)
        self.expect(self.login(self.app.test_client(),'admin'),401)

    def test_admin_cannot_disable_owner_even_with_broad_grants(self):
        self.user('admin','admin',resource='*');client=self.app.test_client();csrf=self.login(client,'admin').get_json()['csrf']
        response=self.post('/api/auth/users/disable',{'principal_id':self.owner},client=client,csrf=csrf)
        self.expect(response,403);self.assertEqual(response.get_json()['error'],'owner_protected')
        self.assertIsNotNone(self.other.resolve(self.token))

    def test_self_disable_service_and_foreign_installation_are_denied(self):
        self.expect(self.post('/api/auth/users/disable',{'principal_id':self.owner},csrf=self.csrf),403)
        foreign=self.user('foreign',installation=OTHER)
        self.expect(self.post('/api/auth/users/disable',{'principal_id':foreign},csrf=self.csrf),404)
        service=str(uuid4());self.sql("INSERT INTO hc_identity.principal(id,kind) VALUES (%s,'service')",(service,))
        self.expect(self.post('/api/auth/users/disable',{'principal_id':service},csrf=self.csrf),404)

    def test_limited_admin_cannot_disable_more_powerful_admin(self):
        limited=self.user('limited','admin',resource='installation',actions=['identity.users.manage'])
        powerful=self.user('powerful','admin',resource='*')
        client=self.app.test_client();csrf=self.login(client,'limited').get_json()['csrf']
        self.expect(self.post('/api/auth/users/disable',{'principal_id':powerful},client=client,csrf=csrf),403)
        self.assertTrue(self.sql('SELECT active FROM hc_identity.principal WHERE id=%s',(powerful,))[0][0])

    def test_family_cannot_manage_users_or_invitations(self):
        self.user('family');client=self.app.test_client();csrf=self.login(client,'family').get_json()['csrf']
        self.expect(self.invite(client=client,csrf=csrf),403)
        self.expect(self.get('/api/auth/invitations',client),403)
        self.expect(self.post('/api/auth/users/disable',{'principal_id':self.owner},client=client,csrf=csrf),403)

    def test_foreign_invite_id_cannot_be_listed_or_revoked(self):
        issued=self.invite().get_json();self.user('admin','admin',resource='*')
        client=self.app.test_client();csrf=self.login(client,'admin').get_json()['csrf']
        self.assertEqual(self.get('/api/auth/invitations',client).get_json()['items'],[])
        self.expect(self.post('/api/auth/invitations/revoke',{'invitation_id':issued['id']},client=client,csrf=csrf),404)

    def test_all_new_mutations_require_origin_csrf_and_human_cookie(self):
        self.expect(self.post('/api/auth/sessions/revoke',{'others':1},csrf=self.csrf),400)
        for path,methods in LIFECYCLE_METHODS.items():
            if 'POST' not in methods or path.endswith('/accept'):continue
            self.expect(self.post(path,origin=None),403)
            self.expect(self.post(path),403)
            self.expect(self.post(path,headers={'Authorization':'Bearer hct_'+'a'*43}),401)
        self.expect(self.post('/api/auth/password',{'current_password':PASSWORD,'new_password':NEW_PASSWORD,'principal_id':self.owner},csrf=self.csrf),400)

    def test_implicit_methods_and_unknown_auth_lifecycle_paths_deny(self):
        for path,methods in LIFECYCLE_METHODS.items():
            for method in {'OPTIONS','HEAD','PUT','DELETE'}-methods:
                self.expect(self.client.open(path,method=method,base_url=ORIGIN,headers={'Origin':ORIGIN},json={}),403)
        self.expect(self.post('/api/auth/users/reset',csrf=self.csrf),403)

    def test_reader_cannot_change_credentials_and_writer_cannot_change_roles_or_bootstrap(self):
        with self.assertRaises(psycopg.errors.InsufficientPrivilege):
            with psycopg.connect(self.reader_dsn) as c:c.execute('UPDATE hc_identity.credential SET password_hash=password_hash')
        for query in ('UPDATE hc_identity.binding SET role=role','UPDATE hc_identity.invitation SET role=role',
                      'SELECT * FROM hc_identity.bootstrap','DELETE FROM hc_identity.event'):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with psycopg.connect(self.writer_dsn) as c:c.execute(query)

    def test_ingest_and_sql_cannot_read_or_call_trigger_function(self):
        for role in ('lifecycle_ingest','lifecycle_sql'):
            for query in ('SELECT * FROM hc_identity.invitation','SELECT * FROM hc_identity.credential',
                          "SELECT has_function_privilege(current_user,'hc_identity.invalidate_changed_credential()','EXECUTE')"):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with psycopg.connect(self.admin_dsn.replace('user=postgres','user='+role)) as c:c.execute(query)

    def test_writer_outage_never_changes_password(self):
        bad=self.make_store(writer=lambda:psycopg.connect(self.writer_dsn+' port=1',connect_timeout=1))
        client=self.make_app(bad).test_client();client.set_cookie(COOKIE,self.token,domain='hc.test',secure=True)
        self.expect(self.post('/api/auth/password',{'current_password':PASSWORD,'new_password':NEW_PASSWORD},client=client,csrf=self.csrf),503)
        self.assertIsNotNone(self.other.resolve(self.token))

    def test_lifecycle_busy_is_nonblocking_and_has_retry_header(self):
        with psycopg.connect(self.admin_dsn) as c:
            c.execute('SELECT pg_advisory_xact_lock(%s,%s)',LIFECYCLE_LOCK)
            response=self.post('/api/auth/sessions/revoke',{'others':True},csrf=self.csrf)
            self.expect(response,429);self.assertEqual(response.headers['Retry-After'],'1')

    def test_audit_never_contains_raw_password_cookie_csrf_or_invite_token(self):
        issued=self.invite().get_json();self.expect(self.accept(issued['token']),201)
        events=str(self.sql('SELECT * FROM hc_identity.event'))
        for secret in (PASSWORD,NEW_PASSWORD,self.token,self.csrf,issued['token']):self.assertNotIn(secret,events)

    def test_successful_lifecycle_audit_identifies_actor_and_changed_target(self):
        person=self.user('family')
        self.expect(self.post('/api/auth/users/disable',{'principal_id':person},csrf=self.csrf),200)
        event=self.sql("SELECT actor_id,resource FROM hc_identity.event WHERE action='identity.user.disable'")[0]
        self.assertEqual(event,(UUID(self.owner),'principal:'+person))

    def test_trigger_is_security_definer_with_fixed_search_path_and_no_public_execute(self):
        result=self.sql("""SELECT p.prosecdef,p.proconfig,has_function_privilege('lifecycle_reader',p.oid,'EXECUTE')
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            WHERE n.nspname='hc_identity' AND p.proname='invalidate_changed_credential'""")[0]
        self.assertEqual(result,(True,['search_path=pg_catalog'],False))


if __name__=='__main__':unittest.main(verbosity=2)
