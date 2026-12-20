"""Opt-in cost editor in HC's existing shared-operator deployment.

legacy_shared is not authentication or individual attribution. Browser origin /
custom-header checks prevent cross-site writes, not arbitrary direct clients.
No startup queries, DDL, collector, backfill, command path or automatic tariff.
"""
import os
from urllib.parse import urlsplit
from flask import Blueprint, jsonify, request
from psycopg.rows import dict_row
from energy_tariff_store import TariffSnapshots
from energy_tariff_p1_provider import P1TariffProvider
from energy_tariff_annual_store import P1DayArtifacts
from energy_tariff_service import CostService, DayCatalogue
from energy_tariff_api import cost_workflow
from energy_tariff_archive import CostArchives, ArchiveService

KEY = 'energy_tariff_integration'


def _origin(value):
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.path not in ('', '/') or parsed.query or parsed.fragment
                or parsed.username is not None or parsed.password is not None):
            raise ValueError()
        parsed.port  # Reject malformed/out-of-range ports, including bracket errors.
        return parsed
    except (ValueError, TypeError, AttributeError):
        raise ValueError('invalid_tariff_public_origin') from None


def shared_operator(contract_id, action, *, public_origin=None):
    if action not in ('read', 'write', 'estimate', 'catalogue'):
        return None
    if action != 'read':
        try:
            incoming = _origin(request.headers.get('Origin', ''))
            expected = _origin(public_origin or request.host_url)
            if (incoming.scheme != expected.scheme or incoming.netloc != expected.netloc
                    or request.headers.get('X-HC-Cost-Editor') != '1'
                    or request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin')):
                return None
        except ValueError:
            return None
    return 'hc:shared-operator'


def install_tariff_integration(app, *, db, enabled=False, operator_mode='disabled',
                               authorize=None, public_origin=None, clock=None):
    if type(enabled) is not bool:
        raise ValueError('invalid_tariff_editor_flag')
    if KEY in app.extensions:
        raise ValueError('tariff_integration_already_installed')
    capability = dict(schema='hc.energy.cost.capability.v1', available=False,
                      mode='disabled', individually_attributed=False,
                      collection_enabled=False, preview_persisted=False,
                      can_issue_energy_commands=False)
    if not enabled:
        bp = Blueprint('energy_tariff_disabled', __name__)
        @bp.get('/api/utility/energy-cost/capabilities')
        def disabled():
            response = jsonify(ok=True, **capability)
            response.headers['Cache-Control'] = 'no-store'
            return response
        app.register_blueprint(bp)
    else:
        if operator_mode == 'legacy_shared':
            if authorize is not None:
                raise ValueError('ambiguous_tariff_operator_mode')
            if public_origin is not None:
                _origin(public_origin)
            authorize = lambda contract, action: shared_operator(contract, action, public_origin=public_origin)
        elif operator_mode != 'trusted_callback' or not callable(authorize):
            raise ValueError('explicit_tariff_operator_mode_required')
        connection = lambda: db.conn(dict_row)
        service = CostService(TariffSnapshots(connection), P1TariffProvider(connection),
                              P1DayArtifacts(connection), clock=clock)
        bp = cost_workflow(service, DayCatalogue(connection), authorize,
                           archives=ArchiveService(service, CostArchives(connection)))
        @bp.after_request
        def operator_metadata(response):
            if request.endpoint == 'energy_tariff_cost.capabilities' and response.status_code == 200:
                data = response.get_json()
                data.update(mode=operator_mode, individually_attributed=False)
                response.set_data(app.json.dumps(data))
            return response
        app.register_blueprint(bp)
        capability.update(available=True, mode=operator_mode)
    app.extensions[KEY] = capability
    return dict(capability)


def install_from_environment(app, *, db, environ=None):
    env = os.environ if environ is None else environ
    enabled = env.get('ENERGY_TARIFF_EDITOR_ENABLED', '0')
    if enabled not in ('0', '1'):
        raise ValueError('invalid_tariff_editor_flag')
    return install_tariff_integration(app, db=db, enabled=enabled == '1',
        operator_mode=env.get('ENERGY_TARIFF_OPERATOR_MODE', 'disabled'),
        public_origin=env.get('ENERGY_TARIFF_PUBLIC_ORIGIN') or None)
