"""Latest-only, bounded, read-only site power. Existing ledger index serves three/five probes."""
from datetime import datetime, timezone
from decimal import Decimal

from energy_power_balance import SCHEMA, STORAGE_SCHEMA, DIRECTIONS, IDENTITY, power_balance
from energy_sample_contract import EnergySample, utc
from energy_site_contract import SiteConfiguration


def power_input(config, rows, now):
    doc = config.document
    selected = dict(doc['power_channels'])
    storage = doc.get('storage')
    if storage:
        selected.update(storage['power_channels'])
    bindings = {}
    for role, channel in selected.items():
        source = next(s for s in doc['sources'] if s['source_id'] == channel['source_id'])
        bindings[role] = dict(source_id=source['source_id'], device_id=source['device_id'],
            adapter_id='site-'+source['adapter'], measurement_point=source['measurement_point'],
            metric=channel['metric'], direction=DIRECTIONS[role])
    data = dict(schema=STORAGE_SCHEMA if storage else SCHEMA, unit='W', generated_at=utc(now).timestamp(),
        effective_from=utc(doc['effective_from']).timestamp(), boundary_id=doc['boundary_id'],
        configuration_version=doc['revision'], topology=doc['topology'], bindings=bindings,
        channels={role:None for role in selected})
    if storage:
        data['storage_model'] = storage['model']
    seen = set()
    for row in rows:
        role = row.get('role')
        if role not in bindings:
            raise ValueError('Unexpected power probe role')
        if role in seen:
            raise ValueError('Duplicate latest power probe')
        seen.add(role)
        raw = row.get('sample')
        if raw is None:
            continue
        try:
            sample = EnergySample(**raw)
        except (ValueError, TypeError, ArithmeticError, OverflowError):
            continue
        if sample.kind != 'power':
            continue
        channel = {k:getattr(sample, k) for k in IDENTITY}
        channel.update(boundary_id=doc['boundary_id'], configuration_version=sample.configuration_version,
            topology=sample.topology, unit='W',
            value=float(sample.value * (Decimal(1000) if sample.unit == 'kW' else Decimal(1))) if sample.value is not None else None,
            origin=sample.origin.value, retained=sample.retained, replayed=sample.replayed,
            invalid=sample.invalid, crc_validated=sample.crc_validated, meter_id=sample.meter_id)
        for key in ('measured_at', 'received_at', 'observed_at', 'upstream_updated_at'):
            value = getattr(sample, key)
            channel[key] = value.timestamp() if value is not None else None
        data['channels'][role] = channel
    return data


class EnergyPowerService:
    def __init__(self, fetch_all, *, now=None, enabled=False, storage_enabled=False):
        self.fetch_all = fetch_all
        self.now = now or (lambda:datetime.now(timezone.utc))
        self.enabled = enabled
        self.storage_enabled = storage_enabled

    def build(self):
        now = utc(self.now())
        # JS Date.parse preserves milliseconds. Use one millisecond clock for
        # both envelope and numeric contract, including the as-of SQL cutoff.
        now = now.replace(microsecond=now.microsecond//1000*1000)
        result = dict(schema='hc.energy.site.power.v1', ok=True, generated_at=now.isoformat(),
            state='disabled', input=None, balance=power_balance(None))
        if not self.enabled:
            return result
        revisions = self.fetch_all('''select configuration,configuration_sha256 from hc.energy_site_revision
          where effective_from <= %s order by effective_from desc limit 1''', (now,))
        if not revisions:
            result['state'] = 'unconfigured'
            return result
        config = SiteConfiguration.parse(revisions[0]['configuration'])
        if config.digest != revisions[0]['configuration_sha256']:
            raise ValueError('Stored site revision digest mismatch')
        doc = config.document
        if 'power_channels' not in doc:
            result['state'] = 'power_unconfigured'
            return result
        if doc.get('storage'):
            result['storage_configured'] = True
        if doc.get('storage') and not self.storage_enabled:
            result['state'] = 'storage_disabled'
            return result
        selected = dict(doc['power_channels'])
        if doc.get('storage'):
            selected.update(doc['storage']['power_channels'])
        roles = tuple(selected)
        # Only fixed three/five role counts, never user-provided SQL identifiers.
        placeholders = ','.join(['(%s,%s,%s)']*len(roles))
        # One SQL statement/snapshot for all configured latest rows. Never select only
        # good-origin values or match an older common timestamp behind a bad latest.
        rows = self.fetch_all('''with channels(role,source_id,metric) as (values
          '''+placeholders+''')
          select c.role,s.sample from channels c left join lateral (
            select sample from hc.energy_site_sample
            where revision=%s and configuration_sha256=%s and boundary_id=%s
              and source_id=c.source_id and metric=c.metric
              and received_at >= %s and received_at <= %s
            order by received_at desc,sample_id desc limit 1
          ) s on true''',
          (*(v for role in roles for v in (role,selected[role]['source_id'],selected[role]['metric'])),
           doc['revision'],config.digest,doc['boundary_id'],utc(doc['effective_from']),now))
        if len(rows) != len(roles) or {row.get('role') for row in rows} != set(roles):
            raise ValueError('Expected exactly one latest result per configured power role')
        result['input'] = power_input(config,rows,now)
        result['balance'] = power_balance(result['input'])
        result['state'] = 'available' if result['balance']['complete'] else 'insufficient_evidence'
        return result
