"""Five-stage Energy workflow, opt-in and shared-operator browser boundary."""
from datetime import datetime,timezone
import os
import psycopg
from flask import Blueprint,jsonify,request
from psycopg.rows import dict_row
from deployment_policy import entity_blocked
from energy_consumer_constraints import ConsumerConstraintDrafts
from energy_consumer_context import ConsumerContextProvider
from energy_consumer_integration import shared_operator
from energy_consumer_simulation import fingerprint,instant
from energy_forecast import number
from energy_optimizer import optimize,readiness
from energy_manager import new_session,advance
from energy_workbench_provider import ForecastProvider
from energy_workbench_store import WorkbenchStore,Conflict


def workflow(drafts,contexts,forecast,events,authorize,clock=None,pilot=None,outcome_evidence=None,daily_coverage=None,planning_only=False,recommendation_observation=None):
    clock=clock or (lambda:datetime.now(timezone.utc).isoformat())
    bp=Blueprint('energy_workbench',__name__)
    @bp.after_request
    def no_store(response):response.headers['Cache-Control']='no-store';return response
    @bp.errorhandler(ValueError)
    def invalid(error):return jsonify(ok=False,error=str(error)),409 if isinstance(error,Conflict) else 400
    @bp.errorhandler(psycopg.Error)
    def database_unavailable(error):return jsonify(ok=False,error='workbench_database_unavailable'),503
    def actor(entity,action):
        value=authorize(entity,action)
        if type(value) is not str or not value.strip():raise PermissionError()
        return value
    @bp.errorhandler(PermissionError)
    def denied(error):return jsonify(ok=False,error='operator_required'),403
    def body(keys):
        if request.content_length is None or request.content_length>50000:raise ValueError('request_size')
        data=request.get_json(silent=True)
        if type(data) is not dict or set(data)!=set(keys):raise ValueError('request_fields')
        if 'request_id' in data and (type(data['request_id']) is not str or len(data['request_id'])>36):raise ValueError('request_id_required')
        if 'expected_event_revision' in data and (type(data['expected_event_revision']) is not int or data['expected_event_revision']<0):raise ValueError('expected_event_revision_required')
        return data
    def context(entity):
        data=contexts(entity)
        if not isinstance(data,dict) or not isinstance(data.get('profile'),dict) or data['profile']['entity_id']!=entity:raise ValueError('consumer_not_found')
        rows=drafts.history(entity,limit=1)['revisions']
        return data,rows[0] if rows else None
    def replay(entity,data,kind):
        return events.replay(entity,data['request_id'],kind,data['expected_event_revision'],fingerprint(data))
    def append(entity,data,kind,document,who):
        return events.append(entity,data['expected_event_revision'],kind,dict(document,operation_input_sha256=fingerprint(data)),actor=who,request_id=data['request_id'])
    @bp.get('/api/energy-workbench/capabilities')
    def capabilities():
        actor(0,'read')
        return jsonify(ok=True,schema='hc.energy.workbench.capability.v1',available=True,mode='legacy_shared',
                       joint_simulation=planning_only,recommendation_observation=recommendation_observation is not None,planning_only=planning_only,can_create_control_session=not planning_only,
                       daily_coverage=daily_coverage is not None,forecast=True,simulation=True,recommendation_archive=True,shadow_manager=True,
                       live_manager_enabled=pilot is not None,can_issue_energy_commands=(pilot is not None and not planning_only),pilot_control_available=pilot is not None,individual_attribution=False)
    @bp.get('/api/energy-workbench/daily-coverage')
    def read_daily_coverage():
        actor(0,'read')
        if daily_coverage is None:return jsonify(ok=True,available=False)
        if set(request.args)-{'source','days'} or any(len(request.args.getlist(key))!=1 for key in request.args):raise ValueError('daily_query')
        raw=request.args.get('days','7')
        if not raw.isascii() or not raw.isdecimal() or len(raw)>2 or not 1<=int(raw)<=31:raise ValueError('daily_days')
        report=daily_coverage(source=request.args.get('source'),days=int(raw))
        return jsonify(ok=True,available=True,report=report)
    @bp.get('/api/energy-workbench/pilot')
    def pilot_status():
        actor(0,'read')
        if pilot is None:return jsonify(ok=True,available=False)
        return jsonify(ok=True,available=True,pilot=pilot.status())
    @bp.post('/api/energy-workbench/pilot/arm')
    def arm_pilot():
        who=actor(0,'write')
        if pilot is None:raise ValueError('pilot_disabled')
        data=body(('channel_sha256','acknowledge_empty_socket','request_id'))
        return jsonify(ok=True,session=pilot.arm(**data,actor=who))
    @bp.get('/api/energy-workbench/forecast')
    def read_forecast():actor(0,'read');return jsonify(ok=True,forecast=forecast())
    @bp.get('/api/energy-workbench/consumers/<int:entity>')
    def read_consumer(entity):
        actor(entity,'read');ctx,row=context(entity);history=events.history(entity)
        return jsonify(ok=True,context=ctx,draft=row,history=history,
                       readiness=readiness(row['document'],ctx['profile'],planning_only=planning_only) if row else dict(ready=False,missing=['draft_required']))
    def plan(entity,data):
        ctx,row=context(entity)
        if not row or type(data['revision']) is not int or row['revision']!=data['revision']:raise Conflict('draft_revision_conflict')
        current=forecast()
        if data['forecast_sha256']!=current['forecast_sha256']:raise Conflict('forecast_changed')
        result=optimize(row['document'],ctx,current,now=clock(),reviewed_policy_sha256=data['reviewed_policy_sha256'],planning_only=planning_only)
        latest=drafts.history(entity,limit=1)['revisions']
        if not latest or latest[0]['revision']!=row['revision']:raise Conflict('draft_revision_conflict')
        return result
    @bp.post('/api/energy-workbench/joint/simulate')
    def joint_simulation():
        actor(0,'simulate')
        if not planning_only:raise ValueError('joint_planning_only_required')
        data=body(('consumers','forecast_sha256'))
        participants=data['consumers']
        if type(participants) is not list or len(participants)!=2:raise ValueError('joint_requires_two_consumers')
        for p in participants:
            if (type(p) is not dict or set(p)!={'entity_id','revision'} or type(p['entity_id']) is not int
                    or p['entity_id']<=0 or type(p['revision']) is not int or p['revision']<1):
                raise ValueError('joint_consumer_fields')
        if participants[0]['entity_id']==participants[1]['entity_id']:raise ValueError('joint_consumer_identity')
        items=[]
        for p in participants:
            actor(p['entity_id'],'simulate');ctx,row=context(p['entity_id'])
            if not row or row['revision']!=p['revision']:raise Conflict('draft_revision_conflict')
            items.append(dict(entity_id=p['entity_id'],revision=row['revision'],document=row['document'],context=ctx))
        current=forecast()
        if data['forecast_sha256']!=current['forecast_sha256']:raise Conflict('forecast_changed')
        from energy_joint_optimizer import joint_optimize
        result=joint_optimize(items,current,now=clock())
        for p in participants:
            rows=drafts.history(p['entity_id'],limit=1)['revisions']
            if not rows or rows[0]['revision']!=p['revision']:raise Conflict('draft_revision_conflict')
        return jsonify(ok=True,simulation=result)
    @bp.post('/api/energy-workbench/consumers/<int:entity>/simulate')
    def simulation(entity):
        actor(entity,'simulate');data=body(('revision','forecast_sha256','reviewed_policy_sha256'))
        return jsonify(ok=True,simulation=plan(entity,data))
    @bp.post('/api/energy-workbench/consumers/<int:entity>/recommendations')
    def save_recommendation(entity):
        who=actor(entity,'write');data=body(('revision','forecast_sha256','reviewed_policy_sha256','expected_event_revision','request_id','recommendation_sha256'))
        previous=replay(entity,data,'recommendation')
        if previous:return jsonify(ok=True,event=previous)
        result=plan(entity,data)
        if result.get('recommendation_sha256')!=data['recommendation_sha256'] or result['status']!='ready':raise Conflict('recommendation_changed')
        saved=append(entity,data,'recommendation',result,who)
        return jsonify(ok=True,event=saved)
    @bp.get('/api/energy-workbench/consumers/<int:entity>/recommendations/<string:sha>/observation')
    def read_recommendation_observation(entity,sha):
        actor(entity,'read')
        import re
        if request.args or not re.fullmatch('[0-9a-f]{64}',sha):raise ValueError('observation_query')
        if recommendation_observation is None:return jsonify(ok=True,available=False)
        history=events.history(entity,limit=100)
        saved=next((row for row in history if row['kind']=='recommendation' and row['document'].get('recommendation_sha256')==sha),None)
        if saved is None:raise ValueError('archived_recommendation_required')
        report=recommendation_observation(entity,saved['document']);report['recommendation_revision']=saved['revision']
        return jsonify(ok=True,available=True,report=report)
    @bp.post('/api/energy-workbench/consumers/<int:entity>/sessions')
    def create_session(entity):
        who=actor(entity,'write');data=body(('recommendation_sha256','expected_event_revision','request_id'))
        if planning_only:raise ValueError('planning_only_cannot_create_control_session')
        previous=replay(entity,data,'session')
        if previous:return jsonify(ok=True,event=previous)
        history=events.history(entity,limit=100)
        active=next((r['document'] for r in history if r['kind']=='session'),None)
        if active and active.get('state') in ('planned','shadow_running','start_intent','running','stop_intent'):raise Conflict('session_already_active')
        archived=next((r['document'] for r in history if r['kind']=='recommendation' and r['document'].get('recommendation_sha256')==data['recommendation_sha256']),None)
        if not archived:raise ValueError('archived_recommendation_required')
        if archived.get('planning_only') is True:raise ValueError('planning_only_cannot_create_control_session')
        ctx,row=context(entity)
        if not row or archived['draft_sha256']!=fingerprint(row['document']):raise Conflict('draft_revision_conflict')
        # Live transport is deliberately absent from this browser adapter.
        # The manager core has a separately approved live integration boundary.
        session=new_session(archived,entity,mode='shadow',now=clock())
        saved=append(entity,data,'session',session,who)
        return jsonify(ok=True,event=saved)
    @bp.post('/api/energy-workbench/consumers/<int:entity>/tick')
    def tick(entity):
        who=actor(entity,'write');data=body(('expected_event_revision','request_id'))
        previous=replay(entity,data,'session')
        if previous:return jsonify(ok=True,event=previous)
        history=events.history(entity,limit=100)
        current=next((r['document'] for r in history if r['kind']=='session'),None)
        if not current:raise ValueError('session_required')
        if current['mode']!='shadow':raise ValueError('shadow_session_required')
        ctx,row=context(entity);latest=forecast()
        result=advance(current,ctx,now=clock(),profile_sha256=fingerprint(row['document']) if row else None,
                       domain_ok=not ctx['profile']['existing_automation'] and fingerprint(ctx['profile']['existing_policy'])==current['policy_sha256'],forecast_valid=not latest['stale'] and instant(latest['valid_until'])>instant(clock()) and latest['input_sha256']==current['forecast_input_sha256'])
        saved=append(entity,data,'session',result,who)
        return jsonify(ok=True,event=saved)
    @bp.post('/api/energy-workbench/consumers/<int:entity>/outcomes')
    def outcome(entity):
        who=actor(entity,'write');data=body(('recommendation_sha256','expected_event_revision','request_id','note'))
        previous=replay(entity,data,'outcome')
        if previous:return jsonify(ok=True,event=previous)
        if type(data['note']) is not str or len(data['note'])>2000:raise ValueError('note_limit')
        history=events.history(entity,limit=100)
        saved_plan=next((r['document'] for r in history if r['kind']=='recommendation' and r['document'].get('recommendation_sha256')==data['recommendation_sha256']),None)
        if not saved_plan:raise ValueError('archived_recommendation_required')
        record=dict(schema='hc.energy.outcome.v1',recommendation_sha256=data['recommendation_sha256'],note=data['note'],
                    recorded_at=clock(),estimated_import_reduction_kwh=saved_plan['estimated_import_reduction_kwh'],
                    actual_savings_kwh=None,actual_savings_huf=None,baseline_verified=False,
                    reason='no_counterfactual_baseline_verified',physical_execution_verified=False)
        if outcome_evidence is not None:
            period=saved_plan['recommended'];record['consumption_evidence']=outcome_evidence(entity,period['start'],period['end'])
        saved=append(entity,data,'outcome',record,who)
        return jsonify(ok=True,event=saved)
    return bp


def install(app,*,db,get_bindings,get_power=None,environ=None):
    env=os.environ if environ is None else environ
    flag=env.get('ENERGY_WORKBENCH_ENABLED','0')
    if flag not in ('0','1'):raise ValueError('invalid_workbench_flag')
    if flag=='0':return
    if env.get('ENERGY_CONSUMER_OPERATOR_MODE')!='legacy_shared':raise ValueError('shared_operator_mode_required')
    connection=lambda:db.conn(dict_row)
    provider=ConsumerContextProvider(connection,lambda key,**kwargs:get_bindings().binding(key,**kwargs),entity_blocked)
    authorize=lambda entity,action:shared_operator(entity,action,public_origin=env.get('ENERGY_CONSUMER_PUBLIC_ORIGIN') or None)
    pilot=None;identity=env.get('ENERGY_MANAGER_PILOT_ENTITY_ID','')
    drafts=ConsumerConstraintDrafts(connection);forecast=ForecastProvider(connection);events=WorkbenchStore(connection)
    from energy_shadow_runner import ShadowRunner
    shadow=ShadowRunner(connection,drafts,provider,forecast,events)
    if identity:
        if not identity.isdecimal() or int(identity)<=0 or not callable(get_power):raise ValueError('invalid_pilot_binding')
        from energy_pilot import Pilot
        pilot=Pilot(db,get_power,provider,int(identity))
    def tick():
        try:
            if pilot is not None:pilot.tick()
        finally:shadow.tick()
    app.extensions['energy_manager_tick']=tick
    from energy_outcome import ConsumptionEvidence
    evidence=ConsumptionEvidence(connection,lambda:datetime.now(timezone.utc).isoformat())
    from energy_daily_coverage import DailyCoverage
    daily=DailyCoverage(connection)
    from energy_recommendation_observation import RecommendationObservation
    from energy_power_observation import PowerObservation
    power_observation=PowerObservation(connection,lambda:datetime.now(timezone.utc).isoformat())
    observation=RecommendationObservation(evidence,lambda:datetime.now(timezone.utc).isoformat(),power_evidence=power_observation)
    app.register_blueprint(workflow(drafts,provider,forecast,events,authorize,pilot=pilot,outcome_evidence=evidence,daily_coverage=daily,planning_only=True,recommendation_observation=observation))

    from energy_planning_api import workflow as planning_workflow
    from energy_planning_store import JointPlanStore
    from energy_tariff_store import TariffSnapshots
    app.register_blueprint(planning_workflow(drafts,provider,forecast,JointPlanStore(connection),TariffSnapshots(connection),observation,authorize,lambda:datetime.now(timezone.utc).isoformat()))
