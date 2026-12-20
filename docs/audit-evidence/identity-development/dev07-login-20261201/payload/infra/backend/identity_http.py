"""Explicit isolated HTTP boundary. Intentionally NOT installed in app.py.

No proxy-header trust, login endpoint, implicit public route or permission wildcard.
Call install FIRST, before startup/capacity hooks, on an isolated Flask app.
"""
from dataclasses import dataclass
import hmac
import json
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from flask import g, jsonify, request
from identity_store import StoreUnavailable, digest

COOKIE = '__Host-hc_session'
POLICY = json.loads(Path(__file__).with_name('identity_policy.json').read_text())
RULES = json.loads(Path(__file__).with_name('identity_slice_rules.json').read_text())


@dataclass(frozen=True)
class Resource:
    installation_id: str
    key: str

    def __post_init__(self):
        UUID(self.installation_id)
        if not self.key or len(self.key) > 256 or self.key == '*':
            raise ValueError('invalid_resource')


def permitted(actor, action, resource):
    if action not in POLICY['permissions'] or resource is None:
        return False
    for installation, role, key, actions in actor.grants:
        if installation != resource.installation_id or key not in ('*', resource.key) or action not in actions:
            continue
        if actor.kind == 'human':
            role_policy = POLICY['human_roles'].get(role)
            if role_policy and action in role_policy['permissions']:
                return True
        elif actor.kind == 'service' and role is None:
            if action in POLICY['service_principals']['explicit_grant_candidates']:
                return True
    return False


def set_session_cookie(response, issued):
    # There is NO HTTP downgrade; fixed-origin login verification is still required.
    if not request.is_secure:
        raise ValueError('https_required_for_session_cookie')
    response.set_cookie(COOKIE, issued.token, secure=True, httponly=True,
                        samesite='Strict', path='/', max_age=28800)


def install_identity_boundary(app, store, *, origin, resolve_resource, auth_protocol=None):
    parsed = urlsplit(origin)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment or origin.endswith('/')):
        raise ValueError('exact_https_origin_required')
    if app.before_request_funcs.get(None):
        raise ValueError('identity_boundary_must_be_first')
    if 'identity_boundary' in app.extensions:
        raise ValueError('identity_boundary_already_installed')
    app.extensions['identity_boundary'] = True
    if auth_protocol is not None:
        if auth_protocol.origin != origin or auth_protocol.store is not store:
            raise ValueError('auth_protocol_configuration_mismatch')
        auth_protocol.register(app)

    @app.after_request
    def identity_no_cache(response):
        response.headers['Cache-Control'] = 'no-store'
        return response

    @app.before_request
    def authorize():
        correlation = str(uuid4())
        actor = None
        resource = None
        action = 'unknown'
        def finish(allowed, reason, status):
            try:
                store.audit(actor, action, resource, allowed, reason, correlation)
            except StoreUnavailable:
                return jsonify(ok=False, error='identity_store_unavailable'), 503
            if allowed:
                g.request_actor = actor
                g.identity_resource = resource
                g.identity_correlation_id = correlation
                return None
            return jsonify(ok=False, error=reason, correlation_id=correlation), status
        # Environment scheme/Host must match fixed deployment configuration.
        # X-Forwarded-* / X-Actor-* never supply identity or TLS evidence.
        if not request.is_secure or request.host_url.rstrip('/') != origin:
            return finish(False, 'trusted_https_required', 403)
        if auth_protocol is not None and auth_protocol.handles():
            return auth_protocol.dispatch()
        auth = request.headers.get('Authorization')
        cookie = request.cookies.get(COOKIE)
        if auth and cookie:
            return finish(False, 'ambiguous_credentials', 401)
        try:
            if auth:
                if not auth.startswith('Bearer '):
                    return finish(False, 'authentication_required', 401)
                actor = store.resolve(auth[7:], service=True)
            elif cookie:
                actor = store.resolve(cookie)
            if actor is None:
                return finish(False, 'authentication_required', 401)
            method = 'GET' if request.method == 'HEAD' else request.method
            key = (request.url_rule.rule if request.url_rule else '', method)
            rule = RULES.get(key[0], {}).get(method)
            if rule is None:
                return finish(False, 'route_not_authorized', 403)
            action = rule['action']
            # Resolver receives only server route+pathargs+action, never actor claims/body.
            resource = resolve_resource(key[0], dict(request.view_args or {}), action, actor)
            if not permitted(actor, action, resource):
                return finish(False, 'permission_denied', 403)
            if rule['fresh_auth'] and not actor.fresh:
                return finish(False, 'fresh_auth_required', 403)
            if actor.kind == 'human' and method not in ('GET', 'HEAD'):
                csrf = request.headers.get('X-HC-CSRF', '')
                if (request.headers.get('Origin') != origin or len(csrf) != 47
                        or not csrf.startswith('hcc_') or not csrf.isascii()
                        or not hmac.compare_digest(digest('csrf', csrf), actor.csrf_hash)):
                    return finish(False, 'csrf_required', 403)
            return finish(True, 'authorized', 200)
        except StoreUnavailable:
            return jsonify(ok=False, error='identity_store_unavailable'), 503
