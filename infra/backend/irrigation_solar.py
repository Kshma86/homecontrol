"""Independent solar and Nano sample ages; no inferred pump state or solar threshold."""
import math
import time
from irrigation_request_confirmation import sample_epoch_reason

SOLAR_FIELDS = ('battery_voltage', 'charge_current', 'pv_voltage', 'pv_current', 'controller_temp')


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def received_item(live, name, now, max_age):
    item = (live.get('topics') or {}).get(name) or {}
    payload = item.get('json')
    timestamp = number(item.get('timestamp'))
    age = now - timestamp if timestamp is not None else None
    valid = (live.get('mqtt_connected') is True and item.get('retain') is False and
             bool(live.get('connection_generation')) and item.get('connection_generation') == live['connection_generation'] and
             isinstance(payload, dict) and age is not None and 0 <= age <= max_age)
    return item, payload if isinstance(payload, dict) else {}, age, valid


def read_solar(live, now=None):
    now = time.time() if now is None else now
    item, raw, receipt_age, trusted = received_item(live, 'solar', now, 40)
    unknown = {'known': False, 'valid': False, 'state': 'unknown', 'age_sec': None,
               **{key: None for key in SOLAR_FIELDS}, 'auto_policy': 'unknown', 'automatic_pump_permit': None}
    diag = ((live.get('topics') or {}).get('esp_diag') or {}).get('json') or {}
    if (not trusted or type(raw.get('measurement_protocol')) is not int or raw.get('measurement_protocol') != 1 or not raw.get('gateway_boot_id') or
            not isinstance(diag, dict) or diag.get('boot_id') != raw['gateway_boot_id']):
        return unknown
    source_age, limit = number(raw.get('sample_age_sec')), number(raw.get('stale_after_ms'))
    valid_metadata = (type(raw.get('valid')) is bool and raw.get('state') in ('waiting', 'reading', 'valid', 'stale', 'read_error') and
                      type(raw.get('sample_id')) is int and raw['sample_id'] >= 0 and
                      limit is not None and 35000 <= limit <= 7205000)
    if not valid_metadata:
        return unknown
    age = source_age + receipt_age if source_age is not None and source_age >= 0 else None
    valid = (raw['valid'] and raw['sample_id'] > 0 and age is not None and age <= limit / 1000 and
             raw['state'] == 'valid' and all(type(raw.get(k)) in (int, float) and number(raw[k]) is not None for k in SOLAR_FIELDS))
    return {**raw, 'known': True, 'valid': bool(valid), 'state': raw['state'] if valid or not raw['valid'] else 'stale',
            'age_sec': age, 'receipt_age_sec': receipt_age,
            **{key: number(raw[key]) if valid else None for key in SOLAR_FIELDS}}


def read_nano_pump(live, now=None):
    now = time.time() if now is None else now
    status_item, status, status_age, status_trusted = received_item(live, 'esp_nano_status', now, 40)
    online = status_trusted and status.get('state_valid') is True and status.get('online') is True
    streams = []
    for name, key, maximum in (('esp_nano_status', 'last_status_sec_ago', 70), ('pump_metrics', 'last_tele_sec_ago', 25)):
        item, raw, receipt, trusted = received_item(live, name, now, maximum)
        source = number(raw.get(key))
        age = receipt + source if receipt is not None and source is not None and source >= 0 else None
        if online and trusted and raw.get('state_valid') is True and age is not None and age <= maximum and sample_epoch_reason(live, raw) is None:
            streams.append((age, name, raw, item))
    streams.sort(key=lambda s: s[0])
    unknown = {'known': False, 'pump_running': None, 'age_sec': None, 'current_a': None,
               'voltage_12v': None, 'temp_c': None, 'low': None, 'high': None, 'valve': None, 'manual_valve': None,
               'source_received_at_epoch': None, 'sample_timestamp': None, 'current_age_sec': None, 'current_timestamp': None, 'current_received_at_epoch': None, 'current_source': None}
    if not streams:
        return unknown
    def boolean(value):
        return value if type(value) is bool else bool(value) if type(value) is int and value in (0, 1) else None
    output = dict(unknown)
    for key in ('current_a', 'voltage_12v', 'temp_c', 'low', 'high', 'valve', 'manual_valve'):
        candidates = [s for s in streams if key in s[2] and s[2][key] is not None]
        if candidates:
            age, name, raw, item = candidates[0]
            value = raw[key]
            if key == 'current_a':
                output.update(current_age_sec=age, current_timestamp=now-age, current_received_at_epoch=item['timestamp'], current_source=name)
            output[key] = boolean(value) if key in ('low', 'high') else str(value) if key in ('valve', 'manual_valve') else number(value)
    pumps = [s for s in streams if boolean(s[2].get('pump')) is not None]
    if pumps:
        age, name, raw, item = pumps[0]
        output.update(known=True, pump_running=boolean(raw['pump']), age_sec=age, source=name,
                      source_received_at_epoch=item['timestamp'], sample_timestamp=now-age)
    return output
