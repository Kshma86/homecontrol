"""Fresh Nano-owned season evidence; HC desired profile is a separate value."""
import math
import time


def read_nano_season(live, now=None):
    now = time.time() if now is None else now
    result = {'known': False, 'verified': False, 'profile': 'unknown', 'reason': 'missing'}
    topics = live.get('topics') or {}
    item = topics.get('esp_nano_status') or {}
    status = item.get('json') or {}
    if not isinstance(status, dict):
        return result
    season = status.get('season') or {}
    if not isinstance(season, dict):
        return result
    receipt = item.get('timestamp')
    age = season.get('age_sec')
    if not live.get('mqtt_connected') or item.get('retain') is not False:
        return {**result, 'reason': 'offline_or_retained'}
    if not live.get('connection_generation') or item.get('connection_generation') != live['connection_generation']:
        return {**result, 'reason': 'old_connection'}
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (receipt, age)):
        return result
    if age < 0 or now < receipt or now - receipt > 40 or now - receipt + age > 70:
        return {**result, 'reason': 'stale'}
    diag = (topics.get('esp_diag') or {}).get('json') or {}
    if (status.get('state_valid') is not True or status.get('online') is not True or
            status.get('serial_healthy') is not True or status.get('request_protocol') != 3 or
            status.get('request_session_ready') is not True or
            not status.get('nano_boot_id') or not status.get('request_session') or
            status.get('sample_request_session') != status.get('request_session') or
            not status.get('gateway_boot_id') or
            (diag.get('boot_id') and diag['boot_id'] != status['gateway_boot_id'])):
        return {**result, 'reason': 'unconfirmed_epoch'}
    if season.get('known') is not True or season.get('profile') not in ('summer', 'winter'):
        return result
    verified = season.get('persistence_verified') is True and season.get('stored_profile') == season['profile']
    return {**season, 'known': True, 'verified': verified, 'reason': None,
            'age_sec': now - receipt + age, 'nano_boot_id': status['nano_boot_id'],
            'request_session': status['request_session'], 'gateway_boot_id': status['gateway_boot_id']}
