"""Nano-owned durable user mode and separately observed automatic authority."""
from irrigation_season import read_nano_season


def read_nano_control(live, now=None):
    # Reuse the common receipt/connection/boot/session freshness checks, with the
    # independent control source age. Never borrow a fresh season timestamp.
    item = (live.get('topics') or {}).get('esp_nano_status') or {}
    status = item.get('json')
    control = status.get('control') if isinstance(status, dict) else None
    unknown = {'known': False, 'verified': False, 'selected_mode': 'unknown', 'owner': 'unknown'}
    if not isinstance(control, dict) or control.get('supported') is not True:
        return {**unknown, 'reason': 'unsupported'}
    wrapped = {**live, 'topics': {**(live.get('topics') or {}), 'esp_nano_status': {
        **item, 'json': {**status, 'season': {**control, 'profile': 'summer', 'stored_profile': 'summer'}}}}}
    evidence = read_nano_season(wrapped, now)
    if (not evidence['known'] or control.get('selected_mode') not in ('auto', 'manual') or
            control.get('stored_mode') not in ('auto', 'manual') or
            control.get('owner') not in ('connecting', 'esp', 'fallback', 'manual') or
            (control['selected_mode'] == 'manual') != (control['owner'] == 'manual')):
        return {**unknown, 'reason': evidence.get('reason') or 'invalid_mode'}
    verified = (control.get('persistence_verified') is True and
                control['stored_mode'] == control['selected_mode'] and
                type(control.get('generation')) is int and control['generation'] > 0)
    return {**control, 'known': True, 'verified': verified, 'age_sec': evidence['age_sec'],
            'nano_boot_id': evidence['nano_boot_id'], 'request_session': evidence['request_session'],
            'gateway_boot_id': evidence['gateway_boot_id']}
