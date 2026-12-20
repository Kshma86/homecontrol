"""Strict W-only instantaneous balance. No receipt/HA time substitution or skew guess."""
import math

SCHEMA = 'hc.energy.power.input.v1'
STORAGE_SCHEMA = 'hc.energy.power.input.v2'
STORAGE_ROLES = ('battery_charge','battery_discharge')
MAX_AGE_SECONDS = 40
ROLES = ('production', 'grid_import', 'grid_export')
DIRECTIONS = dict(production='generation', grid_import='import', grid_export='export', battery_charge='charge', battery_discharge='discharge')
IDENTITY = ('source_id', 'device_id', 'adapter_id', 'measurement_point', 'metric', 'direction')


def finite(value, *, maximum=1e30):
    return type(value) in (int, float) and 0 <= value <= maximum and math.isfinite(value)


def timestamp(value):
    return finite(value, maximum=1e11) and value > 0


def identifier(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= 160 and value not in ('unknown', 'unconfigured')


def power_balance(data, *, elapsed_seconds=0):
    result = dict(schema='hc.energy.power.balance.v1', production_w=None, grid_import_w=None,
        grid_export_w=None, house_w=None, grid_balance_w=None, measured_at=None, grid_measured_at=None,
        house_reason='invalid_contract', grid_reason='invalid_contract', channel_reasons={}, complete=False)
    storage = isinstance(data,dict) and data.get('schema') == STORAGE_SCHEMA
    roles = ROLES + STORAGE_ROLES if storage else ROLES
    if storage:
        result.update(schema='hc.energy.power.balance.v2',storage_model='ac_separate_converter',
            battery_charge_w=None,battery_discharge_w=None,storage_net_w=None,storage_measured_at=None,
            storage_reason='invalid_contract',storage_state=None)
    if (not isinstance(data, dict) or data.get('schema') != (STORAGE_SCHEMA if storage else SCHEMA) or data.get('unit') != 'W'
        or not timestamp(data.get('generated_at')) or not timestamp(data.get('effective_from'))
        or data['effective_from'] > data['generated_at'] or not finite(elapsed_seconds, maximum=1e11)
        or not all(identifier(data.get(k)) for k in ('boundary_id', 'configuration_version'))
        or data.get('topology') not in ('grid_pv_no_storage', 'storage', 'unknown')
        or not isinstance(data.get('bindings'), dict) or set(data['bindings']) != set(roles)
        or not isinstance(data.get('channels'), dict) or set(data['channels']) != set(roles)):
        return result
    if storage and (data['topology'] != 'storage' or data.get('storage_model') != 'ac_separate_converter'):
        return result
    bindings = data['bindings']
    for role, binding in bindings.items():
        if (not isinstance(binding, dict) or set(binding) != set(IDENTITY)
            or not all(identifier(binding.get(k)) for k in IDENTITY)
            or binding['direction'] != DIRECTIONS[role]):
            return result
    grid_identity = ('source_id', 'device_id', 'adapter_id', 'measurement_point')
    if (any(bindings['grid_import'][k] != bindings['grid_export'][k] for k in grid_identity)
        or bindings['production']['source_id'] == bindings['grid_import']['source_id']
        or bindings['production']['measurement_point'] == bindings['grid_import']['measurement_point']):
        return result
    if storage:
        battery = bindings['battery_charge']
        if (any(battery[k] != bindings['battery_discharge'][k] for k in grid_identity)
            or any(battery[k] == bindings[role][k] for role in ('production','grid_import')
                   for k in ('source_id','device_id','measurement_point'))):
            return result
    current = data['generated_at'] + elapsed_seconds

    def channel_reason(role):
        channel = data['channels'][role]
        if not isinstance(channel, dict):
            return 'missing_input'
        if (any(channel.get(k) != bindings[role][k] for k in IDENTITY)
            or any(channel.get(k) != data[k] for k in ('boundary_id', 'configuration_version', 'topology'))):
            return 'context_mismatch'
        required = ('value','unit','origin','retained','replayed','invalid','crc_validated','meter_id','measured_at','received_at','observed_at','upstream_updated_at')
        if not all(k in channel for k in required):
            return 'invalid_measurement'
        if channel['meter_id'] is not None and not identifier(channel['meter_id']):
            return 'invalid_measurement'
        if channel.get('unit') != 'W' or not finite(channel.get('value')):
            return 'invalid_measurement'
        if (any(channel.get(k) is not False for k in ('retained', 'replayed', 'invalid'))
            or channel.get('crc_validated') not in (True, False, None)
            or (channel.get('crc_validated') is not None and type(channel['crc_validated']) is not bool)
            or channel.get('crc_validated') is False or channel.get('meter_id') == 'SIMULATED-METER'):
            return 'invalid_measurement'
        if channel.get('origin') != 'measured':
            return 'unverified_origin'
        measured, received = channel.get('measured_at'), channel.get('received_at')
        if measured is None:
            return 'physical_time_unverified'
        if (not timestamp(measured) or not timestamp(received)
            or not data['effective_from'] <= measured <= received <= data['generated_at']):
            return 'invalid_time'
        for key in ('observed_at', 'upstream_updated_at'):
            value = channel.get(key)
            if value is not None and (not timestamp(value) or value > received):
                return 'invalid_time'
        if (channel.get('observed_at') is not None and channel.get('upstream_updated_at') is not None
            and channel['upstream_updated_at'] > channel['observed_at']):
            return 'invalid_time'
        return 'stale_input' if current - measured > MAX_AGE_SECONDS else None

    result['channel_reasons'] = {role:channel_reason(role) for role in roles}
    for role in roles:
        if result['channel_reasons'][role] is None:
            result[role+'_w'] = data['channels'][role]['value']

    def common_reason(roles):
        for role in roles:
            if result['channel_reasons'][role] is not None:
                return result['channel_reasons'][role]
        channels = [data['channels'][role] for role in roles]
        if len({c['measured_at'] for c in channels}) != 1:
            return 'physical_time_mismatch'
        # Import/export must be the same actual meter, not merely source labels.
        for pair in (('grid_import','grid_export'),('battery_charge','battery_discharge')):
            if all(role in roles for role in pair) and data['channels'][pair[0]].get('meter_id') != data['channels'][pair[1]].get('meter_id'):
                return 'context_mismatch'
        return None

    result['grid_reason'] = common_reason(('grid_import', 'grid_export'))
    if result['grid_reason'] is None:
        result['grid_balance_w'] = result['grid_export_w'] - result['grid_import_w']
        result['grid_measured_at'] = data['channels']['grid_import']['measured_at']
    if storage:
        result['storage_reason'] = common_reason(STORAGE_ROLES)
        if result['storage_reason'] is None:
            charge,discharge = result['battery_charge_w'],result['battery_discharge_w']
            if charge > 0 and discharge > 0:
                result['storage_reason'] = 'storage_direction_conflict'
            else:
                result.update(storage_net_w=discharge-charge,
                    storage_measured_at=data['channels']['battery_charge']['measured_at'],
                    storage_state='charging' if charge > 0 else 'discharging' if discharge > 0 else 'idle')
    result['house_reason'] = common_reason(roles)
    if result['house_reason'] is None and storage:
        result['house_reason'] = result['storage_reason']
    if result['house_reason'] is None:
        if data['topology'] != 'grid_pv_no_storage' and not storage:
            result['house_reason'] = 'storage_unsupported' if data['topology'] == 'storage' else 'unknown_topology'
        else:
            house = result['production_w'] + result['grid_import_w'] - result['grid_export_w']
            if storage:
                house += result['storage_net_w']
            if house < 0:
                result['house_reason'] = 'contradictory_balance'
            else:
                result.update(house_w=house, measured_at=data['channels']['production']['measured_at'], complete=True)
    return result
