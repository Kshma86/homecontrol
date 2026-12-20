"""Installation-bound, explicit radiator selectors. No device I/O or DB writes."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import UUID

SCHEMA = 'hc.radiator.binding.v1'
SUPPORTED_MODEL = 'TRV-ZBT'


class BindingError(ValueError):
    pass


def require(condition, code):
    if not condition:
        raise BindingError(code)


def topic_address(topic):
    require(type(topic) is str and re.fullmatch(r'zigbee/0x[0-9a-f]{16}', topic) is not None,
            'radiator_exact_zigbee_topic_required')
    return topic.removeprefix('zigbee/')


def validate(value, *, installation_id, profile_sha256):
    require(type(value) is dict and set(value) == {
        'schema', 'installation_id', 'installation_profile_sha256',
        'thermostat', 'window', 'manual_control_enabled'}, 'radiator_binding_fields')
    require(value['schema'] == SCHEMA, 'radiator_binding_schema')
    try:
        identity = str(UUID(value['installation_id']))
    except (ValueError, TypeError, AttributeError):
        raise BindingError('radiator_installation_identity') from None
    require(identity == value['installation_id'] == installation_id, 'radiator_installation_mismatch')
    require(type(profile_sha256) is str and re.fullmatch('[0-9a-f]{64}', profile_sha256) is not None
            and value['installation_profile_sha256'] == profile_sha256, 'radiator_profile_checksum_mismatch')
    require(type(value['manual_control_enabled']) is bool, 'radiator_manual_opt_in_required')
    for role in ('thermostat', 'window'):
        require(type(value[role]) is dict and set(value[role]) == {'topic_base'}, 'radiator_selector_fields')
        topic_address(value[role]['topic_base'])
    require(value['thermostat']['topic_base'] != value['window']['topic_base'], 'radiator_distinct_devices_required')
    return deepcopy(value)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def read(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'radiator_duplicate_json_key')
            result[key] = value
        return result
    try:
        with Path(path).open('rb') as stream:
            raw = stream.read(16385)
        require(len(raw) <= 16384, 'radiator_binding_too_large')
        return json.loads(raw, object_pairs_hook=unique,
                          parse_constant=lambda _: require(False, 'radiator_nonfinite_json'))
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        raise BindingError('radiator_binding_unreadable_or_invalid_json') from None


@lru_cache(maxsize=1)
def _configured():
    path = os.environ.get('HC_RADIATOR_PROFILE')
    if path is None:
        return None
    from installation_profile import load as load_profile, fingerprint as profile_fingerprint
    profile = load_profile()
    return validate(read(path), installation_id=profile['installation_id'],
                    profile_sha256=profile_fingerprint(profile))


def load():
    """One immutable binding per worker; editing files requires a restart."""
    return deepcopy(_configured())


def thermostat_matches(row, binding):
    return bool(row and row.get('ext_id') == topic_address(binding['thermostat']['topic_base'])
                and row.get('topic_base') == binding['thermostat']['topic_base']
                and row.get('model') == SUPPORTED_MODEL and row.get('platform') == 'zigbee')


def monitor_matches(row, binding):
    return bool(thermostat_matches(row, binding)
                and row.get('window_ext_id') == topic_address(binding['window']['topic_base'])
                and row.get('window_topic_base') == binding['window']['topic_base']
                and row.get('window_platform') == 'zigbee'
                and row.get('thermostat_entity_id') != row.get('window_entity_id')
                and row.get('monitor_only') is True and row.get('target_temperature') == 20)
