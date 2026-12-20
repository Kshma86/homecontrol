import ast
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from flask import Flask

from energy_consumer_context import ConsumerContextProvider, transition_bounds
from energy_consumer_constraints import ConstraintError
from energy_consumer_integration import install_consumer_integration, install_from_environment
from energy_consumer_simulation import simulate
from process_binding_service import ProcessBindingService, PROCESS_BINDING_DEFINITIONS
from api_route_modules import register_energy_routes
from db_runtime import DatabaseRuntime
from energy_consumer_constraints import ConsumerConstraintDrafts
from test_consumer_workflow import complete, NOW, PROPOSAL

STAMP = datetime.fromisoformat(NOW)


def sample(value, seconds):
    at = STAMP + timedelta(seconds=seconds)
    return {'v_bool': value, 'ts': at, 'meta': {'retained': False, 'recv_ts': int(at.timestamp()), 'topic_base': 'lab/source'}}


class TransitionTests(unittest.TestCase):
    def test_receipt_refresh_does_not_move_transition(self):
        state = sample(False, 0)
        lower, upper = transition_bounds(state, [sample(False,-10),sample(False,-3600),sample(True,-3610)])
        self.assertEqual(lower,STAMP-timedelta(seconds=3610))
        self.assertEqual(upper,STAMP-timedelta(seconds=3600))

    def test_no_opposite_observation_means_unknown_transition(self):
        self.assertIsNone(transition_bounds(sample(False,0),[sample(False,-20)]))

    def test_retained_unknown_origin_and_receipt_mismatch_break_evidence(self):
        for meta in ({'retained':True}, {'recv_ts':0}, {'topic_base':'other'}, {'retained':None}):
            state=sample(False,0);rows=[sample(False,-10),sample(True,-20)]
            rows[1]['meta'].update(meta)
            self.assertIsNone(transition_bounds(state,rows))

    def test_duplicate_opposite_time_or_history_after_latest_state_is_unknown(self):
        for rows in ([sample(False,-10),sample(True,-10)],[sample(False,1),sample(True,-10)],
                     [sample(True,-20),sample(False,-30)]):
            self.assertIsNone(transition_bounds(sample(False,0),rows))

    def test_interval_uncertainty_never_becomes_positive(self):
        state={'entity_id':1,'is_on':False,'manual_override_active':False,'observed_at':NOW,
            'last_changed_earliest_at':'2026-12-02T09:00:00Z','last_changed_at':'2026-12-02T09:59:50Z'}
        from test_consumer_workflow import context
        doc=complete();doc['timing']['min_off_seconds']=100
        result=simulate(doc,context()['profile'],state,PROPOSAL,now=NOW)
        self.assertEqual(result['status'],'insufficient_data');self.assertIn('off_interval_uncertain',result['missing'])


class ProviderFixture(unittest.TestCase):
    def setUp(self):
        self.connection=lambda:psycopg.connect(os.environ['LAB_DSN'],row_factory=dict_row)
        with self.connection() as conn:
            # Null is explicit unassignment, not permission to use a legacy fallback.
            conn.execute('delete from hc.process_sensor_binding')
            for key in PROCESS_BINDING_DEFINITIONS:
                conn.execute('insert into hc.process_sensor_binding(process_key) values(%s)',(key,))
            device=conn.execute("insert into hc.device(platform,name,manufacturer,model,ext_id) values('zigbee','Labor','Fixture','socket',%s) returning id",(str(uuid4()),)).fetchone()['id']
            self.entity=conn.execute("insert into hc.entity(device_id,name,topic_base) values(%s,'fixture','lab/source') returning id",(device,)).fetchone()['id']
            for key in ('switch_state','power','energy_kwh'):
                conn.execute('insert into hc.entity_metric(entity_id,metric_key) values(%s,%s)',(self.entity,key))
            conn.execute("insert into hc.entity_presence values(%s,'online')",(self.entity,))
        self.bindings=ProcessBindingService(fetch_all=self.fetch_all,fetch_one=self.fetch_one,
            execute_one=self.forbidden,execute_sql=self.schema_read,normalize_text=lambda value:str(value).strip(),
            api_cache_delete_prefix=self.forbidden,invalidate_context=self.forbidden)
        self.provider=ConsumerContextProvider(self.connection,self.bindings.binding,lambda _:False,lambda:STAMP)
        self.write_samples()

    def forbidden(self,*_,**__):self.fail('Provider attempted a domain write or command')
    def schema_read(self,sql):
        self.assertTrue(sql.lower().startswith('select '))
        with self.connection() as conn:conn.execute(sql)
    def fetch_all(self,sql,args=()):
        with self.connection() as conn:return conn.execute(sql,args).fetchall()
    def fetch_one(self,sql,args=()):
        with self.connection() as conn:return conn.execute(sql,args).fetchone()
    def write_samples(self):
        with self.connection() as conn:
            state=sample(False,0)
            conn.execute("insert into hc.entity_state values(%s,'switch_state',%s,%s,%s)",(self.entity,state['ts'],False,Jsonb(state['meta'])))
            for item in (sample(False,-10),sample(False,-3600),sample(True,-3610)):
                conn.execute("insert into hc.measurement values(%s,'switch_state',%s,%s,%s)",(self.entity,item['ts'],item['v_bool'],Jsonb(item['meta'])))
    def result(self):
        ctx=self.provider(self.entity)
        return simulate(complete(),ctx['profile'],ctx['observation'],PROPOSAL,now=NOW)


class ProviderTests(ProviderFixture):
    def test_current_schema_real_binding_service_and_timing_pass(self):
        ctx=self.provider(self.entity)
        self.assertEqual(ctx['observation']['last_changed_at'],'2026-12-02T09:00:00+00:00')
        self.assertEqual(ctx['observation']['observed_at'],NOW)
        self.assertEqual(self.result()['status'],'feasible')

    def test_readonly_snapshot_blocks_callback_mutation(self):
        def attack(key,fetch_one):
            return fetch_one('delete from hc.entity where id=%s returning id',(self.entity,))
        provider=ConsumerContextProvider(self.connection,attack,lambda _:False,lambda:STAMP)
        with self.assertRaises(psycopg.errors.ReadOnlySqlTransaction):provider(self.entity)

    def test_disabled_mapping_and_inactive_entity(self):
        with self.connection() as conn:conn.execute("update hc.entity_metric set is_enabled=false where entity_id=%s and metric_key='switch_state'",(self.entity,))
        self.assertIn('command_path_unavailable',self.result()['reasons'])
        with self.connection() as conn:conn.execute('update hc.entity set is_active=false where id=%s',(self.entity,))
        self.assertIsNone(self.provider(self.entity)['profile'])

    def test_stored_invalid_process_binding_is_still_reserved(self):
        with self.connection() as conn:conn.execute("update hc.process_sensor_binding set entity_id=%s where process_key='combustion_co_sensor'",(self.entity,))
        self.assertIn('process:combustion_co_sensor',self.provider(self.entity)['profile']['existing_automation'])
        self.assertIn('domain_automation_active',self.result()['reasons'])

    def test_actual_legacy_binding_fallback_is_reserved(self):
        with self.connection() as conn:
            conn.execute("delete from hc.process_sensor_binding where process_key='combustion_extractor'")
            conn.execute('update hc.entity set topic_base=%s where id=%s',
                (PROCESS_BINDING_DEFINITIONS['combustion_extractor']['fallback_topic_base'],self.entity))
        self.assertIn('process:combustion_extractor',self.provider(self.entity)['profile']['existing_automation'])

    def test_explicit_null_does_not_resurrect_fallback(self):
        with self.connection() as conn:conn.execute('update hc.entity set topic_base=%s where id=%s',
            (PROCESS_BINDING_DEFINITIONS['combustion_extractor']['fallback_topic_base'],self.entity))
        self.assertNotIn('process:combustion_extractor',self.provider(self.entity)['profile']['existing_automation'])

    def test_play_override_and_schedule_session_are_reserved(self):
        with self.connection() as conn:
            conn.execute("insert into hc.play_light_channel values(%s,%s,false,null)",(str(uuid4()),self.entity))
            conn.execute("insert into hc.power_wall_schedule_session(entity_id,status) values(%s,'planned')",(self.entity,))
        ctx=self.provider(self.entity)
        self.assertTrue(ctx['observation']['manual_override_active'])
        self.assertIn('power_wall_session',ctx['profile']['existing_automation'])
        self.assertIn('manual_override_active',self.result()['reasons'])

    def test_expired_override_is_not_active_but_binding_remains_reserved(self):
        with self.connection() as conn:conn.execute('insert into hc.play_light_channel values(%s,%s,true,%s)',
            (str(uuid4()),self.entity,STAMP))
        ctx=self.provider(self.entity)
        self.assertFalse(ctx['observation']['manual_override_active'])
        self.assertTrue(any(v.startswith('play:') for v in ctx['profile']['existing_automation']))

    def test_offline_or_retained_or_stale_never_pass(self):
        with self.connection() as conn:conn.execute("update hc.entity_presence set status='offline' where entity_id=%s",(self.entity,))
        self.assertIsNone(self.provider(self.entity)['observation'])
        with self.connection() as conn:
            conn.execute("update hc.entity_presence set status='online' where entity_id=%s",(self.entity,))
            conn.execute("update hc.entity_state set meta=jsonb_set(meta,'{retained}','true') where entity_id=%s",(self.entity,))
        self.assertIsNone(self.provider(self.entity)['observation'])

    def test_unknown_transition_preserves_active_override_rejection(self):
        with self.connection() as conn:
            conn.execute('delete from hc.measurement where entity_id=%s',(self.entity,))
            conn.execute('insert into hc.play_light_channel values(%s,%s,false,null)',(str(uuid4()),self.entity))
        self.assertIn('manual_override_active',self.result()['reasons'])

    def test_provider_rejects_bad_binding_contract(self):
        provider=ConsumerContextProvider(self.connection,lambda *a,**kw:{},lambda _:False,lambda:STAMP)
        with self.assertRaisesRegex(ConstraintError,'domain_binding_unavailable'):provider(self.entity)


class IntegrationTests(ProviderFixture):
    def app(self,**kwargs):
        app=Flask(__name__);app.config['TESTING']=True
        db=SimpleNamespace(conn=lambda factory:self.connection())
        cap=install_consumer_integration(app,db=db,get_bindings=lambda:self.bindings,**kwargs)
        return app,cap

    def test_disabled_needs_no_db_and_registers_no_writer(self):
        app=Flask(__name__)
        cap=install_consumer_integration(app,db=None,get_bindings=self.forbidden)
        self.assertFalse(cap['available'])
        self.assertFalse(any('constraints' in rule.rule for rule in app.url_map.iter_rules()))

    def test_enable_requires_explicit_mode(self):
        with self.assertRaisesRegex(ValueError,'explicit_operator_mode_required'):self.app(enabled=True)
        with self.assertRaises(ValueError):self.app(enabled='1',operator_mode='legacy_shared')
        with self.assertRaises(ValueError):install_from_environment(Flask(__name__),db=None,get_bindings=None,
            environ={'ENERGY_CONSUMER_DRAFTS_ENABLED':'yes'})

    def test_legacy_shared_actor_not_client_header_and_origin_checks(self):
        app,cap=self.app(enabled=True,operator_mode='legacy_shared')
        self.assertFalse(cap['individually_attributed'])
        client=app.test_client();path=f'/api/power-wall/consumer-profiles/{self.entity}/constraints'
        data=dict(expected_revision=0,document=complete(),reason='Integration',request_id=str(uuid4()))
        for headers in ({},{'Origin':'http://evil.test','X-HC-Constraint-Editor':'1'},
            {'Origin':'http://localhost','X-HC-Constraint-Editor':'1','Sec-Fetch-Site':'cross-site'},
            {'Origin':'https://localhost','X-HC-Constraint-Editor':'1'}):
            self.assertEqual(client.post(path,json=data,headers=headers).status_code,403)
        headers={'Origin':'http://localhost','X-HC-Constraint-Editor':'1','X-Forwarded-User':'owner'}
        result=client.post(path,json=data,headers=headers)
        self.assertEqual(result.status_code,200);self.assertEqual(result.json['latest']['actor'],'hc:shared-operator')
        self.assertFalse(result.json['latest']['energy_control_approved'])

    def test_real_route_registrar_exposes_capability(self):
        from energy_consumer_profiles import build_consumer_profiles
        app,cap=self.app(enabled=True,operator_mode='legacy_shared')
        register_energy_routes(app,get_context_service=self.forbidden,
            get_power_wall_service=lambda:SimpleNamespace(consumer_profiles_payload=lambda:build_consumer_profiles(self.fetch_all,lambda _:False)),
            invalidate_context_sections=self.forbidden,context_command_meta=self.forbidden,
            normalize_text=str,json_ready=lambda x:x)
        response=app.test_client().get('/api/power-wall/consumer-profiles')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json['constraint_editor'],cap)
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    def test_explicit_https_origin_works_behind_http_proxy_and_forwarded_identity_does_not_authorize(self):
        app,_=self.app(enabled=True,operator_mode='legacy_shared',public_origin='https://hc.example.test')
        path=f'/api/power-wall/consumer-profiles/{self.entity}/constraints'
        data=dict(expected_revision=0,document=complete(),reason='Proxy test',request_id=str(uuid4()))
        client=app.test_client()
        self.assertEqual(client.post(path,json=data,headers={'Origin':'https://hc.example.test',
            'X-HC-Constraint-Editor':'1'}).status_code,200)
        self.assertEqual(client.post(path,json=data,headers={'Origin':'http://localhost',
            'X-HC-Constraint-Editor':'1','X-Forwarded-Proto':'https','X-Forwarded-Host':'hc.example.test'}).status_code,403)
        with self.assertRaises(ValueError):self.app(enabled=True,operator_mode='legacy_shared',public_origin='https://user:pass@hc.example.test')

    def test_actual_app_has_integration_hook(self):
        root=Path(__file__).resolve().parents[1]
        calls=[node for node in ast.walk(ast.parse((root/'app.py').read_text())) if isinstance(node,ast.Call)
            and isinstance(node.func,ast.Name) and node.func.id=='install_consumer_drafts']
        self.assertEqual(len(calls),1)
        self.assertEqual({arg.arg for arg in calls[0].keywords},{'db','get_bindings'})

    def test_existing_runtime_role_can_append_draft_without_domain_write_grants(self):
        db=DatabaseRuntime(os.environ['LAB_DSN'].replace('user=postgres','user=hc_app'))
        store=ConsumerConstraintDrafts(lambda:db.conn(dict_row))
        result=store.save(self.entity,0,complete(),actor='hc:shared-operator',reason='Runtime grant',request_id=str(uuid4()))
        self.assertEqual(result['revision'],1)
        self.assertFalse(result['can_issue_energy_commands'])
        with db.conn(dict_row) as conn:
            row=conn.execute("select has_table_privilege('hc_app','hc.entity','UPDATE') as entity_write, has_table_privilege('hc_app','hc.energy_consumer_constraint_revision','INSERT') as append").fetchone()
        self.assertFalse(row['entity_write']);self.assertTrue(row['append'])

    def test_runtime_role_cannot_update_delete_or_truncate_draft_history(self):
        db=DatabaseRuntime(os.environ['LAB_DSN'].replace('user=postgres','user=hc_app'))
        for sql in ('update hc.energy_consumer_constraint_revision set reason=reason',
                    'delete from hc.energy_consumer_constraint_revision',
                    'truncate hc.energy_consumer_constraint_revision'):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with db.conn(dict_row) as conn:conn.execute(sql)


if __name__=='__main__':unittest.main(verbosity=2)
