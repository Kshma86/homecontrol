"""Pure mappings from current HC transport payloads to Energy samples.

No environment, clocks, network or service imports. Bindings and Reception are
receiver-owned inputs; no payload field may establish authenticated identity.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import Optional

from energy_sample_contract import (Authentication, DataPath, EnergySample, Origin,
                                    number, utc, TOPOLOGIES, UNITS, DIRECTIONS)
from p1_contract import decode, normalize_esp


P1_METRICS = (
    ('active_import_energy_total', '1.8.0', 'energy_counter', 'import', 'kWh'),
    ('active_export_energy_total', '2.8.0', 'energy_counter', 'export', 'kWh'),
    ('instantaneous_power_import', '1.7.0', 'power', 'import', 'kW'),
    ('instantaneous_power_export', '2.7.0', 'power', 'export', 'kW'),
)
P1_SPECS = tuple(dict(key=key, obis=obis, unit=unit, numeric=True)
                 for key, obis, kind, direction, unit in P1_METRICS)


def label(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 160:
        raise ValueError('Invalid configured ' + name)
    return value


@dataclass(frozen=True)
class SourceBinding:
    source_id: str
    device_id: str
    adapter_id: str
    expected_topic: str
    measurement_point: str
    configuration_version: str
    topology: str = 'unknown'
    data_path: DataPath = DataPath.UNKNOWN

    def __post_init__(self):
        for name in ('source_id', 'device_id', 'adapter_id', 'expected_topic',
                     'measurement_point', 'configuration_version'):
            label(getattr(self, name), name)
        if self.topology not in TOPOLOGIES:
            raise ValueError('Invalid configured topology')
        object.__setattr__(self, 'data_path', DataPath(self.data_path))


@dataclass(frozen=True)
class Reception:
    """Supplied only by the receiving service after channel verification.

    MQTT username on the subscriber connection proves the subscriber identity,
    not the publisher identity. It must not be promoted to an authenticated
    device principal. That requires independently verified publisher evidence.
    """
    topic: str
    received_at: datetime
    channel_id: str
    authentication: Authentication = Authentication.UNKNOWN
    principal_id: Optional[str] = None
    retained: bool = False
    replayed: bool = False

    def __post_init__(self):
        label(self.topic, 'received topic')
        label(self.channel_id, 'receiver channel')
        object.__setattr__(self, 'received_at', utc(self.received_at))
        object.__setattr__(self, 'authentication', Authentication(self.authentication))
        if self.authentication == Authentication.AUTHENTICATED:
            label(self.principal_id, 'verified publisher principal')
        elif self.principal_id is not None:
            raise ValueError('Unverified reception cannot identify an authenticated publisher')
        if type(self.retained) is not bool or type(self.replayed) is not bool:
            raise ValueError('Invalid receiver delivery flags')


def envelope(binding, reception):
    if not isinstance(binding, SourceBinding) or not isinstance(reception, Reception):
        raise ValueError('Explicit receiver binding and reception required')
    if binding.expected_topic != reception.topic:
        raise ValueError('Topic does not match the configured source')
    return dict(source_id=binding.source_id, device_id=binding.device_id,
                adapter_id=binding.adapter_id, measurement_point=binding.measurement_point,
                configuration_version=binding.configuration_version, topology=binding.topology,
                data_path=binding.data_path, received_at=reception.received_at,
                channel_id=reception.channel_id, authentication=reception.authentication,
                principal_id=reception.principal_id, retained=reception.retained, replayed=reception.replayed)


def timestamp(value):
    """Absent stays unknown; malformed/non-timezone-bearing supplied time is invalid."""
    if value is None:
        return None, False
    try:
        return utc(value), False
    except (ValueError, TypeError, OverflowError):
        return None, True


def meter_timestamp(value):
    """DSMR W/S flags carry the actual UTC offset, including repeated DST hours."""
    if value is None:
        return None, False
    if not isinstance(value, str) or not re.fullmatch(r'\d{12}[WS]', value):
        return None, True
    try:
        # Avoid strptime's implicit 1969/2068 cutoff for a 2000s meter clock.
        year, month, day, hour, minute, second = [int(value[i:i+2]) for i in range(0, 12, 2)]
        offset = timezone(timedelta(hours=1 if value[-1] == 'W' else 2))
        return datetime(2000+year, month, day, hour, minute, second, tzinfo=offset).astimezone(timezone.utc), False
    except ValueError:
        return None, True


def reading(value):
    if value is None or value == '':
        return None, False
    try:
        return number(value), False
    except (ValueError, TypeError, ArithmeticError):
        return None, True


def identity(value):
    return value if isinstance(value, str) and value.strip() and len(value) <= 160 else None


def p1_samples(normalized, common, *, origin, origin_evidence, crc=None,
               crc_evidence='unknown', invalid_envelope=False):
    raw_time = normalized.get('timestamp')
    measured, invalid_time = meter_timestamp(raw_time)
    meter = identity(normalized.get('meter_serial_number'))
    result = []
    for key, obis, kind, direction, unit in P1_METRICS:
        value, invalid_value = reading(normalized.get(key))
        result.append(EnergySample(**common, metric=key, kind=kind, direction=direction,
            unit=unit, value=value, measured_at=measured, observed_at=None,
            source_timestamp=identity(raw_time), meter_id=meter, origin=origin,
            origin_evidence=origin_evidence, crc_validated=crc, crc_evidence=crc_evidence,
            method='meter_register' if kind == 'energy_counter' else 'meter_power',
            invalid=invalid_envelope or invalid_time or invalid_value))
    return tuple(result)


def adapt_esp(raw, *, binding, reception):
    common = envelope(binding, reception)
    payload = decode(raw)
    if payload.get('device_id') != binding.device_id:
        raise ValueError('Reader identity does not match the configured device')
    for name in ('simulated', 'crc_validated'):
        if name in payload and type(payload[name]) is not bool:
            raise ValueError('Invalid reader evidence: ' + name)
    normalized = normalize_esp(payload, P1_SPECS)
    simulated = (payload.get('simulated') is True or payload.get('data_origin') == 'simulation'
                 or payload.get('source') == 'simulator' or normalized.get('meter_serial_number') == 'SIMULATED-METER')
    measured = (payload.get('simulated') is False and payload.get('data_origin') == 'meter'
                and payload.get('crc_validated') is True and payload.get('source') == 'esp32_p1')
    origin = Origin.SIMULATED if simulated else Origin.MEASURED if measured else Origin.UNKNOWN
    # CRC is reader-reported; the receiver has not rechecked the original frame.
    return p1_samples(normalized, common, origin=origin,
        origin_evidence='reader_metadata' if simulated or measured else 'unknown',
        crc=payload.get('crc_validated'),
        crc_evidence='reader_reported' if 'crc_validated' in payload else 'unknown')


def adapt_ada(raw, *, binding, reception):
    common = envelope(binding, reception)
    payload = decode(raw)
    # Current ADA JSON does not carry a receiver-verifiable meter-origin/CRC
    # contract. Ignore claims of authentication, physical origin and CRC.
    simulated = (payload.get('simulated') is True or payload.get('data_origin') == 'simulation'
                 or payload.get('source') == 'simulator' or payload.get('meter_serial_number') == 'SIMULATED-METER')
    return p1_samples(payload, common, origin=Origin.SIMULATED if simulated else Origin.UNKNOWN,
                      origin_evidence='simulation_marker' if simulated else 'legacy_unknown')


@dataclass(frozen=True)
class GrowattMetric:
    key: str
    entity_id: str
    metric: str
    kind: str
    direction: str
    unit: str
    measurement_point: str
    method: str

    def __post_init__(self):
        for name in ('key', 'entity_id', 'metric', 'measurement_point', 'method'):
            label(getattr(self, name), name)
        if self.kind not in ('power', 'energy_counter') or self.unit not in UNITS[self.kind] or self.direction not in DIRECTIONS:
            raise ValueError('Unsupported HA metric contract; no implicit interval or SOC energy')


def adapt_growatt(raw, *, binding, reception, metrics):
    common = envelope(binding, reception)
    payload = decode(raw)
    if payload.get('source') != 'home_assistant' or not isinstance(payload.get('meta'), dict):
        raise ValueError('Expected current HA Growatt snapshot contract')
    metrics = tuple(metrics)
    if not metrics or any(not isinstance(m, GrowattMetric) for m in metrics):
        raise ValueError('Explicit Growatt metric bindings required')
    if len({m.key for m in metrics}) != len(metrics) or len({m.entity_id for m in metrics}) != len(metrics):
        raise ValueError('Duplicate Growatt metric bindings')
    result = []
    snapshot_time, invalid_snapshot_time = timestamp(payload.get('sample_time'))
    for metric in metrics:
        meta = payload['meta'].get(metric.key, {})
        if not isinstance(meta, dict):
            raise ValueError('Invalid HA metric metadata')
        if 'entity_id' in meta and meta['entity_id'] != metric.entity_id:
            raise ValueError('HA entity does not match the configured binding')
        observed, invalid_observation = timestamp(meta.get('observed_at', payload.get('sample_time')))
        updated, invalid_update = timestamp(meta.get('last_updated'))
        value, invalid_value = reading(payload.get(metric.key))
        # A numeric value without corresponding metadata/unit is invalid.
        invalid_unit = value is not None and meta.get('unit') != metric.unit
        conflicting_observation = observed is not None and snapshot_time is not None and observed != snapshot_time
        invalid = (invalid_snapshot_time or invalid_observation or invalid_update or invalid_value
                   or invalid_unit or conflicting_observation or (value is not None and 'entity_id' not in meta))
        sample_common = dict(common, measurement_point=metric.measurement_point)
        result.append(EnergySample(**sample_common, metric=metric.metric, kind=metric.kind,
            direction=metric.direction, unit=metric.unit, value=None if invalid_unit else value, measured_at=None,
            observed_at=observed, upstream_updated_at=updated,
            origin=Origin.UNKNOWN, origin_evidence='ha_state_without_meter_provenance',
            method=metric.method, invalid=bool(invalid)))
    return tuple(result)
