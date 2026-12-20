"""Energy sample contract v1, independent of Flask, DB, MQTT and live clocks.

This is a candidate model, not wired into production ingest or calculations.
Origin, transport identity and CRC evidence are independent axes.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Optional


class Origin(str, Enum):
    MEASURED = 'measured'
    ESTIMATED = 'estimated'
    SIMULATED = 'simulated'
    UNKNOWN = 'unknown'


class Authentication(str, Enum):
    AUTHENTICATED = 'authenticated'
    UNAUTHENTICATED = 'unauthenticated'
    UNKNOWN = 'unknown'


class DataPath(str, Enum):
    LOCAL = 'local'
    CLOUD = 'cloud'
    UNKNOWN = 'unknown'


class Quality(str, Enum):
    FRESH = 'fresh'
    STALE = 'stale'
    MISSING = 'missing'
    INVALID = 'invalid'
    UNKNOWN_TIME = 'unknown_time'


UNITS = {'power': ('W', 'kW'), 'energy_counter': ('kWh',), 'interval_energy': ('kWh',)}
DIRECTIONS = {'import', 'export', 'generation', 'consumption', 'charge', 'discharge'}
TOPOLOGIES = {'grid_pv_no_storage', 'storage', 'unknown'}


def utc(value, *, optional=False):
    if value is None and optional:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError('An explicit timestamp with timezone is required')
    return value.astimezone(timezone.utc)


def number(value):
    if type(value) not in (int, float, str, Decimal):
        raise ValueError('Expected a finite decimal, not a boolean')
    text = str(value)
    if len(text) > 48:
        raise ValueError('Numeric value too long')
    try:
        result = Decimal(text)
    except InvalidOperation:
        raise ValueError('Invalid numeric value') from None
    if not result.is_finite() or result < 0 or abs(result.adjusted()) > 30:
        raise ValueError('Expected a finite nonnegative measurement')
    return result


@dataclass(frozen=True)
class EnergySample:
    source_id: str
    device_id: str
    adapter_id: str
    measurement_point: str
    topology: str
    configuration_version: str
    metric: str
    kind: str
    direction: str
    unit: str
    value: Optional[Decimal]
    measured_at: Optional[datetime]
    observed_at: Optional[datetime]
    received_at: datetime
    origin: Origin = Origin.UNKNOWN
    authentication: Authentication = Authentication.UNKNOWN
    data_path: DataPath = DataPath.UNKNOWN
    method: str = 'unknown'
    crc_validated: Optional[bool] = None
    retained: bool = False
    replayed: bool = False
    invalid: bool = False
    meter_id: Optional[str] = None
    interval_start: Optional[datetime] = None
    interval_end: Optional[datetime] = None
    principal_id: Optional[str] = None
    channel_id: Optional[str] = None
    origin_evidence: str = 'unknown'
    crc_evidence: str = 'unknown'
    upstream_updated_at: Optional[datetime] = None
    source_timestamp: Optional[str] = None
    schema: str = 'hc.energy.sample.v1'

    def __post_init__(self):
        if self.schema != 'hc.energy.sample.v1':
            raise ValueError('Unsupported energy sample schema')
        for name in ('source_id', 'device_id', 'adapter_id', 'measurement_point',
                     'configuration_version', 'metric', 'method', 'origin_evidence', 'crc_evidence'):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > 160:
                raise ValueError('Missing or invalid ' + name)
        if not isinstance(self.kind, str) or self.kind not in UNITS or self.unit not in UNITS[self.kind]:
            raise ValueError('Invalid measurement unit/kind')
        if self.direction not in DIRECTIONS or self.topology not in TOPOLOGIES:
            raise ValueError('Invalid measurement direction/topology')
        if self.meter_id is not None and (not isinstance(self.meter_id, str) or not self.meter_id.strip() or len(self.meter_id) > 160):
            raise ValueError('Invalid meter identity')
        for name in ('principal_id', 'channel_id', 'source_timestamp'):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 160):
                raise ValueError('Invalid evidence reference: ' + name)
        for flag in ('retained', 'replayed', 'invalid'):
            if type(getattr(self, flag)) is not bool:
                raise ValueError('Invalid boolean: ' + flag)
        if self.crc_validated is not None and type(self.crc_validated) is not bool:
            raise ValueError('Invalid CRC evidence')
        for name, enum in (('origin', Origin), ('authentication', Authentication), ('data_path', DataPath)):
            object.__setattr__(self, name, enum(getattr(self, name)))
        if self.authentication == Authentication.AUTHENTICATED and (self.principal_id is None or self.channel_id is None):
            raise ValueError('Authenticated reception requires principal and channel references')
        if self.authentication != Authentication.AUTHENTICATED and self.principal_id is not None:
            raise ValueError('Unverified reception cannot assert an authenticated principal')
        for name in ('measured_at', 'observed_at', 'received_at', 'interval_start', 'interval_end', 'upstream_updated_at'):
            object.__setattr__(self, name, utc(getattr(self, name), optional=name != 'received_at'))
        if self.kind == 'interval_energy':
            if self.interval_start is None or self.interval_end is None or self.interval_start >= self.interval_end:
                raise ValueError('Interval energy requires a positive explicit UTC period')
        elif self.interval_start is not None or self.interval_end is not None:
            raise ValueError('Interval bounds apply only to interval energy')
        if self.value is not None:
            object.__setattr__(self, 'value', number(self.value))
        # Preserve the existing legacy simulation exclusion. Conflicting claims
        # must never promote this known simulator meter into measured evidence.
        if self.meter_id == 'SIMULATED-METER':
            object.__setattr__(self, 'origin', Origin.SIMULATED)

    def quality(self, *, now, max_age_seconds):
        now = utc(now)
        if type(max_age_seconds) not in (int, float) or not 0 < max_age_seconds < float('inf'):
            raise ValueError('A finite positive freshness limit is required')
        if self.invalid:
            return Quality.INVALID
        if self.value is None:
            return Quality.MISSING
        if self.received_at > now or (self.measured_at and self.measured_at > self.received_at) or (self.interval_end and self.interval_end > self.received_at) or (self.observed_at and self.observed_at > self.received_at) or (self.upstream_updated_at and self.observed_at and self.upstream_updated_at > self.observed_at):
            return Quality.INVALID
        if self.measured_at is None:
            return Quality.UNKNOWN_TIME
        if (now - self.measured_at).total_seconds() > max_age_seconds:
            return Quality.STALE
        return Quality.FRESH

    def observed_age_seconds(self, *, now):
        """HA/adapter observation age is not physical measurement age."""
        return None if self.observed_at is None else (utc(now) - self.observed_at).total_seconds()

    def eligible_measured_input(self, *, now, max_age_seconds):
        """Analytics input gate only; never authorizes any device command."""
        return (self.origin == Origin.MEASURED
                and self.quality(now=now, max_age_seconds=max_age_seconds) == Quality.FRESH
                and not self.retained and not self.replayed and self.crc_validated is not False)

    def as_dict(self):
        result = dict(self.__dict__)
        for name in ('origin', 'authentication', 'data_path'):
            result[name] = result[name].value
        for name in ('measured_at', 'observed_at', 'received_at', 'interval_start', 'interval_end', 'upstream_updated_at'):
            value = result[name]
            result[name] = value.isoformat() if value is not None else None
        result['value'] = str(self.value) if self.value is not None else None
        return result


def continuity_issues(previous, current):
    """Counter edges cannot cross changed identity, provenance, clocks or resets.

    Cadence/coverage limits belong to the consuming calculation; an empty result
    alone never asserts full coverage or a valid physical balance.
    """
    issues = []
    identity = ('source_id', 'device_id', 'adapter_id', 'measurement_point', 'meter_id',
                'configuration_version', 'topology', 'kind', 'metric', 'direction',
                'unit', 'method', 'origin', 'authentication', 'data_path', 'crc_validated',
                'principal_id', 'channel_id', 'origin_evidence', 'crc_evidence')
    if any(getattr(previous, k) != getattr(current, k) for k in identity):
        issues.append('context_changed')
    for sample in (previous, current):
        if sample.origin != Origin.MEASURED or sample.invalid or sample.crc_validated is False or sample.value is None:
            issues.append('unusable_sample')
            break
    if any(s.retained or s.replayed for s in (previous, current)):
        issues.append('retained_or_replayed')
    if previous.measured_at is None or current.measured_at is None:
        issues.append('unknown_measurement_time')
    elif current.measured_at <= previous.measured_at:
        issues.append('duplicate_or_reversed_measurement_time')
    if current.received_at < previous.received_at:
        issues.append('reversed_receipt_time')
    if any(s.measured_at is not None and s.measured_at > s.received_at for s in (previous, current)):
        issues.append('measurement_after_receipt')
    if previous.kind == current.kind == 'energy_counter' and previous.value is not None and current.value is not None and current.value < previous.value:
        issues.append('counter_reset')
    return tuple(issues)
