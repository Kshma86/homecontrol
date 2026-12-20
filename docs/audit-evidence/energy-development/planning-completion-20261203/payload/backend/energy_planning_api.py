"""Pinned two-task plans: simulate, archive, replay and observe; never execute."""
from flask import Blueprint,jsonify,request
from energy_consumer_simulation import fingerprint
from energy_planning_cost import cost_optimize
from energy_planning_evaluation import evaluate
from energy_workbench_store import Conflict
from energy_tariff_store import TariffStoreError
import psycopg


def workflow(drafts,contexts,forecast,store,tariffs,observation,authorize,clock):
    bp=Blueprint('energy_joint_plans',__name__)
    @bp.after_request
    def cache(response):response.headers['Cache-Control']='no-store';return response
    @bp.errorhandler(ValueError)
    def invalid(e):return jsonify(ok=False,error=str(e)),getattr(e,'status',409 if isinstance(e,Conflict) else 400)
    @bp.errorhandler(PermissionError)
    def denied(e):return jsonify(ok=False,error='operator_required'),403
    @bp.errorhandler(psycopg.Error)
    def db_error(e):return jsonify(ok=False,error='planning_database_unavailable'),503
    def actor(ids,action):
        who=authorize(0,action)
        if type(who) is not str or not who.strip():raise PermissionError()
        for identity in ids:
            if authorize(identity,action)!=who:raise PermissionError()
        return who
    def body(fields):
        if request.content_length is None or request.content_length>50000:raise ValueError('planning_request_size')
        data=request.get_json(silent=True)
        if type(data) is not dict or set(data)!=set(fields.split()):raise ValueError('planning_request_fields')
        return data
    def participants(data):
        items=data['consumers']
        if type(items) is not list or len(items)!=2:raise ValueError('joint_requires_two_consumers')
        for p in items:
            if type(p) is not dict or set(p)!={'entity_id','revision'} or any(type(p[k]) is not int or p[k]<1 for k in p):raise ValueError('joint_consumer_fields')
        ids=sorted(p['entity_id'] for p in items)
        if ids[0]==ids[1]:raise ValueError('joint_consumer_identity')
        return ids
    def tariff(ref):
        if ref is None:return None
        if type(ref) is not dict or set(ref)!={'contract_id','revision','document_sha256'}:raise ValueError('planning_tariff_reference')
        if type(ref['revision']) is not int or not 1<=ref['revision']<=2147483647:raise ValueError('planning_tariff_revision')
        rows=tariffs.history(ref['contract_id'],before_revision=ref['revision']+1,limit=1)['snapshots']
        if type(ref['document_sha256']) is not str or len(ref['document_sha256'])!=64:raise ValueError('planning_tariff_hash')
        if not rows or rows[0]['revision']!=ref['revision'] or rows[0]['document_sha256']!=ref['document_sha256']:raise Conflict('planning_tariff_changed')
        return rows[0]
    def build(data):
        items=[]
        for p in data['consumers']:
            rows=drafts.history(p['entity_id'],limit=1)['revisions']
            if not rows or rows[0]['revision']!=p['revision']:raise Conflict('draft_revision_conflict')
            items.append(dict(entity_id=p['entity_id'],revision=p['revision'],document=rows[0]['document'],context=contexts(p['entity_id'])))
        current=forecast()
        if data['forecast_sha256']!=current['forecast_sha256']:raise Conflict('forecast_changed')
        price=tariff(data['tariff_ref'])
        result=cost_optimize(items,current,now=clock(),tariff_record=price)
        for p in data['consumers']:
            if drafts.history(p['entity_id'],limit=1)['revisions'][0]['revision']!=p['revision']:raise Conflict('draft_revision_conflict')
        return dict(schema='hc.energy.joint.plan.v1',model_version='joint-planning-completion-v1',simulation=result,
                    consumers=sorted(items,key=lambda i:i['entity_id']),forecast=current,tariff=price)
    @bp.post('/api/energy-planning/simulate')
    def simulate():
        data=body('consumers forecast_sha256 tariff_ref');actor(participants(data),'simulate')
        return jsonify(ok=True,simulation=build(data)['simulation'])
    @bp.post('/api/energy-planning/plans')
    def save():
        data=body('consumers forecast_sha256 tariff_ref recommendation_sha256 request_id');who=actor(participants(data),'write')
        previous=store.replay(data['request_id'],data,who)
        if previous:return jsonify(ok=True,plan=previous,replayed=True)
        document=build(data)
        if document['simulation']['status']!='ready' or document['simulation']['recommendation_sha256']!=data['recommendation_sha256']:raise Conflict('joint_recommendation_changed')
        return jsonify(ok=True,plan=store.append(data['request_id'],data,document,who),replayed=False)
    @bp.get('/api/energy-planning/plans')
    def history():
        if set(request.args)-{'first','second','before'} or any(len(request.args.getlist(k))!=1 for k in request.args):raise ValueError('planning_query')
        try:ids=sorted([int(request.args['first']),int(request.args['second'])])
        except (KeyError,ValueError):raise ValueError('planning_pair_required')
        actor(ids,'read')
        return jsonify(ok=True,**store.history(ids,before=request.args.get('before')))
    def pinned(plan_id):
        record=store.get(plan_id);actor(record['document']['simulation']['entity_ids'],'read');return record
    @bp.get('/api/energy-planning/plans/<uuid:plan_id>')
    def read(plan_id):return jsonify(ok=True,plan=pinned(str(plan_id)))
    @bp.get('/api/energy-planning/plans/<uuid:plan_id>/verify')
    def verify(plan_id):
        record=pinned(str(plan_id));doc=record['document']
        replay=cost_optimize(doc['consumers'],doc['forecast'],now=doc['simulation']['generated_at'],tariff_record=doc['tariff'])
        if fingerprint(replay)!=fingerprint(doc['simulation']):raise ValueError('joint_archive_replay_mismatch')
        return jsonify(ok=True,verified=True,plan_id=record['plan_id'],document_sha256=record['document_sha256'],can_issue_energy_commands=False)
    @bp.get('/api/energy-planning/plans/<uuid:plan_id>/evaluation')
    def evaluation(plan_id):
        doc=pinned(str(plan_id))['document']
        return jsonify(ok=True,report=evaluate(doc,observation))
    return bp
