"""Deterministic pilot state machine; caller persists intent before dispatch.

No MQTT imports. Shadow intents cannot be dispatched. Command retry after an
unknown acknowledgement is deliberately forbidden: reconcile observed state.
"""
from datetime import timedelta
from energy_consumer_simulation import instant,fingerprint


def fresh(observation,now):
    try:
        return (type(observation) is dict and type(observation.get('is_on')) is bool
                and type(observation.get('manual_override_active')) is bool
                and -5<=(instant(now)-instant(observation['observed_at'])).total_seconds()<=30)
    except (ValueError,TypeError,KeyError):return False


def new_session(plan,entity_id,*,mode,now):
    if plan.get('planning_only') is True or plan.get('execution_eligible') is False:
        raise ValueError('planning_only_cannot_create_control_session')
    if mode not in ('shadow','live') or plan.get('status')!='ready':raise ValueError('valid_plan_required')
    if type(entity_id) is not int or entity_id<=0:raise ValueError('entity_id_required')
    return dict(schema='hc.energy.manager.session.v1',entity_id=entity_id,mode=mode,state='planned',
                plan_sha256=plan['recommendation_sha256'],draft_sha256=plan['draft_sha256'],
                context_sha256=plan['context_sha256'],forecast_sha256=plan['forecast_sha256'],
                forecast_input_sha256=plan.get('forecast_input_sha256'),policy_sha256=plan.get('readiness',{}).get('policy_sha256'),
                start=plan['recommended']['start'],end=plan['recommended']['end'],
                created_at=now,revision=0,command_intent=None,reason=None)


def advance(session,context,*,now,approved=False,profile_sha256=None,domain_ok=False,
            forecast_valid=False,command_observation=None,ack_timeout_seconds=30):
    value=dict(session);clock=instant(now);state=value['state'];value['revision']+=1
    value['command_intent']=None
    if value.get('planning_only') is True:
        return dict(value,state='blocked',reason='planning_only_no_device_commands')
    terminal={'completed','cancelled','blocked','unknown','manual_takeover'}
    if state in terminal:return dict(value,state=state)
    obs=context.get('observation') or {};profile=context.get('profile') or {}
    safe=(fresh(obs,now) and obs.get('entity_id')==value['entity_id'] and profile.get('entity_id')==value['entity_id'])
    if not safe:
        # Zigbee state reports may be farther apart than the command freshness
        # limit. A confirmed run may wait briefly, but stale data never permits
        # a command. Invalid identity, manual override and long gaps still stop.
        try:
            age=(clock-instant(obs['observed_at'])).total_seconds()
            waiting=(state=='running' and value['mode']=='live'
                and type(obs.get('is_on')) is bool and obs['is_on'] is True
                and obs.get('manual_override_active') is False
                and obs.get('entity_id')==value['entity_id']
                and profile.get('entity_id')==value['entity_id']
                and 30<age<=90 and clock<=instant(value['end'])+timedelta(seconds=30))
        except (ValueError,TypeError,KeyError):waiting=False
        if waiting:return dict(value,reason='waiting_for_fresh_observation_no_command')
        return dict(value,state='unknown' if state!='planned' else 'blocked',reason='fresh_observation_required')
    if obs['manual_override_active']:
        return dict(value,state='manual_takeover',reason='manual_override_no_automatic_off')
    if state=='planned':
        if clock<instant(value['start']):return value
        if clock>instant(value['start'])+timedelta(seconds=30):return dict(value,state='cancelled',reason='start_expired')
        if obs['is_on']:return dict(value,state='blocked',reason='already_on')
        if (profile.get('kind')!='switch_candidate' or profile.get('switch_mapping') is not True
                or profile.get('switch_command_supported') is not True or profile.get('existing_automation')
                or 'deployment_restricted' in profile.get('exclusion_reasons',[])):
            return dict(value,state='blocked',reason='consumer_not_available_for_energy_control')
        if not domain_ok or not forecast_valid or profile_sha256!=value['draft_sha256']:
            return dict(value,state='blocked',reason='plan_context_changed_or_invalid')
        if value['mode']=='live' and approved is not True:return dict(value,state='blocked',reason='explicit_pilot_approval_required')
        if value['mode']=='shadow':return dict(value,state='shadow_running',reason='no_command_published')
        command=dict(value=True,entity_id=value['entity_id'],intent_id=fingerprint(dict(plan=value['plan_sha256'],action='start')))
        return dict(value,state='start_intent',command_intent=command,intent_at=now)
    if state in ('start_intent','stop_intent'):
        target=state=='start_intent'
        # This is observed post-dispatch state, not a device-correlated ACK.
        if (type(command_observation) is dict and command_observation.get('dispatched') is True
                and obs['is_on']==target and instant(obs['observed_at'])>instant(value['intent_at'])):
            return dict(value,state='running' if target else 'completed',reason='post_command_state_observed')
        if clock-instant(value['intent_at'])>timedelta(seconds=ack_timeout_seconds):
            return dict(value,state='unknown',reason='command_outcome_unknown_no_retry')
        return value
    if state=='shadow_running':
        if clock>=instant(value['end']):return dict(value,state='completed',reason='shadow_complete_no_measurement_claim')
        return value
    if state=='running':
        if not obs['is_on']:return dict(value,state='manual_takeover',reason='external_off_no_restart')
        if clock<instant(value['end']):return value
        if clock>instant(value['end'])+timedelta(seconds=30):
            return dict(value,state='unknown',reason='finish_observation_grace_expired_no_command')
        # Stopping belongs to the accepted pilot's finish policy. Revoking
        # approval or changing domain ownership does not imply a generic OFF.
        if not domain_ok or approved is not True:
            return dict(value,state='unknown',reason='finish_policy_requires_operator')
        command=dict(value=False,entity_id=value['entity_id'],intent_id=fingerprint(dict(plan=value['plan_sha256'],action='stop')))
        return dict(value,state='stop_intent',command_intent=command,intent_at=now)
    raise ValueError('unknown_manager_state')
