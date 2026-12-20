"""Opt-in Flask adapter; requires an existing trusted operator boundary.

authorize(entity_id, action) must enforce authentication, resource permissions
and CSRF for browser writes; return a trusted nonempty actor string or None.
No fallback actor, no authorization from the JSON body, no device dependencies.
"""
from datetime import datetime, timezone
from flask import Blueprint, jsonify, request

from energy_consumer_constraints import ConstraintError
from energy_consumer_simulation import simulate


def constraint_workflow(store, context_provider, authorize, clock=None):
    if not callable(authorize):
        raise TypeError('trusted_authorizer_required')
    clock = clock or (lambda: datetime.now(timezone.utc).isoformat())
    bp = Blueprint('energy_consumer_constraints', __name__)

    @bp.after_request
    def no_store(response):
        response.headers['Cache-Control'] = 'no-store'
        return response

    @bp.errorhandler(ConstraintError)
    def invalid(error):
        return jsonify(ok=False, error=error.code), error.status

    def actor_for(entity_id, action):
        actor = authorize(entity_id, action)
        if type(actor) is not str or not actor.strip():
            raise ConstraintError('operator_required', 403)
        return actor

    def body(keys):
        if request.content_length is None or request.content_length > 20000:
            raise ConstraintError('request_size', 413)
        data = request.get_json(silent=True)
        if type(data) is not dict or set(data) != set(keys):
            raise ConstraintError('request_fields')
        return data

    def latest(entity_id):
        rows = store.history(entity_id, limit=1)['revisions']
        return rows[0] if rows else None

    @bp.get('/api/power-wall/consumer-profiles/<int:entity_id>/constraints')
    def read(entity_id):
        actor_for(entity_id, 'read')
        history = store.history(entity_id, limit=20)
        return jsonify(ok=True, schema='hc.energy.consumer.editor.v1', entity_id=entity_id,
                       latest=history['revisions'][0] if history['revisions'] else None, history=history)

    @bp.post('/api/power-wall/consumer-profiles/<int:entity_id>/constraints')
    def save(entity_id):
        actor = actor_for(entity_id, 'write')
        data = body(('expected_revision', 'document', 'reason', 'request_id'))
        record = store.save(entity_id, data['expected_revision'], data['document'],
                            actor=actor, reason=data['reason'], request_id=data['request_id'])
        return jsonify(ok=True, schema='hc.energy.consumer.editor.v1', entity_id=entity_id, latest=record)

    @bp.post('/api/power-wall/consumer-profiles/<int:entity_id>/constraints/simulate')
    def simulation(entity_id):
        actor_for(entity_id, 'simulate')
        data = body(('revision', 'proposal'))
        if type(data['revision']) is not int or data['revision'] < 1:
            raise ConstraintError('revision_required')
        row = latest(entity_id)
        if not row or row['revision'] != data['revision']:
            raise ConstraintError('revision_conflict', 409)
        context = context_provider(entity_id)
        if type(context) is not dict:
            context = {}
        profile = context.get('profile')
        # Never accept a provider result for a different entity.
        if type(profile) is not dict or profile.get('entity_id') != entity_id:
            profile = None
        result = simulate(row['document'], profile, context.get('observation'), data['proposal'], now=clock())
        if latest(entity_id)['revision'] != row['revision']:
            raise ConstraintError('revision_conflict', 409)
        return jsonify(ok=True, entity_id=entity_id, revision=row['revision'], simulation=result)

    return bp
