"""Read-only inventory projections. A mapped switch is not an Energy approval."""

PROFILE_SQL = """
select e.id as entity_id, d.id as device_id, d.platform,
       e.name as entity_name, d.name as device_name, d.location,
       e.topic_base, d.manufacturer, d.model,
       array(select distinct em.metric_key from hc.entity_metric em
             where em.entity_id = e.id order by em.metric_key) as metric_keys,
       wp.always_on, wp.auto_climate, wp.scheduler_enabled,
       wp.scheduler_mode,
       to_char(wp.scheduler_window_start, 'HH24:MI') as window_start,
       to_char(wp.scheduler_window_end, 'HH24:MI') as window_end,
       wp.scheduler_min_on_minutes as min_on_minutes,
       wp.scheduler_max_on_minutes as max_on_minutes,
       wp.scheduler_min_off_minutes as min_off_minutes,
       wp.scheduler_max_off_minutes as max_off_minutes
from hc.entity e join hc.device d on d.id = e.device_id
left join hc.power_wall_policy wp on wp.entity_id = e.id
where e.is_active = true and d.is_active = true
  and (d.platform in ('zigbee', 'tuya')
       or (d.platform = 'wifi' and d.manufacturer = 'Shelly'))
  and exists (select 1 from hc.entity_metric em where em.entity_id = e.id
              and em.metric_key in ('switch_state', 'power', 'power_w',
                                   'current', 'current_a', 'mains_voltage_v',
                                   'voltage_v', 'energy_kwh', 'energy_calc_kwh'))
  and not exists (select 1 from hc.entity_metric em where em.entity_id = e.id
                  and em.metric_key in ('contact', 'occupancy', 'motion',
                                       'presence', 'brightness', 'color', 'color_temp'))
order by e.id
limit 1001
"""

POWER_KEYS = frozenset(('power', 'power_w'))
ENERGY_KEYS = frozenset(('energy_kwh', 'energy_calc_kwh'))
ELECTRICAL_KEYS = POWER_KEYS | ENERGY_KEYS | frozenset((
    'current', 'current_a', 'mains_voltage_v', 'voltage_v'))


def build_consumer_profiles(fetch_all, blocked):
    """One SELECT; no schema initialization, cache, history query or commands."""
    rows = fetch_all(PROFILE_SQL, ())
    if len(rows) > 1000:
        # A truncated inventory must not look complete to a later planner.
        raise ValueError('consumer_profile_inventory_limit')
    profiles = []
    for row in rows:
        keys = frozenset(row.get('metric_keys') or ())
        measured = bool(keys & ELECTRICAL_KEYS)
        switch_mapped = 'switch_state' in keys
        # Current command adapters are explicitly Tuya and Zigbee only.
        adapter = ((row.get('platform') == 'tuya' and bool(row.get('entity_name')))
                   or (row.get('platform') == 'zigbee' and bool(row.get('topic_base'))))
        restricted = bool(blocked(row))
        supported = switch_mapped and adapter and not restricted
        automation = [name for name in ('always_on', 'auto_climate', 'scheduler_enabled')
                      if row.get(name) is True]
        reasons = ['energy_profile_not_approved', 'safety_constraints_not_validated']
        if not switch_mapped:
            reasons.append('no_switch_mapping')
        elif not adapter:
            reasons.append('unsupported_command_adapter')
        if restricted:
            reasons.append('deployment_restricted')
        if automation:
            reasons.append('existing_domain_automation')
        profiles.append({
            'entity_id': row['entity_id'], 'device_id': row['device_id'],
            'name': row.get('device_name') or row.get('entity_name'),
            'location': row.get('location'), 'platform': row.get('platform'),
            'kind': ('switch_candidate' if switch_mapped else
                     'measurement_only' if measured else 'unknown'),
            'capability_basis': 'configured_metric_inventory',
            'power_mapping': bool(keys & POWER_KEYS),
            'energy_mapping': bool(keys & ENERGY_KEYS),
            'electrical_measurement_mapping': measured,
            'switch_mapping': switch_mapped,
            'switch_command_supported': bool(supported),
            'existing_automation': automation,
            'existing_policy': {name: row.get(name) for name in (
                'scheduler_mode', 'window_start', 'window_end', 'min_on_minutes',
                'max_on_minutes', 'min_off_minutes', 'max_off_minutes')},
            'energy_control_approved': False,
            'constraints_complete': False,
            'can_issue_energy_commands': False,
            'exclusion_reasons': reasons,
        })
    return {'ok': True, 'schema': 'hc.energy.consumer.inventory.v1',
            'read_only': True, 'complete': True, 'profiles': profiles,
            'summary': {
                'total': len(profiles),
                'measurement_only': sum(p['kind'] == 'measurement_only' for p in profiles),
                'switch_candidates': sum(p['kind'] == 'switch_candidate' for p in profiles),
                'energy_control_approved': 0,
            }}
