"""Read-only P1/PV contract diagnostics. Never certifies physical/release acceptance."""
from datetime import datetime, timezone

from energy_power_balance import power_balance
from energy_power_service import power_input
from energy_sample_contract import EnergySample, Origin, utc
from energy_site_contract import SiteConfiguration, ROLES

PROFILE = 'grid_pv_no_storage'
KINDS = ('energy_counter', 'power')


def clock(value):
    value = utc(value)
    return value.replace(microsecond=value.microsecond//1000*1000)


def empty_report(now, *, enabled=False, power_enabled=False, aggregation_enabled=False):
    return dict(schema='hc.energy.readiness.v1',ok=True,profile=PROFILE,generated_at=clock(now).isoformat(),
        state='disabled',configuration=None,features=dict(recording=bool(enabled),power=bool(power_enabled),aggregation=bool(aggregation_enabled)),
        streams=[],summary=dict(counter_inputs_eligible=False,power_inputs_eligible=False,
            common_physical_time=False,power_balance_eligible=False,power_balance_reason='unconfigured_binding',power_api_enabled=bool(power_enabled),
            historical_coverage_checked=False,physical_acceptance_verified=False,release_verified=False))


def selections(config):
    doc=config.document
    return {(role,kind):binding for kind,section in [('energy_counter','channels'),('power','power_channels')]
            for role,binding in doc.get(section,{}).items()}


def inspect_stream(config, role, kind, raw, now):
    doc=config.document;binding=selections(config).get((role,kind))
    result=dict(role=role,kind=kind,configured=binding is not None,present=raw is not None,
        binding=None,input_eligible=False,blockers=[],evidence=None)
    if binding is None:
        result['blockers']=['unconfigured_binding'];return result
    source=next(s for s in doc['sources'] if s['source_id']==binding['source_id'])
    result['binding']={k:source[k] for k in ('source_id','device_id','measurement_point')}
    result['binding']['metric']=binding['metric']
    if raw is None:
        result['blockers']=['missing_sample'];return result
    try:
        sample=EnergySample(**raw)
    except (ValueError,TypeError,ArithmeticError,OverflowError):
        result['blockers']=['invalid_sample'];return result
    max_age=40 if kind=='power' else 60 if source['adapter'] in ('esp','ada') else 7200
    age=(now-sample.measured_at).total_seconds() if sample.measured_at is not None else None
    receipt_age=(now-sample.received_at).total_seconds()
    result['evidence']=dict(origin=sample.origin.value,authentication=sample.authentication.value,
        crc_validated=sample.crc_validated,retained=sample.retained,replayed=sample.replayed,invalid=sample.invalid,
        measured_at=sample.measured_at.isoformat() if sample.measured_at else None,
        received_at=sample.received_at.isoformat(),physical_age_seconds=age,receipt_age_seconds=receipt_age,
        max_age_seconds=max_age)
    issues=result['blockers']
    if (sample.source_id != source['source_id'] or sample.device_id != source['device_id']
        or sample.adapter_id != 'site-'+source['adapter'] or sample.measurement_point != source['measurement_point']
        or sample.metric != binding['metric'] or sample.kind != kind or sample.direction != ROLES[role]
        or sample.configuration_version != doc['revision'] or sample.topology != doc['topology']
        or sample.unit not in (('kWh',) if kind=='energy_counter' else ('W','kW'))):
        issues.append('context_mismatch')
    if sample.origin != Origin.MEASURED:issues.append('unverified_origin')
    if sample.measured_at is None:issues.append('physical_time_unverified')
    elif sample.measured_at < utc(doc['effective_from']):issues.append('before_revision')
    elif age > max_age:issues.append('stale_input')
    if (sample.received_at < utc(doc['effective_from']) or sample.received_at > now
        or (sample.measured_at and sample.measured_at > sample.received_at)
        or (sample.observed_at and sample.observed_at > sample.received_at)
        or (sample.upstream_updated_at and sample.upstream_updated_at > (sample.observed_at or sample.received_at))):
        issues.append('invalid_time')
    if sample.value is None:issues.append('missing_value')
    if sample.invalid:issues.append('invalid_measurement')
    if sample.retained:issues.append('retained_input')
    if sample.replayed:issues.append('replayed_input')
    if sample.crc_validated is False:issues.append('crc_failed')
    # Publisher authentication remains independent; no subscriber identity promotion.
    result['input_eligible']=not issues
    return result


def inspect_readiness(config, rows, now, *, power_enabled=False, aggregation_enabled=False):
    now=clock(now);doc=config.document
    result=empty_report(now,enabled=True,power_enabled=power_enabled,aggregation_enabled=aggregation_enabled)
    result['configuration']={k:doc[k] for k in ('revision','boundary_id','topology','effective_from')}
    if doc['topology'] != PROFILE:
        result['state']='unsupported_profile';return result
    expected=selections(config);latest={}
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Invalid diagnostic probe row')
        key=(row.get('role'),row.get('kind'))
        if key not in expected or key in latest:raise ValueError('Unexpected or duplicate diagnostic probe')
        latest[key]=row.get('sample')
    if set(latest)!=set(expected):raise ValueError('Missing diagnostic probe result')
    result['streams']=[inspect_stream(config,role,kind,latest.get((role,kind)),now) for kind in KINDS for role in ROLES]
    eligible=lambda kind:all(s['input_eligible'] for s in result['streams'] if s['kind']==kind)
    result['summary']['counter_inputs_eligible']=eligible('energy_counter')
    result['summary']['power_inputs_eligible']=eligible('power')
    if 'power_channels' in doc:
        data=power_input(config,[dict(role=role,sample=latest[(role,'power')]) for role in ROLES],now)
        balance=power_balance(data)
        for stream in result['streams']:
            if stream['kind']=='power':
                reason=balance['channel_reasons'].get(stream['role'])
                if reason and stream['input_eligible']:stream['blockers'].append(reason)
                stream['input_eligible']=not stream['blockers']
        result['summary']['power_inputs_eligible']=eligible('power')
        result['summary']['common_physical_time']=eligible('power') and len({data['channels'][r]['measured_at'] for r in ROLES})==1
        result['summary']['power_balance_eligible']=balance['complete']
        result['summary']['power_balance_reason']=balance['house_reason']
    result['state']='inspected'
    return result


class EnergyReadinessService:
    def __init__(self,fetch_all,*,now=None,enabled=False,power_enabled=False,aggregation_enabled=False):
        self.fetch_all=fetch_all;self.now=now or (lambda:datetime.now(timezone.utc))
        self.enabled=enabled;self.power_enabled=power_enabled;self.aggregation_enabled=aggregation_enabled

    def build(self):
        now=clock(self.now())
        result=empty_report(now,enabled=self.enabled,power_enabled=self.power_enabled,aggregation_enabled=self.aggregation_enabled)
        if not self.enabled:return result
        revisions=self.fetch_all('''select configuration,configuration_sha256 from hc.energy_site_revision
          where effective_from <= %s order by effective_from desc limit 1''',(now,))
        if not revisions:result['state']='unconfigured';return result
        config=SiteConfiguration.parse(revisions[0]['configuration'])
        if config.digest!=revisions[0]['configuration_sha256']:raise ValueError('Stored site revision digest mismatch')
        doc=config.document
        if doc['topology']!=PROFILE:return inspect_readiness(config,[],now,power_enabled=self.power_enabled,aggregation_enabled=self.aggregation_enabled)
        selected=selections(config);placeholders=','.join(['(%s,%s,%s,%s)']*len(selected))
        rows=self.fetch_all('''with channels(role,kind,source_id,metric) as (values '''+placeholders+''')
          select c.role,c.kind,s.sample from channels c left join lateral (
            select sample from hc.energy_site_sample where revision=%s and configuration_sha256=%s and boundary_id=%s
              and source_id=c.source_id and metric=c.metric and received_at >= %s and received_at <= %s
            order by received_at desc,sample_id desc limit 1
          ) s on true''',(*(v for (role,kind),binding in selected.items() for v in (role,kind,binding['source_id'],binding['metric'])),
                         doc['revision'],config.digest,doc['boundary_id'],utc(doc['effective_from']),now))
        return inspect_readiness(config,rows,now,power_enabled=self.power_enabled,aggregation_enabled=self.aggregation_enabled)
