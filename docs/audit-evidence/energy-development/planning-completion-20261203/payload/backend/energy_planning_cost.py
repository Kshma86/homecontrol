"""Pinned configured marginal prices, never a supplier bill or legal tariff advice."""
from decimal import Decimal
from energy_tariff_model import validate_tariff
from energy_consumer_simulation import instant,fingerprint
from energy_joint_optimizer import compiled_slots,score


def priced_score(forecast,runs,tariff,*,prepared=None):
    """Split BOTH rate and load boundaries; include foregone export revenue."""
    tariff=validate_tariff(tariff) if prepared is None else tariff
    slots=compiled_slots(forecast) if prepared is None else prepared[0]
    rates=[(instant(r['start']),instant(r['end']),r) for r in tariff['rates']] if prepared is None else prepared[1]
    if tariff['settlement_mode']=='net_period':
        if len(tariff['rates'])!=1:raise ValueError('net_multiple_rates_unsupported')
        rate=tariff['rates'][0]
        if any(rate[k] is None for k in ('import_per_kwh','export_per_kwh')):raise ValueError('planning_prices_missing')
        if instant(rate['start'])>min(r['left'] for r in runs) or instant(rate['end'])<max(r['right'] for r in runs):raise ValueError('planning_tariff_coverage')
        # Equal task energy in one net settlement period: timing cannot change
        # net billed kWh. Annual residual is unknown, so no absolute cost claim.
        return dict(rank=Decimal(0),incremental_cost=None,high_power_incremental_cost=None,
                    reason='equal_energy_net_period_timing_invariant')
    nominal=Decimal(0);high=Decimal(0)
    for a,b,net in slots:
        overlaps=[r for r in runs if r['left']<b and r['right']>a]
        if not overlaps:continue
        cuts={a,b,*(max(a,r['left']) for r in overlaps),*(min(b,r['right']) for r in overlaps)}
        for begin,finish,rate in rates:
            for t in (begin,finish):
                if a<t<b:cuts.add(t)
        cuts=sorted(cuts)
        for left,right in zip(cuts,cuts[1:]):
            active=[r for r in overlaps if r['left']<=left and r['right']>=right]
            if not active:continue
            covering=[rate for begin,finish,rate in rates if begin<=left and finish>=right]
            if len(covering)!=1 or net is None:raise ValueError('planning_tariff_coverage')
            rate=covering[0]
            if any(rate[k] is None for k in ('import_per_kwh','export_per_kwh')):raise ValueError('planning_prices_missing')
            energy=score([(left,right,net)],active)
            buy,sell=Decimal(rate['import_per_kwh']),Decimal(rate['export_per_kwh'])
            nominal+=Decimal(str(energy['additional_import_kwh']))*buy+Decimal(str(energy['lost_export_kwh']))*sell
            # Re-score the same active runs at high power, including export.
            elevated=[dict(r,watts=r['watts']+r['uncertainty_w'],uncertainty_w=0) for r in active]
            impact=score([(left,right,net)],elevated)
            high+=Decimal(str(impact['additional_import_kwh']))*buy+Decimal(str(impact['lost_export_kwh']))*sell
    return dict(rank=nominal,incremental_cost=format(nominal,'f'),high_power_incremental_cost=format(high,'f'),reason='configured_variable_energy_cost_only')


def cost_optimize(consumers,forecast,*,now,tariff_record=None):
    from energy_joint_optimizer import joint_optimize
    if tariff_record is None:return joint_optimize(consumers,forecast,now=now)
    tariff=validate_tariff(tariff_record['document'])
    if fingerprint(tariff)!=tariff_record['document_sha256']:raise ValueError('planning_tariff_integrity')
    if len(tariff['rates'])>96:raise ValueError('planning_tariff_rate_limit')
    prepared=(compiled_slots(forecast),[(instant(r['start']),instant(r['end']),r) for r in tariff['rates']])
    return joint_optimize(consumers,forecast,now=now,pricing=lambda runs:priced_score(forecast,runs,tariff,prepared=prepared),
        tariff_ref=dict(contract_id=tariff['contract_id'],revision=tariff['revision'],document_sha256=tariff_record['document_sha256'],currency=tariff['currency'],settlement_mode=tariff['settlement_mode']))
