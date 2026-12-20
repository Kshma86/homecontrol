"""S11 Nano protection observations retain their own source age and controller epoch."""
import time
from irrigation_solar import number, received_item
from irrigation_request_confirmation import sample_epoch_reason


def read_nano_protection(live, now=None):
    now = time.time() if now is None else now
    item, status, receipt, trusted = received_item(live, 'esp_nano_status', now, 40)
    value = status.get('protection') or {}
    unknown = {'known': False, 'pump_overheat': None, 'temperature_warning': None,
               'valve_fault_code': None, 'temperature_age_sec': None}
    if (not trusted or status.get('online') is not True or status.get('state_valid') is not True or
            sample_epoch_reason(live, status) is not None or not isinstance(value, dict) or
            value.get('supported') is not True or value.get('known') is not True):
        return unknown
    source = number(value.get('age_sec'))
    age = receipt + source if source is not None and source >= 0 else None
    if (age is None or age > 70 or type(value.get('pump_overheat')) is not bool or
            type(value.get('temperature_warning')) is not int or value['temperature_warning'] not in (0, 1, 2) or
            type(value.get('valve_fault_code')) is not int or value['valve_fault_code'] not in (0, 201, 202, 203, 204, 205, 206) or
            type(value.get('valve_drive')) is not int or not 0 <= value['valve_drive'] <= 3):
        return unknown
    temperature_ms = number(value.get('temperature_age_ms'))
    return {**value, 'known': True, 'age_sec': age,
            'temperature_age_sec': temperature_ms / 1000 + age if temperature_ms is not None and temperature_ms >= 0 else None}
