"""Deterministic feasibility of ONE proposed contiguous run; never executes it."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from energy_consumer_constraints import ConstraintError, validate_draft, _digest


def instant(value):
    if type(value) is not str or len(value) > 40 or 'T' not in value:
        raise ConstraintError('timestamp_required')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise ConstraintError('timestamp_required') from None


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def simulate(document, profile, observation, proposal, *, now):
    """profile/observation must come from server providers, never the request body.

    A feasible result is ONLY a timing/capability scenario; it carries no approval,
    physical verification, savings estimate, allocation or execution authority.
    """
    document = validate_draft(document)
    if type(proposal) is not dict or set(proposal) != {'start_at', 'run_seconds'}:
        raise ConstraintError('proposal_fields')
    start = instant(proposal['start_at']); clock = instant(now)
    run = proposal['run_seconds']
    if type(run) is not int or not 1 <= run <= 604800:
        raise ConstraintError('run_seconds_range')
    try:
        end = start + timedelta(seconds=run)
    except OverflowError:
        raise ConstraintError('proposal_time_range') from None
    reasons = []; unknown = []
    add = lambda code: reasons.append(code) if code not in reasons else None
    missing = lambda code: unknown.append(code) if code not in unknown else None
    if start < clock:
        add('start_in_past')
    valid_profile = (type(profile) is dict and type(profile.get('entity_id')) is int
        and profile['entity_id'] > 0 and profile.get('capability_basis') == 'configured_metric_inventory'
        and profile.get('kind') in ('measurement_only', 'switch_candidate', 'unknown')
        and all(type(profile.get(key)) is bool for key in ('switch_mapping', 'switch_command_supported'))
        and type(profile.get('existing_automation')) is list
        and all(type(item) is str for item in profile['existing_automation'])
        and type(profile.get('exclusion_reasons')) is list
        and all(type(item) is str for item in profile['exclusion_reasons'])
        and type(profile.get('existing_policy')) is dict)
    policy = {}
    if not valid_profile:
        missing('inventory_unavailable')
    else:
        if profile['kind'] != 'switch_candidate' or not profile['switch_mapping']:
            add('not_switchable')
        if not profile['switch_command_supported']:
            add('command_path_unavailable')
        if 'deployment_restricted' in profile['exclusion_reasons']:
            add('deployment_restricted')
        known_exclusions = {'deployment_restricted', 'existing_domain_automation',
            'energy_profile_not_approved', 'safety_constraints_not_validated',
            'no_switch_mapping', 'unsupported_command_adapter'}
        if any(reason not in known_exclusions for reason in profile['exclusion_reasons']):
            missing('inventory_conditions_unrecognized')
        if profile['existing_automation']:
            add('domain_automation_active')
        policy = profile['existing_policy']
        # A local-clock scheduler window has no safe generic interpretation here.
        if policy.get('window_start') is not None or policy.get('window_end') is not None:
            add('domain_window_requires_review')
    timing, control = document['timing'], document['control']
    bounds = {}
    for mode in ('on', 'off'):
        for prefix in ('min', 'max'):
            key = f'{prefix}_{mode}_seconds'
            configured = timing[key]
            domain = policy.get(f'{prefix}_{mode}_minutes')
            if domain is not None and (type(domain) is not int or not 0 <= domain <= 10080):
                missing('domain_policy_invalid'); domain = None
            limits = [n for n in (configured, None if domain is None else domain * 60) if n is not None]
            bounds[key] = (max(limits) if prefix == 'min' else min(limits)) if limits else None
            if configured is None:
                missing('draft_constraints_incomplete')
        low, high = bounds[f'min_{mode}_seconds'], bounds[f'max_{mode}_seconds']
        if low is not None and high is not None and low > high:
            add('domain_bounds_conflict')
    for key in ('earliest_start', 'deadline', 'required_run_seconds'):
        if timing[key] is None: missing('draft_constraints_incomplete')
    for key in ('can_start', 'can_stop', 'interruptible', 'ack_timeout_seconds'):
        if control[key] is None: missing('draft_constraints_incomplete')
    if control['can_start'] is False: add('start_not_allowed')
    # This proposal includes an explicit stop at its end, even if uninterruptible.
    if control['can_stop'] is False: add('stop_not_allowed')
    if timing['earliest_start'] and start < instant(timing['earliest_start']): add('before_earliest_start')
    if timing['deadline'] and end > instant(timing['deadline']): add('after_deadline')
    if timing['required_run_seconds'] is not None and run != timing['required_run_seconds']:
        add('required_run_mismatch')
    if bounds['min_on_seconds'] is not None and run < bounds['min_on_seconds']: add('run_too_short')
    if bounds['max_on_seconds'] is not None and run > bounds['max_on_seconds']: add('run_too_long')
    valid_state = (type(observation) is dict and valid_profile
        and type(observation.get('entity_id')) is int and observation['entity_id'] == profile['entity_id']
        and type(observation.get('is_on')) is bool
        and type(observation.get('manual_override_active')) is bool)
    if not valid_state:
        missing('state_unavailable')
    else:
        try:
            observed = instant(observation.get('observed_at'))
            age = (clock - observed).total_seconds()
            if not -5 <= age <= 30:
                missing('state_stale_or_invalid')
            else:
                if observation['manual_override_active']: add('manual_override_active')
                if observation['is_on']: add('already_running')
                changed = instant(observation.get('last_changed_at'))
                earliest = (instant(observation.get('last_changed_earliest_at'))
                    if 'last_changed_earliest_at' in observation else changed)
                if earliest > changed or changed > observed:
                    missing('state_stale_or_invalid')
                else:
                    shortest = (start - changed).total_seconds()
                    longest = (start - earliest).total_seconds()
                    low, high = bounds['min_off_seconds'], bounds['max_off_seconds']
                    if low is not None:
                        if longest < low: add('off_too_short')
                        elif shortest < low: missing('off_interval_uncertain')
                    if high is not None:
                        if shortest > high: add('off_too_long')
                        elif longest > high: missing('off_interval_uncertain')
        except ConstraintError:
            missing('state_stale_or_invalid')
    return {'schema': 'hc.energy.consumer.simulation.v1',
            'status': 'blocked' if reasons else 'insufficient_data' if unknown else 'feasible',
            'scope': 'single_contiguous_run_timing_and_capability',
            'reasons': reasons, 'missing': unknown, 'effective_bounds': bounds,
            'proposal': {'start_at': start.isoformat(), 'end_at': end.isoformat(), 'run_seconds': run},
            'evaluated_at': clock.isoformat(), 'draft_sha256': _digest(document),
            'context_sha256': fingerprint({'profile': profile, 'observation': observation}),
            'energy_control_approved': False, 'can_issue_energy_commands': False,
            'physical_balance_verified': False, 'comfort_and_safety_verified': False}
