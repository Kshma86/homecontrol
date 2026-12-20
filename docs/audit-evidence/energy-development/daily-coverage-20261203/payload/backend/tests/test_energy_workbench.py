import copy
from datetime import datetime,timedelta,timezone
import unittest
from energy_forecast import project
from energy_optimizer import optimize,readiness,scenario,window_allows
from energy_manager import new_session,advance
from energy_consumer_simulation import fingerprint
from energy_outcome import summarize

NOW='2026-12-05T08:10:00+00:00'


def history():
    values=[]
    for day in (2,3,4):
        for hour in range(24):
            start=datetime(2026,12,day,hour,tzinfo=timezone.utc)
            pv=3 if 11<=hour<15 else 0
            row=dict(start=start.isoformat(),end=(start+timedelta(hours=1)).isoformat())
            for key,value in dict(grid_import=0 if pv else 1,grid_export=2 if pv else 0,production=pv,household=1).items():
                row[key]=dict(kwh=value,coverage=1)
            values.append(row)
    return values


def draft():
    return dict(schema='hc.energy.consumer.constraints.draft.v1',power=dict(basis='estimated',watts=1000,uncertainty_w=100),
        timing=dict(min_on_seconds=60,max_on_seconds=21600,min_off_seconds=0,max_off_seconds=604800,required_run_seconds=3600,
                    earliest_start='2026-12-05T09:00:00Z',deadline='2026-12-05T18:00:00Z'),
        control=dict(can_start=True,can_stop=True,interruptible=False,ack_timeout_seconds=30),priority=50,
        comfort_note='Test window',safety_note='Synthetic test only')


def context(now=NOW):
    clock=datetime.fromisoformat(now);old=(clock-timedelta(hours=1)).isoformat()
    return dict(profile=dict(entity_id=867,capability_basis='configured_metric_inventory',kind='switch_candidate',
        switch_mapping=True,switch_command_supported=True,existing_automation=[],exclusion_reasons=[],
        existing_policy=dict(min_on_minutes=None,max_on_minutes=None,min_off_minutes=None,max_off_minutes=None,
                             window_start=None,window_end=None,scheduler_mode=None)),
        observation=dict(entity_id=867,is_on=False,observed_at=now,last_changed_at=old,last_changed_earliest_at=old,manual_override_active=False))


def plan(document=None,ctx=None,fc=None,now=NOW):
    ctx=ctx or context(now)
    return optimize(document or draft(),ctx,fc or project(history(),now=now),now=now,
                    reviewed_policy_sha256=fingerprint(ctx['profile']['existing_policy']))


class ForecastTests(unittest.TestCase):
    def test_exact_median_hour_and_revision(self):
        result=project(history(),now=NOW)
        self.assertEqual(len(result['slots']),24);self.assertEqual(result['slots'][0]['start'],'2026-12-05T08:00:00+00:00')
        self.assertEqual(result['slots'][3]['production']['kwh'],3)
        self.assertEqual(result['slots'][3]['production']['samples'],3)
        self.assertEqual(result,project(history(),now=NOW))

    def test_no_history_is_explicitly_missing(self):
        result=project([],now=NOW);self.assertTrue(result['stale'])
        self.assertTrue(all(slot['production'] is None for slot in result['slots']))

    def test_missing_pv_does_not_become_night_zero(self):
        data=history()
        for row in data:row['production']=None
        result=project(data,now=NOW)
        self.assertIn('production',result['missing_channels'])
        self.assertIsNone(result['slots'][0]['production'])

    def test_partial_hour_not_scaled_up(self):
        data=history()
        for row in data:row['grid_import']['coverage']=.5
        result=project(data,now=NOW)
        self.assertTrue(all(slot['grid_import'] is None for slot in result['slots']))

    def test_real_zero_kept(self):
        result=project(history(),now=NOW)
        self.assertEqual(result['slots'][3]['grid_import']['kwh'],0)

    def test_future_history_ignored(self):
        row=history()[0];row['start']='2027-01-01T00:00:00Z';row['end']='2027-01-01T01:00:00Z'
        self.assertTrue(project([row],now=NOW)['stale'])

    def test_duplicate_hour_rejected(self):
        with self.assertRaisesRegex(ValueError,'duplicate_history_hour'):project([history()[0],history()[0]],now=NOW)

    def test_no_nonfinite_energy(self):
        rows=history()
        for row in rows:row['production']['kwh']=float('nan')
        with self.assertRaises(ValueError):project(rows,now=NOW)

    def test_input_limit(self):
        with self.assertRaisesRegex(ValueError,'history_limit'):project([{}]*97,now=NOW)

    def test_ranges_are_not_confidence_claims(self):
        result=project(history()[:24],now='2026-12-03T08:10:00Z')
        self.assertEqual(result['slots'][0]['grid_import']['confidence'],'low')
        self.assertFalse(result['physical_time_verified']);self.assertFalse(result['weather_model_used'])
    def test_empty_new_hours_cannot_refresh_old_evidence(self):
        records=history()[:24]
        empty=history()[24:]
        for row in empty:
            for key in ('grid_import','grid_export','production','household'):row[key]=None
        result=project(records+empty,now=NOW)
        self.assertTrue(result['stale'])
        self.assertTrue(all(slot['grid_import'] is None for slot in result['slots']))


class OptimizerTests(unittest.TestCase):
    def test_shift_same_run_to_surplus(self):
        result=plan();self.assertEqual(result['status'],'ready')
        self.assertEqual(result['baseline']['start'],'2026-12-05T09:00:00+00:00')
        self.assertEqual(result['recommended']['start'],'2026-12-05T11:00:00+00:00')
        self.assertAlmostEqual(result['estimated_import_reduction_kwh'],1)
        self.assertIsNone(result['estimated_cost_difference'])
        self.assertEqual(result['baseline']['load_kwh'],result['recommended']['load_kwh'])

    def test_no_command_authority(self):
        result=plan();self.assertFalse(result['can_issue_energy_commands'])
        self.assertFalse(result['monetary_savings_verified'])

    def test_policy_review_required(self):
        result=optimize(draft(),context(),project(history(),now=NOW),now=NOW)
        self.assertEqual(result['status'],'insufficient_data');self.assertIn('policy_review_required',result['reasons'])

    def test_unknown_power_blocks(self):
        doc=draft();doc['power']=dict(basis='unknown',watts=None,uncertainty_w=None)
        self.assertEqual(plan(doc)['status'],'insufficient_data')

    def test_measurement_only_blocks(self):
        ctx=context();ctx['profile']['kind']='measurement_only'
        self.assertEqual(plan(ctx=ctx)['status'],'insufficient_data')

    def test_existing_domain_blocks(self):
        ctx=context();ctx['profile']['existing_automation']=['play:second']
        self.assertEqual(plan(ctx=ctx)['status'],'insufficient_data')

    def test_stale_forecast_blocks(self):
        fc=project(history(),now=NOW);fc['valid_until']=NOW
        self.assertEqual(plan(fc=fc)['reasons'],['forecast_stale'])

    def test_stale_switch_observation_blocks(self):
        ctx=context();ctx['observation']['observed_at']='2026-12-05T08:00:00Z'
        self.assertEqual(plan(ctx=ctx)['status'],'no_feasible_plan')

    def test_manual_override_blocks(self):
        ctx=context();ctx['observation']['manual_override_active']=True
        self.assertEqual(plan(ctx=ctx)['status'],'no_feasible_plan')

    def test_missing_forecast_never_zero_filled(self):
        fc=project(history(),now=NOW)
        for row in fc['slots']:row['grid_import']=None
        self.assertEqual(plan(fc=fc)['status'],'no_feasible_plan')

    def test_fixed_run_too_long(self):
        doc=draft();doc['timing'].update(required_run_seconds=25200,max_on_seconds=28800)
        self.assertEqual(plan(doc)['reasons'],['pilot_run_limit_6h'])

    def test_cross_midnight_window(self):
        policy=dict(window_start='22:00',window_end='06:00')
        self.assertTrue(window_allows(datetime.fromisoformat('2026-12-05T21:00:00+00:00'),datetime.fromisoformat('2026-12-06T04:00:00+00:00'),policy))
        self.assertFalse(window_allows(datetime.fromisoformat('2026-12-05T21:00:00+00:00'),datetime.fromisoformat('2026-12-06T06:00:00+00:00'),policy))

    def test_real_domain_window_applied(self):
        ctx=context();ctx['profile']['existing_policy'].update(window_start='17:00',window_end='23:00')
        result=plan(ctx=ctx);self.assertEqual(result['status'],'ready')
        self.assertTrue(all(datetime.fromisoformat(row['start']).hour>=16 for row in result['candidates']))

    def test_unknown_window_blocks(self):
        ctx=context();ctx['profile']['existing_policy']['window_start']='bad'
        self.assertEqual(plan(ctx=ctx)['status'],'no_feasible_plan')

    def test_no_coverage_outside_forecast(self):
        fc=project(history(),now=NOW)
        self.assertIsNone(scenario(fc['slots'],datetime.fromisoformat('2026-12-05T07:00:00+00:00'),datetime.fromisoformat('2026-12-05T08:00:00+00:00'),1000))

    def test_power_uncertainty_reported(self):
        result=plan();self.assertAlmostEqual(result['baseline']['high_power_additional_import_kwh'],1.1)

    def test_gross_import_and_lost_export_cost(self):
        fc=project(history(),now=NOW)
        rates={row['start']:dict(import_=40,export=5) for row in fc['slots']}
        rates={key:{'import':row['import_'],'export':row['export']} for key,row in rates.items()}
        ctx=context();result=optimize(draft(),ctx,fc,now=NOW,reviewed_policy_sha256=fingerprint(ctx['profile']['existing_policy']),prices=rates)
        self.assertAlmostEqual(result['estimated_cost_difference'],35)


class ManagerTests(unittest.TestCase):
    def session(self,mode='live'):
        return new_session(plan(),867,mode=mode,now=NOW)
    def tick(self,session,now='2026-12-05T11:00:00+00:00',**overrides):
        ctx=context(now);options=dict(now=now,approved=True,profile_sha256=session['draft_sha256'],domain_ok=True,forecast_valid=True)
        options.update(overrides)
        return advance(session,ctx,**options)

    def test_before_start_waits(self):
        self.assertEqual(self.tick(self.session(),now=NOW)['state'],'planned')
    def test_live_requires_approval(self):
        self.assertEqual(self.tick(self.session(),approved=False)['state'],'blocked')
    def test_live_intent_is_only_returned_once(self):
        first=self.tick(self.session());self.assertEqual(first['state'],'start_intent')
        self.assertTrue(first['command_intent']['value'])
        second=self.tick(first,now='2026-12-05T11:00:05+00:00')
        self.assertIsNone(second['command_intent'])
    def test_shadow_never_produces_command(self):
        first=self.tick(self.session('shadow'));self.assertEqual(first['state'],'shadow_running')
        self.assertIsNone(first['command_intent'])
        end=self.tick(first,now='2026-12-05T12:00:00+00:00')
        self.assertEqual(end['state'],'completed');self.assertIsNone(end['command_intent'])
    def test_outcome_unknown_does_not_retry(self):
        first=self.tick(self.session());result=self.tick(first,now='2026-12-05T11:00:31+00:00')
        self.assertEqual(result['state'],'unknown');self.assertIsNone(result['command_intent'])
        self.assertEqual(self.tick(result)['state'],'unknown')
    def test_observed_state_after_command(self):
        first=self.tick(self.session());ctx=context('2026-12-05T11:00:05+00:00');ctx['observation']['is_on']=True
        result=advance(first,ctx,now=ctx['observation']['observed_at'],command_observation=dict(dispatched=True))
        self.assertEqual(result['state'],'running');self.assertEqual(result['reason'],'post_command_state_observed')
    def test_old_state_is_not_command_confirmation(self):
        first=self.tick(self.session());ctx=context('2026-12-05T11:00:00+00:00');ctx['observation']['is_on']=True
        result=advance(first,ctx,now='2026-12-05T11:00:05+00:00',command_observation=dict(dispatched=True))
        self.assertEqual(result['state'],'start_intent')
    def test_manual_override_never_forces_off(self):
        first=self.tick(self.session());first['state']='running';ctx=context('2026-12-05T12:00:00+00:00')
        ctx['observation'].update(is_on=True,manual_override_active=True)
        result=advance(first,ctx,now='2026-12-05T12:00:00+00:00')
        self.assertEqual(result['state'],'manual_takeover');self.assertIsNone(result['command_intent'])
    def test_stale_state_blocks_start(self):
        session=self.session();ctx=context(NOW)
        self.assertEqual(advance(session,ctx,now=session['start'])['state'],'blocked')
    def test_plan_must_still_match_profile(self):
        self.assertEqual(self.tick(self.session(),profile_sha256='wrong')['state'],'blocked')
    def test_finish_is_confirmed_separately(self):
        session=self.session();session['state']='running';ctx=context('2026-12-05T12:00:00+00:00');ctx['observation']['is_on']=True
        stopping=advance(session,ctx,now=ctx['observation']['observed_at'],approved=True,domain_ok=True)
        self.assertEqual(stopping['state'],'stop_intent');self.assertFalse(stopping['command_intent']['value'])
        ctx=context('2026-12-05T12:00:05+00:00')
        self.assertEqual(advance(stopping,ctx,now=ctx['observation']['observed_at'],command_observation=dict(dispatched=True))['state'],'completed')
    def test_late_start_is_cancelled(self):
        self.assertEqual(self.tick(self.session(),now='2026-12-05T11:00:31+00:00')['state'],'cancelled')
    def test_measurement_only_cannot_be_approved_by_boolean(self):
        session=self.session();ctx=context(session['start']);ctx['profile']['kind']='measurement_only'
        self.assertEqual(advance(session,ctx,now=session['start'],approved=True,domain_ok=True,forecast_valid=True,profile_sha256=session['draft_sha256'])['state'],'blocked')


class OutcomeTests(unittest.TestCase):
    def rows(self,a=10,b=11):
        return [dict(ts=f'2026-12-05T{hour:02d}:00:00Z',v_num=value,meta=dict(retained=False,topic_base='lab')) for hour,value in [(10,a),(11,b)]]
    def summarize(self,rows):return summarize(rows,start='2026-12-05T10:00:00Z',end='2026-12-05T11:00:00Z')
    def test_exact_recorded_counter_difference(self):
        r=self.summarize(self.rows());self.assertEqual(r['known_energy_kwh'],1);self.assertFalse(r['partial']);self.assertFalse(r['causal_savings_verified'])
    def test_true_zero_energy_is_known(self):self.assertEqual(self.summarize(self.rows(10,10))['known_energy_kwh'],0)
    def test_empty_is_not_zero(self):self.assertIsNone(self.summarize([])['known_energy_kwh'])
    def test_reset_is_not_negative_saving(self):self.assertIsNone(self.summarize(self.rows(10,1))['known_energy_kwh'])
    def test_retained_breaks_interval(self):
        rows=self.rows();rows[1]['meta']['retained']=True
        self.assertIsNone(self.summarize(rows)['known_energy_kwh'])
    def test_source_switch_breaks_interval(self):
        rows=self.rows();rows[1]['meta']['topic_base']='other'
        self.assertIsNone(self.summarize(rows)['known_energy_kwh'])
    def test_duplicate_endpoint_does_not_leave_accepted_energy(self):
        rows=self.rows();rows.append(copy.deepcopy(rows[1]));rows[2]['v_num']=12
        self.assertIsNone(self.summarize(rows)['known_energy_kwh'])
    def test_outside_period_rejected(self):
        rows=self.rows();rows[0]['ts']='2026-12-05T09:00:00Z'
        with self.assertRaises(ValueError):self.summarize(rows)
    def test_nan_breaks_evidence(self):
        rows=self.rows();rows[1]['v_num']=float('nan')
        self.assertIsNone(self.summarize(rows)['known_energy_kwh'])
    def test_no_proportional_edge_allocation(self):
        rows=self.rows();rows[0]['ts']='2026-12-05T10:30:00Z'
        r=self.summarize(rows);self.assertEqual(r['covered_seconds'],1800);self.assertTrue(r['partial'])


if __name__=='__main__':unittest.main()
