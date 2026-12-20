"""Explicit opt-in integration into the existing HC shared-operator deployment.

legacy_shared is NOT authentication or individual attribution. Same-origin and a
custom header protect browser writes against CSRF, not malicious direct clients.
Only drafts/simulation are supported; no device commands or owner approval.
"""
import os
from urllib.parse import urlsplit
from flask import request
from psycopg.rows import dict_row

from deployment_policy import entity_blocked
from energy_consumer_constraints import ConsumerConstraintDrafts
from energy_consumer_context import ConsumerContextProvider
from energy_consumer_workflow import constraint_workflow

DISABLED = {'schema': 'hc.energy.consumer.editor.capability.v1', 'available': False,
            'mode': 'disabled', 'individually_attributed': False}


def shared_operator(entity_id, action, *, public_origin=None):
    # Fits the current deployment's shared operator model. Never reuse mower
    # credentials, trust caller-supplied actor headers, or claim owner identity.
    if action not in ('read', 'write', 'simulate'):
        return None
    if action != 'read':
        try:
            origin = urlsplit(request.headers.get('Origin', ''))
            host = urlsplit(public_origin or request.host_url)
            if (origin.scheme not in ('http', 'https') or origin.scheme != host.scheme
                    or origin.netloc != host.netloc or origin.path not in ('', '/')
                    or origin.username or origin.password or origin.query or origin.fragment
                    or request.headers.get('X-HC-Constraint-Editor') != '1'
                    or request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin')):
                return None
        except ValueError:
            return None
    return 'hc:shared-operator'


def install_consumer_integration(app, *, db, get_bindings, enabled=False,
                                 operator_mode='disabled', authorize=None, clock=None, public_origin=None):
    if type(enabled) is not bool:
        raise ValueError('invalid_consumer_draft_flag')
    capability = dict(DISABLED)
    app.extensions['consumer_constraint_capability'] = capability
    if not enabled:
        return capability
    if operator_mode == 'legacy_shared':
        if authorize is not None:
            raise ValueError('ambiguous_operator_mode')
        if public_origin is not None:
            parsed = urlsplit(public_origin)
            if (parsed.scheme not in ('http', 'https') or not parsed.netloc
                    or parsed.path not in ('', '/') or parsed.query or parsed.fragment
                    or parsed.username or parsed.password):
                raise ValueError('invalid_consumer_public_origin')
        authorize = lambda entity, action: shared_operator(entity, action, public_origin=public_origin)
    elif operator_mode != 'trusted_callback' or not callable(authorize):
        raise ValueError('explicit_operator_mode_required')
    connection = lambda: db.conn(dict_row)
    # Lazily resolve existing process bindings; no startup DB query/schema writes.
    binding = lambda key, **kwargs: get_bindings().binding(key, **kwargs)
    provider = ConsumerContextProvider(connection, binding, entity_blocked, clock=clock)
    app.register_blueprint(constraint_workflow(ConsumerConstraintDrafts(connection), provider, authorize,
        clock=(lambda: clock().isoformat()) if clock else None))
    capability.update(available=True, mode=operator_mode)
    return capability


def install_from_environment(app, *, db, get_bindings, environ=None):
    env = os.environ if environ is None else environ
    enabled = env.get('ENERGY_CONSUMER_DRAFTS_ENABLED', '0')
    if enabled not in ('0', '1'):
        raise ValueError('invalid_consumer_draft_flag')
    return install_consumer_integration(app, db=db, get_bindings=get_bindings,
        enabled=enabled == '1', operator_mode=env.get('ENERGY_CONSUMER_OPERATOR_MODE', 'disabled'),
        public_origin=env.get('ENERGY_CONSUMER_PUBLIC_ORIGIN') or None)
