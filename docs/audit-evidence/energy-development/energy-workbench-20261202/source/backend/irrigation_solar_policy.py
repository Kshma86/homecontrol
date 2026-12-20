"""ESP owns solar permission; HC validates settings and observes confirmed readback."""
import re
import struct
import time
from irrigation_solar import received_item

FIELDS = {
    'max_charge_current_ma': (0, 50000), 'min_pv_voltage_mv': (0, 60000),
    'start_battery_voltage_mv': (5000, 30000), 'stop_battery_voltage_mv': (5000, 29999),
    'max_solar_age_s': (5, 3600), 'run_limit_s': (1, 21600),
    'cooldown_s': (1, 21600), 'start_confirm_s': (0, 300),
}
REASONS = {'disabled', 'waiting_nano', 'winter', 'manual_bypass', 'run_limit', 'startup_cooldown',
           'cooldown', 'solar_unavailable_nano_protections', 'battery_low', 'pv_low', 'charge_high',
           'qualifying', 'running', 'ready'}


def validate_settings(data):
    if not isinstance(data, dict) or any(type(data.get(k)) is not bool for k in ('enabled', 'cycle_enabled')):
        raise ValueError('enabled and cycle_enabled must be boolean')
    for key, (minimum, maximum) in FIELDS.items():
        if type(data.get(key)) is not int or not minimum <= data[key] <= maximum:
            raise ValueError('invalid ' + key)
    if data['stop_battery_voltage_mv'] >= data['start_battery_voltage_mv']:
        raise ValueError('battery stop voltage must be below start voltage')
    return {key: data[key] for key in ('enabled', 'cycle_enabled', *FIELDS)}


def settings_crc(data):
    words = [0x53313042, int(data['enabled']), *(data[key] for key in FIELDS), int(data['cycle_enabled'])]
    value = 2166136261
    for byte in struct.pack('<11I', *words):
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return value


def read_solar_policy(live, now=None):
    now = time.time() if now is None else now
    unknown = {'known': False, 'supported': False, 'settings': None, 'permission': None, 'reason': 'unknown'}
    _, raw, receipt, trusted = received_item(live, 'solar', now, 40)
    _, diag, _, diag_trusted = received_item(live, 'esp_diag', now, 40)
    if not trusted or not diag_trusted or not raw.get('gateway_boot_id') or raw['gateway_boot_id'] != diag.get('boot_id'):
        return unknown
    p = raw.get('policy')
    if not isinstance(p, dict) or type(p.get('policy_protocol')) is not int or p['policy_protocol'] != 1:
        return unknown
    try:
        cfg = validate_settings(p.get('settings'))
        if type(p.get('settings_crc')) is not int or p['settings_crc'] != settings_crc(cfg):
            return unknown
        for key in ('settings_persisted', 'permission', 'nano_state_known'):
            if type(p.get(key)) is not bool:
                return unknown
        for key, maximum in [('run_elapsed_s', 9007199254740), ('cooldown_remaining_s', 21600),
                             ('qualify_remaining_s', 300), ('decision_age_ms', 40000),
                             ('effective_max_solar_age_ms', 3600000)]:
            if type(p.get(key)) is not int or not 0 <= p[key] <= maximum:
                return unknown
        if receipt + p['decision_age_ms'] / 1000 > 40 or p.get('reason') not in REASONS:
            return unknown
        if not isinstance(p.get('last_request_id'), str) or not re.fullmatch('[a-zA-Z0-9_-]{0,39}', p['last_request_id']):
            return unknown
        if type(raw.get('automatic_pump_permit')) is not bool or p['permission'] != raw['automatic_pump_permit'] or p['reason'] != raw.get('permission_reason'):
            return unknown
    except (ValueError, TypeError, KeyError, struct.error):
        return unknown
    return {**p, 'settings': cfg, 'known': True, 'supported': True,
            'age_sec': receipt + p['decision_age_ms'] / 1000, 'gateway_boot_id': raw['gateway_boot_id']}
