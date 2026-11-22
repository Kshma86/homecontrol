"""S12 wire contract, shared byte-for-byte with ingest. No device control."""
import math
import re


def validate_rain_payload(raw):
    if not isinstance(raw, dict):
        raise ValueError('rain object required')
    def integer(key, low, high):
        v=raw.get(key)
        if type(v) is not int or not low <= v <= high:
            raise ValueError('invalid '+key)
        return v
    def boolean(key):
        v=raw.get(key)
        if type(v) is not bool:
            raise ValueError('invalid '+key)
        return v
    if integer('measurement_protocol',1,1)!=1 or raw.get('counter_scope')!='segment_ram' or raw.get('restart_gap_possible') is not True:
        raise ValueError('unsupported rain protocol')
    for key,size in [('gateway_boot_id',8),('segment_id',16)]:
        if not isinstance(raw.get(key),str) or not re.fullmatch('[0-9a-f]{'+str(size)+'}',raw[key]):
            raise ValueError('invalid '+key)
    integer('sample_id',1,4294967295);integer('uptime_ms',0,9007199254740991)
    integer('sample_age_ms',0,40000);integer('stale_after_ms',40000,40000);integer('gpio',25,25)
    integer('debounce_ms',50,5000);factor=integer('calibration_nm_per_tip',10000,2000000)
    accepted=integer('accepted_count',0,4294967295);total=integer('raw_count',accepted,4294967295)
    if integer('filtered_count',0,4294967295)!=total-accepted:
        raise ValueError('counter inconsistency')
    enabled=boolean('enabled');overflow=boolean('overflow');valid=boolean('valid');boolean('settings_persisted')
    if valid!=(enabled and not overflow) or raw.get('state')!=('disabled' if not enabled else 'counter_overflow' if overflow else 'measuring'):
        raise ValueError('rain validity inconsistency')
    amount=raw.get('amount_mm')
    if valid:
        if type(amount) not in (int,float) or not math.isfinite(amount) or not math.isclose(amount,accepted*factor/1e6,rel_tol=1e-6,abs_tol=1e-6):
            raise ValueError('rain conversion mismatch')
    elif amount is not None:
        raise ValueError('disabled/invalid input is not a zero-rain observation')
    return raw


def validate_rain_config(data):
    if type(data.get('enabled')) is not bool:
        raise ValueError('enabled must be boolean')
    for key,lo,hi in [('debounce_ms',50,5000),('calibration_nm_per_tip',10000,2000000)]:
        if type(data.get(key)) is not int or not lo<=data[key]<=hi:
            raise ValueError('invalid '+key)
    return {k:data[k] for k in ('enabled','debounce_ms','calibration_nm_per_tip')}
