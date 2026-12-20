"""Real PostgreSQL + Flask lab. Requires explicit HC_IDENTITY_LAB_DSN.

Never imports app.py or starts workers; two inline handlers are AST-extracted.
No production connection/mount/socket/credentials; all identities are synthetic.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from flask import Flask, jsonify, request
import psycopg

from identity_http import COOKIE, RULES, Resource, install_identity_boundary, set_session_cookie
from identity_resources import SliceResources
from identity_store import IdentityStore, StoreUnavailable, digest
from api_route_modules import register_admin_routes, register_sql_lab_routes
from network_monitor_routes import register_network_monitor_routes

ORIGIN = 'https://hc.test'
INSTALLATION = '00000000-0000-0000-0000-000000000001'
OTHER = '00000000-0000-0000-0000-000000000002'
GENERATION = '00000000-0000-0000-0000-000000000003'


class IdentitySliceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_dsn = os.environ['HC_IDENTITY_LAB_DSN']
        # A narrowly named internal-only lab host, no fallback DSN.
        if 'host=hc-identity-session-db' not in cls.admin_dsn:
            raise RuntimeError('explicit_isolated_lab_required')
        cls.runtime_dsn = cls.admin_dsn.replace('user=postgres', 'user=identity_runtime')
        with psycopg.connect(cls.admin_dsn, autocommit=True) as c:
            c.execute('CREATE DATABASE identity_empty')
        with psycopg.connect(cls.admin_dsn) as c:
            c.execute(Path('/src/infra/db/candidates/082_identity_foundation.sql').read_text())
            for role in ('identity_runtime', 'identity_ingest', 'identity_sql'):
                c.execute(f'CREATE ROLE {role} LOGIN NOINHERIT')
            c.execute('GRANT USAGE ON SCHEMA hc_identity TO identity_runtime')
            c.execute('GRANT SELECT ON ALL TABLES IN SCHEMA hc_identity TO identity_runtime')
            c.execute('REVOKE SELECT ON hc_identity.event FROM identity_runtime')
            c.execute('GRANT INSERT,UPDATE ON hc_identity.session,hc_identity.service_token TO identity_runtime')
            c.execute('GRANT INSERT ON hc_identity.event TO identity_runtime')
            c.execute('GRANT USAGE ON ALL SEQUENCES IN SCHEMA hc_identity TO identity_runtime')

    def sql(self, query, params=()):
        with psycopg.connect(self.admin_dsn) as c:
            result = c.execute(query, params)
            return result.fetchall() if result.description else None

    def setUp(self):
        self.sql('TRUNCATE hc_identity.event,hc_identity.session,hc_identity.service_token,hc_identity.binding,hc_identity.principal RESTART IDENTITY CASCADE')
        self.store = IdentityStore(lambda: psycopg.connect(self.runtime_dsn, connect_timeout=2), GENERATION)
        self.worker2 = IdentityStore(lambda: psycopg.connect(self.runtime_dsn, connect_timeout=2), GENERATION)
        self.person = self.principal()
        self.bind(self.person)
        self.issued = self.store.issue_session(self.person)
        self.calls = []
        self.resolver = SliceResources(INSTALLATION,
            containers={'backend': Resource(INSTALLATION, 'container:backend')},
            network_targets={'router': Resource(INSTALLATION, 'network:router'),
                             'other': Resource(OTHER, 'network:router')},
            devices={1: Resource(INSTALLATION, 'device:1'), 2: Resource(OTHER, 'device:2')},
            season_domains={'irrigation': Resource(INSTALLATION, 'season:irrigation')},
            radiator=Resource(INSTALLATION, 'device:radiator'),
            jobs={'mine': (Resource(INSTALLATION, 'job:mine'), self.person),
                  'foreign': (Resource(INSTALLATION, 'job:foreign'), str(uuid4())),
                  'legacy': (Resource(INSTALLATION, 'job:legacy'), None)})
        self.app = self.make_app(self.store)
        self.client = self.app.test_client()

    def principal(self, kind='human'):
        identity = str(uuid4())
        self.sql('INSERT INTO hc_identity.principal(id,kind) VALUES (%s,%s)', (identity, kind))
        return identity

    def bind(self, person, role='owner', installation=INSTALLATION, resource='*', actions=None, expires=None):
        if actions is None:
            from identity_http import POLICY
            actions = POLICY['permissions']
        self.sql('INSERT INTO hc_identity.binding(principal_id,installation_id,role,resource,actions,expires_at) VALUES (%s,%s,%s,%s,%s,%s)',
                 (person, installation, role, resource, actions, expires))

    def fake(self, name):
        def called(*args, **kwargs):
            self.calls.append(name)
            if name in ('run', 'preview', 'update_device_with_entity'):
                return {'ok': True}, 200
            return {'ok': True}
        return called

    def make_app(self, store):
        app = Flask('identity-lab', static_folder=None)
        install_identity_boundary(app, store, origin=ORIGIN, resolve_resource=self.resolver)
        service = Mock()
        for name in ('bootstrap_payload','parameters_payload','create_metric','create_device_with_entity',
                     'update_device_with_entity','payload','update_profile','activate','schema','run','preview',
                     'save_credentials','remove_credentials','retry','state_payload','submit'):
            setattr(service, name, self.fake(name))
        @app.before_request
        def startup_spy():
            self.calls.append('startup_hook')
        register_admin_routes(app, get_context_service=lambda: service, get_admin_service=lambda: service,
            get_process_binding_service=lambda: service, get_season_profile_service=lambda: service, json_ready=lambda v:v)
        register_sql_lab_routes(app, get_sql_lab_service=lambda: service, json_ready=lambda v:v)
        register_network_monitor_routes(app, lambda: service)
        # Inline radiator handlers, compiled unchanged, with only safe dependencies.
        tree = ast.parse(Path('/src/infra/backend/app.py').read_text())
        selected = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name in ('radiator_monitor','radiator_manual_command')]
        self.assertEqual(len(selected), 2)
        namespace = dict(app=app, request=request, jsonify=jsonify, json_ready=lambda v:v,
            get_radiator_monitor_service=lambda: service, get_radiator_manual_service=lambda: service,
            ManualCommandError=ValueError)
        exec(compile(ast.Module(body=selected, type_ignores=[]), '<actual-inline-radiator>', 'exec'), namespace)
        @app.get('/api/admin/future')
        def unknown():
            self.calls.append('unknown_handler')
            return jsonify(ok=True)
        return app

    def request(self, path='/api/admin/parameters', method='GET', *, issued=None, csrf=True,
                origin=ORIGIN, client=None, **kwargs):
        client = client or self.client
        issued = issued or self.issued
        client.set_cookie(COOKIE, issued.token, domain='hc.test', secure=True)
        headers = dict(kwargs.pop('headers', {}))
        if csrf:
            headers['X-HC-CSRF'] = issued.csrf
        if origin is not None:
            headers['Origin'] = origin
        return client.open(path, method=method, base_url=ORIGIN, headers=headers,
                           json=kwargs.pop('json', {}), **kwargs)

    def denied(self, response, status):
        # HEAD deliberately has no JSON body, including error responses.
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        self.assertEqual(self.calls, [])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_registered_slice_matches_all_21_explicit_policy_rules(self):
        actual = set()
        for rule in self.app.url_map.iter_rules():
            if rule.rule in RULES:
                for method in rule.methods - {'HEAD','OPTIONS'}:
                    actual.add((rule.rule, method))
        expected = {(r,m) for r,methods in RULES.items() for m in methods}
        self.assertEqual(actual, expected)
        self.assertEqual(len(actual), 21)

    def test_anonymous_all_explicit_methods_and_implicit_methods_have_no_effect(self):
        for rule, methods in RULES.items():
            path = rule.replace('<container_key>', 'backend').replace('<target_id>', 'router').replace('<int:device_id>', '1').replace('<domain>', 'irrigation').replace('<profile>', 'summer').replace('<job_id>', 'mine')
            for method in set(methods) | {'HEAD','OPTIONS'}:
                with self.subTest(path=path, method=method):
                    response = self.client.open(path, method=method, base_url=ORIGIN, json={})
                    self.denied(response, 401)

    def test_owner_reaches_real_admin_handler(self):
        self.assertEqual(self.request().status_code, 200)
        self.assertEqual(self.calls, ['startup_hook','parameters_payload'])

    def test_guest_all_21_explicit_rules_have_no_effect(self):
        self.sql("UPDATE hc_identity.binding SET role='guest',expires_at=clock_timestamp()+interval '1 hour'")
        for rule, methods in RULES.items():
            path = rule.replace('<container_key>', 'backend').replace('<target_id>', 'router').replace('<int:device_id>', '1').replace('<domain>', 'irrigation').replace('<profile>', 'summer').replace('<job_id>', 'mine')
            for method in methods:
                with self.subTest(path=path,method=method):
                    self.denied(self.request(path,method),403)

    def test_owner_all_21_handlers_are_reachable_with_existing_domain_checks(self):
        with patch('api_route_modules.docker_socket_request',return_value=('{}',None)), \
             patch('api_route_modules.docker_socket_containers',return_value=[]), \
             patch('host_operations_client.HostOperationsClient') as host:
            host.return_value.call.return_value={}
            for rule,methods in RULES.items():
                path=rule.replace('<container_key>','backend').replace('<target_id>','router').replace('<int:device_id>','1').replace('<domain>','irrigation').replace('<profile>','summer').replace('<job_id>','mine')
                for method in methods:
                    with self.subTest(path=path,method=method):
                        self.calls.clear()
                        body={}
                        if path=='/api/admin/shutdown' and method=='POST':body={'local_at':'2030-01-01T22:00','confirm':True}
                        if path=='/api/admin/shutdown' and method=='DELETE':body={'schedule_id':'synthetic','confirm':True}
                        response=self.request(path,method,json=body)
                        self.assertEqual(response.status_code,202 if '/restart' in path else 200,response.get_data(as_text=True))
                        self.assertIn('startup_hook',self.calls)

    def test_all_unsafe_cookie_rules_require_csrf_before_handler(self):
        for rule,methods in RULES.items():
            path=rule.replace('<container_key>','backend').replace('<target_id>','router').replace('<int:device_id>','1').replace('<domain>','irrigation').replace('<profile>','summer').replace('<job_id>','mine')
            for method in set(methods)-{'GET'}:
                with self.subTest(path=path,method=method):
                    self.denied(self.request(path,method,csrf=False),403)

    def test_family_cannot_admin_even_with_forged_headers_and_body(self):
        self.sql("UPDATE hc_identity.binding SET role='family'")
        self.denied(self.request('/api/admin/devices', 'POST', headers={'X-Actor-Role':'owner'},
                                json={'role':'owner','principal_id':self.person,'installation':INSTALLATION}), 403)

    def test_guest_and_support_roles_cannot_inherit_owner_actions(self):
        for role in ('guest','support'):
            self.sql("UPDATE hc_identity.binding SET role=%s,expires_at=clock_timestamp()+interval '1 hour'", (role,))
            self.denied(self.request('/api/sql-lab/query','POST'), 403)

    def test_admin_can_use_delegated_slice(self):
        self.sql("UPDATE hc_identity.binding SET role='admin'")
        self.assertEqual(self.request('/api/sql-lab/schema').status_code, 200)
        self.assertIn('schema', self.calls)

    def test_wrong_installation_denies(self):
        self.sql('UPDATE hc_identity.binding SET installation_id=%s', (OTHER,))
        self.denied(self.request(), 403)

    def test_network_target_scope_and_unknown_target(self):
        for target in ('other','missing'):
            self.denied(self.request('/api/debug/network/credentials/'+target, 'POST'), 403)
        self.assertEqual(self.request('/api/debug/network/credentials/router','POST').status_code, 200)
        self.assertIn('save_credentials', self.calls)

    def test_exact_device_scope_and_server_registry(self):
        self.sql("UPDATE hc_identity.binding SET resource='device:1'")
        self.denied(self.request('/api/admin/devices/2','PUT'), 403)
        self.denied(self.request('/api/admin/devices/999','PUT'), 403)
        self.assertEqual(self.request('/api/admin/devices/1','PUT').status_code, 200)

    def test_expired_binding_is_checked_each_request(self):
        self.sql("UPDATE hc_identity.binding SET expires_at=clock_timestamp()-interval '1 second'")
        self.denied(self.request(), 403)

    def test_grant_removal_seen_in_second_worker(self):
        client = self.make_app(self.worker2).test_client()
        self.sql('DELETE FROM hc_identity.binding')
        self.denied(self.request(client=client), 403)

    def test_revocation_seen_in_second_and_recreated_store(self):
        self.store.revoke_session(self.issued.token)
        for store in (self.worker2, IdentityStore(lambda: psycopg.connect(self.runtime_dsn), GENERATION)):
            self.denied(self.request(client=self.make_app(store).test_client()), 401)

    def test_principal_disable_and_version_change_invalidate_session(self):
        self.sql('UPDATE hc_identity.principal SET active=false')
        self.denied(self.request(), 401)
        self.sql('UPDATE hc_identity.principal SET active=true,auth_version=auth_version+1')
        self.denied(self.request(), 401)

    def test_idle_and_absolute_expiry(self):
        self.sql("UPDATE hc_identity.session SET last_seen_at=clock_timestamp()-interval '31 minutes'")
        self.denied(self.request(), 401)
        self.sql("UPDATE hc_identity.session SET last_seen_at=clock_timestamp(),expires_at=clock_timestamp()-interval '1 second'")
        self.denied(self.request(), 401)

    def test_access_does_not_extend_absolute_deadline(self):
        before = self.sql('SELECT expires_at FROM hc_identity.session')
        self.assertEqual(self.request().status_code, 200)
        self.assertEqual(before, self.sql('SELECT expires_at FROM hc_identity.session'))

    def test_generation_rotation_invalidates_old_sessions(self):
        store = IdentityStore(lambda: psycopg.connect(self.runtime_dsn), str(uuid4()))
        self.denied(self.request(client=self.make_app(store).test_client()), 401)

    def test_csrf_required_for_sql_post_even_read_only(self):
        self.denied(self.request('/api/sql-lab/query','POST',csrf=False), 403)
        self.assertEqual(self.request('/api/sql-lab/query','POST').status_code, 200)
        self.assertIn('run', self.calls)

    def test_missing_foreign_null_and_path_origin_deny(self):
        for origin in (None, 'https://evil.test', 'null', ORIGIN+'/', ORIGIN+'/foo'):
            self.denied(self.request('/api/sql-lab/query','POST',origin=origin), 403)

    def test_csrf_from_another_session_and_non_ascii_denied(self):
        other = self.store.issue_session(self.person)
        self.denied(self.request('/api/sql-lab/query','POST',csrf=False,headers={'X-HC-CSRF':other.csrf}), 403)
        self.denied(self.request('/api/sql-lab/query','POST',csrf=False,headers={'X-HC-CSRF':'hcc_'+'é'*43}), 403)

    def test_fresh_auth_required_for_sensitive_writes(self):
        self.sql("UPDATE hc_identity.session SET authenticated_at=clock_timestamp()-interval '6 minutes'")
        for path,method in [('/api/admin/shutdown','POST'),('/api/admin/containers/backend/restart','POST'),
                            ('/api/debug/network/credentials/router','DELETE'),('/api/admin/devices/1','PUT')]:
            self.denied(self.request(path,method), 403)

    def test_unknown_routes_and_options_deny_for_owner(self):
        for path,method in [('/api/admin/future','GET'),('/api/admin/parameters','OPTIONS'),('/api/unlisted','GET'),('/static/admin.js','GET')]:
            self.denied(self.request(path,method), 403)

    def test_head_requires_get_permission(self):
        self.sql("UPDATE hc_identity.binding SET role='family'")
        self.denied(self.request(method='HEAD'), 403)

    def test_http_and_forwarded_headers_do_not_supply_tls(self):
        response = self.client.get('/api/admin/parameters', base_url='http://hc.test',
            headers={'X-Forwarded-Proto':'https','X-Forwarded-Host':'hc.test','X-Actor-Role':'owner'})
        self.denied(response,403)

    def test_wrong_host_denies(self):
        self.denied(self.client.get('/api/admin/parameters',base_url='https://evil.test'),403)

    def test_store_outage_is_503_before_startup(self):
        unavailable = Mock()
        unavailable.resolve.side_effect = StoreUnavailable()
        self.denied(self.request(client=self.make_app(unavailable).test_client()),503)

    def test_audit_failure_is_503_before_effect(self):
        with patch.object(self.store,'audit',side_effect=StoreUnavailable()):
            self.denied(self.request(),503)

    def test_missing_schema_is_503(self):
        empty_dsn=self.runtime_dsn.replace('dbname=identity_lab','dbname=identity_empty')
        empty=IdentityStore(lambda:psycopg.connect(empty_dsn),GENERATION)
        self.denied(self.request(client=self.make_app(empty).test_client()),503)

    def test_missing_store_privilege_is_503(self):
        self.sql('REVOKE USAGE ON SCHEMA hc_identity FROM identity_runtime')
        try:
            self.denied(self.request(),503)
        finally:
            self.sql('GRANT USAGE ON SCHEMA hc_identity TO identity_runtime')

    def test_raw_tokens_never_stored_and_cookie_flags(self):
        values = str(self.sql('SELECT * FROM hc_identity.session'))
        self.assertNotIn(self.issued.token, values)
        self.assertNotIn(self.issued.csrf, values)
        self.assertNotIn(self.issued.token, repr(self.issued))
        with self.app.test_request_context(base_url=ORIGIN):
            response = jsonify(ok=True)
            set_session_cookie(response,self.issued)
            cookie = response.headers['Set-Cookie']
            for flag in ('Secure','HttpOnly','SameSite=Strict','Path=/'):
                self.assertIn(flag,cookie)
            self.assertNotIn('Domain=',cookie)

    def test_two_workers_resolve_same_session_concurrently(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            actors = list(pool.map(lambda s:s.resolve(self.issued.token), (self.store,self.worker2)))
        self.assertEqual([a.principal_id for a in actors],[self.person,self.person])

    def test_independent_python_process_observes_session_then_revocation(self):
        code="""import json,sys,psycopg
sys.path.insert(0,'/src/infra/backend')
from identity_store import IdentityStore
d=json.load(sys.stdin)
s=IdentityStore(lambda:psycopg.connect(d['dsn']),d['generation'])
a=s.resolve(d['token'])
print(a.principal_id if a else 'revoked')
"""
        def external():
            result=subprocess.run([sys.executable,'-B','-c',code],
                input=json.dumps({'dsn':self.runtime_dsn,'generation':GENERATION,'token':self.issued.token}),
                text=True,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            return result.stdout.strip()
        self.assertEqual(external(),self.person)
        self.store.revoke_session(self.issued.token)
        self.assertEqual(external(),'revoked')

    def test_real_connection_failure_is_503(self):
        store=IdentityStore(lambda:psycopg.connect(self.runtime_dsn+' port=1',connect_timeout=1),GENERATION)
        self.denied(self.request(client=self.make_app(store).test_client()),503)

    def test_service_explicit_device_control_reaches_domain_without_cookie_csrf(self):
        machine=self.principal('service')
        self.bind(machine,role=None,resource='device:radiator',actions=['device.control'])
        token=self.store.issue_service_token(machine)
        response=self.client.post('/api/admin/radiator-monitor/command',base_url=ORIGIN,
            headers={'Authorization':'Bearer '+token},json={})
        self.assertEqual(response.status_code,200)
        self.assertIn('submit',self.calls)

    def test_cookie_helper_refuses_http(self):
        with self.app.test_request_context(base_url='http://hc.test'):
            with self.assertRaises(ValueError):set_session_cookie(jsonify(ok=True),self.issued)

    def test_machine_cannot_inherit_human_owner(self):
        machine = self.principal('service')
        self.bind(machine,role='owner')
        token = self.store.issue_service_token(machine)
        response = self.client.post('/api/admin/shutdown',base_url=ORIGIN,headers={'Authorization':'Bearer '+token},json={})
        self.denied(response,403)

    def test_service_explicit_grant_and_revocation(self):
        machine = self.principal('service')
        self.bind(machine,role=None,actions=['integration.read'],resource='installation')
        token = self.store.issue_service_token(machine)
        actor = self.worker2.resolve(token,service=True)
        from identity_http import permitted
        self.assertTrue(permitted(actor,'integration.read',Resource(INSTALLATION,'installation')))
        self.assertFalse(permitted(actor,'sql.query',Resource(INSTALLATION,'installation')))
        self.sql('UPDATE hc_identity.service_token SET revoked_at=clock_timestamp()')
        self.assertIsNone(self.worker2.resolve(token,service=True))

    def test_token_namespace_and_ambiguous_credentials(self):
        self.denied(self.request(headers={'Authorization':'Bearer '+self.issued.token}),401)
        self.denied(self.client.get('/api/admin/parameters',base_url=ORIGIN,
                    headers={'Authorization':'Bearer '+self.issued.token}),401)
        machine=self.principal('service'); token=self.store.issue_service_token(machine)
        self.client.delete_cookie(COOKIE,domain='hc.test')
        self.client.set_cookie(COOKIE,token,domain='hc.test')
        self.denied(self.client.get('/api/admin/parameters',base_url=ORIGIN),401)

    def test_human_and_machine_issuance_cannot_cross_kinds(self):
        machine=self.principal('service')
        with self.assertRaises(ValueError):self.store.issue_session(machine)
        with self.assertRaises(ValueError):self.store.issue_service_token(self.person)

    def test_job_owner_is_not_first_requester(self):
        for job in ('foreign','legacy','missing'):
            self.denied(self.request('/api/admin/host-jobs/'+job),403)
        with patch('host_operations_client.HostOperationsClient') as host:
            host.return_value.call.return_value={'status':'complete'}
            self.assertEqual(self.request('/api/admin/host-jobs/mine').status_code,200)
            host.return_value.call.assert_called_once()

    def test_domain_restart_allowlist_still_applies(self):
        self.resolver.containers['unlisted']=Resource(INSTALLATION,'container:unlisted')
        with patch('api_route_modules.docker_socket_request') as docker:
            response=self.request('/api/admin/containers/unlisted/restart','POST')
            self.assertEqual(response.status_code,404)
            docker.assert_not_called()

    def test_authorized_restart_calls_existing_handler_once(self):
        with patch('api_route_modules.docker_socket_request',return_value=('{}',None)) as docker:
            self.assertEqual(self.request('/api/admin/containers/backend/restart','POST').status_code,202)
            docker.assert_called_once_with('POST','/containers/homecontrol-backend/restart?t=10',timeout=20)

    def test_sql_domain_failure_is_not_overridden(self):
        from sql_lab_database import SqlLabUnavailable
        # Schema callback is replaced in a separate registration for an actual 503.
        app=Flask('domain-failure',static_folder=None)
        install_identity_boundary(app,self.store,origin=ORIGIN,resolve_resource=self.resolver)
        svc=Mock();svc.schema.side_effect=SqlLabUnavailable('lab_reader_unavailable')
        register_sql_lab_routes(app,get_sql_lab_service=lambda:svc,json_ready=lambda v:v)
        self.assertEqual(self.request('/api/sql-lab/schema',client=app.test_client()).status_code,503)
        svc.schema.assert_called_once()

    def test_unknown_action_deny_even_owner(self):
        from identity_http import permitted
        self.assertFalse(permitted(self.store.resolve(self.issued.token),'unknown.superuser',Resource(INSTALLATION,'installation')))

    def test_binding_write_and_event_mutation_denied_to_runtime(self):
        for query in ('DELETE FROM hc_identity.binding','UPDATE hc_identity.principal SET active=false',
                      'DELETE FROM hc_identity.event','UPDATE hc_identity.event SET reason=reason'):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with psycopg.connect(self.runtime_dsn) as c:c.execute(query)

    def test_ingest_and_sql_roles_cannot_read_auth_tables(self):
        for role in ('identity_ingest','identity_sql'):
            for table in ('principal','binding','session','service_token','event'):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    with psycopg.connect(self.admin_dsn.replace('user=postgres','user='+role)) as c:
                        c.execute('SELECT * FROM hc_identity.'+table)

    def test_audit_has_no_raw_request_tokens_or_password(self):
        self.request('/api/sql-lab/query','POST',json={'password':'LAB_SECRET_SENTINEL','actor':'owner'})
        rows=str(self.sql('SELECT * FROM hc_identity.event'))
        for secret in (self.issued.token,self.issued.csrf,'LAB_SECRET_SENTINEL'):
            self.assertNotIn(secret,rows)
        self.assertIn('sql.query',rows)

    def test_no_late_hook_installation_or_insecure_origin(self):
        late=Flask('late',static_folder=None)
        late.before_request(lambda:None)
        with self.assertRaises(ValueError):install_identity_boundary(late,self.store,origin=ORIGIN,resolve_resource=self.resolver)
        for origin in ('http://hc.test',ORIGIN+'/',ORIGIN+'/foo','https://user@hc.test'):
            with self.assertRaises(ValueError):install_identity_boundary(Flask('bad'),self.store,origin=origin,resolve_resource=self.resolver)

if __name__ == '__main__':
    unittest.main(verbosity=2)
