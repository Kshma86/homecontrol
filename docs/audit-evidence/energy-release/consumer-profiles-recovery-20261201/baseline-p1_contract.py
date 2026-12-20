"""P1 transport contract shared verbatim with the independent ingest image."""
import json
import re
from decimal import Decimal, InvalidOperation

ADA_TOPIC = 'homecontrol/tele/p1/ada-1/dsmr/00_70_07_E6_36_94'
ESP_PREFIX = 'homecontrol/tele/p1/esp-p1-1/'
ESP_TOPIC = ESP_PREFIX + 'telemetry'
ESP_DIAGNOSTICS = ESP_PREFIX + 'diagnostics'
ESP_AVAILABILITY = 'homecontrol/stat/p1/esp-p1-1/availability'
SOURCES = {'ada-1': {'label': 'ADA P1', 'topic': ADA_TOPIC},
           'esp-p1-1': {'label': 'HC P1 Reader', 'topic': ESP_TOPIC}}
TOPIC_SOURCE = {item['topic']: key for key, item in SOURCES.items()}


# Recording v2 changes only the Reader limiter's explicitly reported unit.
# v1 (ADA and historical Reader rows) keeps the original unspecified unit.
SUPPORTED_RECORDING_VERSIONS = (1, 2)
ESP_RECORDING_VERSION = 2


def esp_fields(fields):
    return [dict(spec, unit='kW', label='Limiter határérték')
            if spec['key'] == 'limiter_threshold' else dict(spec) for spec in fields]


def decode(raw):
    if len(raw) > 128 * 1024:
        raise ValueError('Oversize P1 message')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate P1 key')
            result[key] = value
        return result
    value = json.loads(raw, parse_float=Decimal, object_pairs_hook=unique,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON')))
    if not isinstance(value, dict):
        raise ValueError('Expected P1 object')
    return value


def normalize_esp(payload, fields):
    if payload.get('schema') != 'hc.p1.v1' or payload.get('device_id') != 'esp-p1-1':
        raise ValueError('Unexpected P1 schema/device')
    if 'simulated' in payload and type(payload['simulated']) is not bool:
        raise ValueError('Invalid simulation marker')
    simulated = (payload.get('simulated') is True or payload.get('data_origin') == 'simulation'
                 or payload.get('source') == 'simulator')
    if simulated:
        if not (payload.get('simulated') is True and payload.get('data_origin') == 'simulation'
                and payload.get('source') == 'simulator' and payload.get('crc_validated') is False):
            raise ValueError('Explicit simulation provenance is required')
    elif payload.get('crc_validated') is False:
        raise ValueError('Meter data requires a validated CRC')
    metrics, obis = payload.get('metrics'), payload.get('obis')
    if not isinstance(metrics, dict) or not isinstance(obis, dict):
        raise ValueError('Missing P1 measurements')
    mapping = {'active_import_energy_total': 'energy_import_kwh',
               'active_export_energy_total': 'energy_export_kwh',
               'instantaneous_power_import': 'power_import_kw',
               'instantaneous_power_export': 'power_export_kw',
               **{f'{kind}_phase_l{p}': f'{kind}_l{p}_{unit}'
                  for kind, unit in (('voltage', 'v'), ('current', 'a')) for p in (1, 2, 3)}}
    result = {}
    for spec in esp_fields(fields):
        key, code = spec['key'], spec['obis']
        # The firmware forwards shortened numeric OBIS identifiers.
        code = code.removeprefix('0-0:').removesuffix('.255')
        if not spec['numeric'] or not re.fullmatch(r'\d+\.\d+\.\d+', code):
            continue
        if code in obis:
            raw = obis[code]
            if not isinstance(raw, str) or len(raw) > 160:
                result[key] = {'invalid': True}
                continue
            number, separator, unit = raw.partition('*')
            if unit != spec['unit'] or bool(separator) != bool(spec['unit']):
                result[key] = {'invalid': True}
                continue
            try:
                value = Decimal(number)
                if not value.is_finite() or len(number) > 48:
                    result[key] = {'invalid': True}
                    continue
            except InvalidOperation:
                result[key] = {'invalid': True}
                continue
            result[key] = number  # Keep the meter's original decimal precision.
        elif key in mapping and mapping[key] in metrics:
            value = metrics[mapping[key]]
            if type(value) not in (str, int, float, Decimal):
                result[key] = {'invalid': True}
                continue
            try:
                if not Decimal(str(value)).is_finite() or len(str(value)) > 48:
                    result[key] = {'invalid': True}
                    continue
            except InvalidOperation:
                result[key] = {'invalid': True}
                continue
            result[key] = str(value)
    for key, code in (('timestamp', '1.0.0'), ('meter_serial_number', '96.1.0'),
                      ('cosem_logical_device_name', '42.0.0'), ('current_tariff', '96.14.0'),
                      ('circuit_breaker_status', '96.3.10')):
        value = obis.get(code)
        if key == 'timestamp':
            value = payload.get('meter_time', value)
        if isinstance(value, str) and 0 < len(value) <= 160:
            result[key] = value
    result['client_id'] = payload['device_id']
    return result
