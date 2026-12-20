import os
import unittest
from copy import deepcopy
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from flask import Flask

from energy_consumer_constraints import ConsumerConstraintDrafts, ConstraintError
from energy_consumer_simulation import simulate
from energy_consumer_workflow import constraint_workflow
from test_consumer_constraints import draft

NOW = '2026-12-02T10:00:00+00:00'


def complete():
    value = draft()
    value['timing'].update(min_on_seconds=60, max_on_seconds=3600,
        min_off_seconds=60, max_off_seconds=7200, required_run_seconds=600,
        earliest_start=NOW, deadline='2026-12-02T12:00:00Z')
    value['control'].update(can_start=True, can_stop=True, interruptible=False, ack_timeout_seconds=10)
    return value


def context(entity=1):
    return {'profile': {'entity_id': entity, 'kind': 'switch_candidate',
        'capability_basis': 'configured_metric_inventory', 'switch_mapping': True,
        'switch_command_supported': True, 'existing_automation': [],
        'exclusion_reasons': ['energy_profile_not_approved', 'safety_constraints_not_validated'],
        'existing_policy': {key: None for key in ('min_on_minutes', 'max_on_minutes',
            'min_off_minutes', 'max_off_minutes', 'window_start', 'window_end')}},
        'observation': {'entity_id': entity, 'is_on': False, 'manual_override_active': False,
            'observed_at': NOW, 'last_changed_at': '2026-12-02T09:00:00Z'}}


PROPOSAL = {'start_at': '2026-12-02T10:01:00Z', 'run_seconds': 600}


class SimulationTests(unittest.TestCase):
    def run_scenario(self, doc=None, ctx=None, proposal=None):
        ctx = context() if ctx is None else ctx
        return simulate(doc or complete(), ctx.get('profile'), ctx.get('observation'),
                        proposal or PROPOSAL, now=NOW)

    def test_feasible_is_reproducible_timing_only_without_approval(self):
        result = self.run_scenario()
        self.assertEqual(result, self.run_scenario())
        self.assertEqual(result['status'], 'feasible')
        self.assertFalse(result['energy_control_approved'])
        self.assertFalse(result['can_issue_energy_commands'])
        self.assertFalse(result['comfort_and_safety_verified'])
        self.assertFalse(result['physical_balance_verified'])
        self.assertEqual(result['proposal']['end_at'], '2026-12-02T10:11:00+00:00')

    def test_meter_never_becomes_controllable_from_draft(self):
        ctx = context(); ctx['profile'].update(kind='measurement_only', switch_mapping=False, switch_command_supported=False)
        result = self.run_scenario(ctx=ctx)
        self.assertEqual(result['status'], 'blocked')
        self.assertIn('not_switchable', result['reasons'])

    def test_missing_inventory_and_state_never_assumed(self):
        result = self.run_scenario(ctx={})
        self.assertEqual(result['status'], 'insufficient_data')
        self.assertCountEqual(result['missing'], ['inventory_unavailable', 'state_unavailable'])

    def test_incomplete_draft_never_feasible(self):
        self.assertEqual(self.run_scenario(doc=draft())['status'], 'insufficient_data')

    def test_domain_automation_and_deployment_restrictions(self):
        for automation in ('always_on', 'auto_climate', 'scheduler_enabled', 'unknown_domain'):
            ctx = context(); ctx['profile']['existing_automation'] = [automation]
            self.assertIn('domain_automation_active', self.run_scenario(ctx=ctx)['reasons'])
        ctx = context(); ctx['profile']['exclusion_reasons'].append('deployment_restricted')
        self.assertIn('deployment_restricted', self.run_scenario(ctx=ctx)['reasons'])

    def test_stricter_domain_bounds_win(self):
        ctx = context(); ctx['profile']['existing_policy'].update(min_on_minutes=12, max_on_minutes=20,
            min_off_minutes=2, max_off_minutes=70)
        result = self.run_scenario(ctx=ctx)
        self.assertEqual(result['effective_bounds'], dict(min_on_seconds=720, max_on_seconds=1200,
                                                        min_off_seconds=120, max_off_seconds=4200))
        self.assertIn('run_too_short', result['reasons'])

    def test_contradictory_domain_bounds_and_window(self):
        ctx = context(); ctx['profile']['existing_policy'].update(min_on_minutes=70, window_start='20:00', window_end='06:00')
        result = self.run_scenario(ctx=ctx)
        self.assertIn('domain_bounds_conflict', result['reasons'])
        self.assertIn('domain_window_requires_review', result['reasons'])

    def test_invalid_domain_value_is_unknown(self):
        ctx = context(); ctx['profile']['existing_policy']['min_on_minutes'] = True
        self.assertIn('domain_policy_invalid', self.run_scenario(ctx=ctx)['missing'])

    def test_unknown_inventory_exclusion_never_assumed_safe(self):
        ctx = context(); ctx['profile']['exclusion_reasons'].append('future_safety_binding')
        self.assertIn('inventory_conditions_unrecognized', self.run_scenario(ctx=ctx)['missing'])

    def test_override_and_current_run_block_start(self):
        ctx = context(); ctx['observation'].update(manual_override_active=True, is_on=True)
        self.assertCountEqual(self.run_scenario(ctx=ctx)['reasons'], ['manual_override_active', 'already_running'])

    def test_state_staleness_future_and_wrong_entity(self):
        for patch in ({'observed_at': '2026-12-02T09:59:29Z'}, {'observed_at': '2026-12-02T10:00:06Z'},
                      {'last_changed_at': '2026-12-02T11:00:00Z'}, {'observed_at': None}):
            ctx = context(); ctx['observation'].update(patch)
            self.assertEqual(self.run_scenario(ctx=ctx)['status'], 'insufficient_data')
        ctx = context(); ctx['observation']['entity_id'] = 2
        self.assertIn('state_unavailable', self.run_scenario(ctx=ctx)['missing'])

    def test_off_bounds(self):
        ctx = context(); ctx['observation']['last_changed_at'] = NOW
        doc = complete(); doc['timing']['min_off_seconds'] = 120
        self.assertIn('off_too_short', self.run_scenario(doc, ctx)['reasons'])
        doc = complete(); doc['timing']['max_off_seconds'] = 60
        self.assertIn('off_too_long', self.run_scenario(doc)['reasons'])

    def test_past_start_deadline_and_required_duration(self):
        for proposal, reason in (({'start_at': '2026-12-02T09:59:59Z', 'run_seconds':600}, 'start_in_past'),
            ({'start_at':'2026-12-02T11:59:00Z','run_seconds':600}, 'after_deadline'),
            ({'start_at':PROPOSAL['start_at'],'run_seconds':601}, 'required_run_mismatch')):
            self.assertIn(reason, self.run_scenario(proposal=proposal)['reasons'])

    def test_boundary_start_and_end_are_allowed(self):
        doc = complete(); doc['timing']['deadline'] = '2026-12-02T10:10:00Z'
        self.assertEqual(self.run_scenario(doc, proposal={'start_at': NOW, 'run_seconds':600})['status'], 'feasible')

    def test_explicit_cannot_stop_blocks_even_uninterruptible(self):
        doc = complete(); doc['control']['can_stop'] = False
        self.assertIn('stop_not_allowed', self.run_scenario(doc)['reasons'])

    def test_proposal_validation(self):
        for value in ({'start_at':NOW,'run_seconds':True}, {'start_at':NOW,'run_seconds':0},
                      {'start_at':'2026-12-02T11:00:00','run_seconds':600}, {'device_command':'on'}):
            with self.assertRaises(ConstraintError): self.run_scenario(proposal=value)

    def test_inputs_not_mutated_and_hash_changes_with_context(self):
        ctx = context(); original = deepcopy(ctx)
        first = self.run_scenario(ctx=ctx)
        self.assertEqual(ctx, original)
        ctx['observation']['manual_override_active'] = True
        self.assertNotEqual(first['context_sha256'], self.run_scenario(ctx=ctx)['context_sha256'])


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.connection = lambda: psycopg.connect(os.environ['LAB_DSN'], row_factory=dict_row)
        self.store = ConsumerConstraintDrafts(self.connection)
        with self.connection() as conn:
            self.entity = conn.execute('insert into hc.entity default values returning id').fetchone()['id']
        self.allowed = True; self.calls = []; self.ctx = context(self.entity)
        self.provider = lambda _: self.ctx
        app = Flask(__name__); app.config['TESTING'] = True
        def authorize(entity, action):
            self.calls.append((entity, action))
            return 'trusted:operator' if self.allowed else None
        app.register_blueprint(constraint_workflow(self.store, lambda entity:self.provider(entity), authorize, lambda:NOW))
        self.client = app.test_client()
        self.path = f'/api/power-wall/consumer-profiles/{self.entity}/constraints'

    def save(self, **patch):
        data = dict(expected_revision=0, document=complete(), reason='Labor', request_id=str(uuid4()))
        data.update(patch)
        return self.client.post(self.path, json=data)

    def simulation(self, **patch):
        return self.client.post(self.path+'/simulate', json={'revision':1, 'proposal':PROPOSAL, **patch})

    def test_empty_read_save_read_simulate_no_extra_revision(self):
        response = self.client.get(self.path)
        self.assertIsNone(response.json['latest'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        response = self.save()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['latest']['actor'], 'trusted:operator')
        response = self.simulation()
        self.assertEqual(response.json['simulation']['status'], 'feasible')
        self.assertEqual(len(self.client.get(self.path).json['history']['revisions']), 1)

    def test_authorization_denial_before_provider_or_db_write(self):
        self.allowed = False
        self.provider = lambda _: self.fail('Unauthorized provider call')
        for response in (self.client.get(self.path), self.save(), self.simulation()):
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.store.history(self.entity)['revisions'], [])

    def test_actor_and_context_injection_rejected(self):
        self.assertEqual(self.save(actor='owner').status_code, 400)
        self.save()
        self.assertEqual(self.simulation(profile=context()['profile']).status_code, 400)

    def test_simulation_requires_saved_current_revision(self):
        self.assertEqual(self.simulation().status_code, 409)
        self.save(); self.save(expected_revision=1)
        self.assertEqual(self.simulation().status_code, 409)

    def test_revision_changed_during_evaluation_invalidates_result(self):
        self.save()
        def changing_provider(_):
            self.store.save(self.entity, 1, complete(), actor='other', reason='Concurrent edit', request_id=str(uuid4()))
            return self.ctx
        self.provider = changing_provider
        self.assertEqual(self.simulation().status_code, 409)

    def test_missing_context_reports_insufficient(self):
        self.save(); self.ctx = None
        self.assertEqual(self.simulation().json['simulation']['status'], 'insufficient_data')

    def test_wrong_profile_entity_is_not_used(self):
        self.save(); self.ctx = context(self.entity+1)
        self.assertIn('inventory_unavailable', self.simulation().json['simulation']['missing'])

    def test_bad_document_and_payload_size_do_not_write(self):
        self.assertEqual(self.save(document={}).status_code, 400)
        self.assertEqual(self.client.post(self.path, data='x'*20001, content_type='application/json').status_code, 413)
        self.assertEqual(self.client.post(self.path, data='{bad', content_type='application/json').status_code, 400)
        self.assertEqual(self.store.history(self.entity)['revisions'], [])

    def test_no_authorizer_no_blueprint(self):
        with self.assertRaises(TypeError): constraint_workflow(self.store, self.provider, None)


if __name__ == '__main__': unittest.main(verbosity=2)
