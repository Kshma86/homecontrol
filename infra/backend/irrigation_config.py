"""Nano v3 parameter contract plus independent S09 valve policy."""
import math
import re

NANO_PARAMETERS = {
    'heartbeat_timeout_ms': ('int', 1000, 120000),
    'pump_min_off_ms': ('int', 1000, 300000),
    'pump_start_debounce_ms': ('int', 100, 60000),
    'pump_max_runtime_ms': ('int', 1000, 3600000),
    'sensor_conflict_warn_ms': ('int', 50, 60000),
    'sensor_conflict_fault_ms': ('int', 100, 600000),
    'sensor_conflict_clear_ms': ('int', 50, 60000),
    'current_zero_v': ('float', 0, 5),
    'current_max_valid_a': ('float', 0.1, 100),
    'supply_divider_ratio': ('float', 0.5, 20),
    'supply_offset_v': ('float', -5, 5),
    'supply_min_voltage_v': ('float', 0, 30),
    'valve_max_open_ms': ('int', 1000, 86400000),
    'valve_move_timeout_ms': ('int', 1000, 120000),
    'valve_manual_auto_close': ('int', 0, 1),
    'valve_recovery_mv': ('int', 0, 5000),
    'pump_temp_limit_c': ('int', 10, 110),
    'pump_temp_recovery_c': ('int', 0, 109),
    'pump_temp_trip_ms': ('int', 0, 60000),
    'pump_temp_max_age_ms': ('int', 2000, 60000),
    'pump_temp_interval_ms': ('int', 250, 10000),
    'pump_temp_protection': ('int', 0, 1),
    'valve_current_limit_ma': ('int', 50, 5000),
    'valve_current_trip_ms': ('int', 0, 5000),
    'valve_current_start_ms': ('int', 0, 5000),
    'valve_current_protection': ('int', 0, 1),
}


def validate_nano_value(key, value):
    if key not in NANO_PARAMETERS:
        raise ValueError('unknown Nano parameter')
    if isinstance(value, bool) or value is None:
        raise ValueError('numeric value required')
    value = str(value).strip()
    if not value or len(value) > 15:
        raise ValueError('value must contain 1..15 characters')
    kind, minimum, maximum = NANO_PARAMETERS[key]
    pattern = r'[0-9]+' if kind == 'int' else r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'
    if not re.fullmatch(pattern, value):
        raise ValueError('integer milliseconds required' if kind == 'int' else 'finite decimal value required (decimal point)')
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f'value out of range ({minimum}..{maximum})')
    return value
