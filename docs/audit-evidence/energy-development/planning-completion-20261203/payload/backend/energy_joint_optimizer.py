"""Exactly two hypothetical additional loads, jointly scored; never executes."""
import math
from datetime import timedelta
from itertools import product
from energy_consumer_simulation import instant,fingerprint
from energy_forecast import number
from energy_optimizer import optimize

MAX_PAIRS=9216


def compiled_slots(forecast):
    slots=forecast.get('slots')
    if type(slots) is not list or len(slots)!=24:raise ValueError('joint_forecast_slots')
    result=[]
    for row in slots:
        a,b=instant(row['start']),instant(row['end'])
        if b-a!=timedelta(hours=1) or result and result[-1][1]!=a:
            raise ValueError('joint_forecast_period')
        values=[row.get(key) for key in ('grid_import','grid_export')]
        for value in values:
            if value is not None and (type(value) is not dict or not number(value.get('kwh'))):
                raise ValueError('joint_forecast_energy')
        net=(values[0]['kwh']-values[1]['kwh'])/3600 if all(v is not None for v in values) else None
        result.append((a,b,net))
    return result


def score(slots,runs):
    added=lost=load=high_import=0.;peak=high_peak=0.
    for a,b,net_rate in slots:
        overlaps=[r for r in runs if r['left']<b and r['right']>a]
        if not overlaps:continue
        if net_rate is None:return None
        cuts=sorted({a,b,*(max(a,r['left']) for r in overlaps),*(min(b,r['right']) for r in overlaps)})
        for left,right in zip(cuts,cuts[1:]):
            active=[r for r in overlaps if r['left']<=left and r['right']>=right]
            if not active:continue
            seconds=(right-left).total_seconds()
            watts=math.fsum(r['watts'] for r in active)
            high=math.fsum(r['watts']+r['uncertainty_w'] for r in active)
            net=net_rate*seconds;energy=watts*seconds/3600000
            # Aggregate BOTH additions before rectifying net import/export.
            # The same exported kWh cannot be allocated independently twice.
            added+=max(0,net+energy)-max(0,net)
            lost+=max(0,-net)-max(0,-net-energy)
            high_import+=max(0,net+high*seconds/3600000)-max(0,net)
            load+=energy;peak=max(peak,watts);high_peak=max(high_peak,high)
    return dict(additional_import_kwh=added,lost_export_kwh=lost,load_kwh=load,
                high_power_additional_import_kwh=high_import,
                peak_additional_w=peak,high_power_peak_additional_w=high_peak)


def joint_optimize(consumers,forecast,*,now,pricing=None,tariff_ref=None):
    if type(consumers) is not list or len(consumers)!=2:raise ValueError('joint_requires_two_consumers')
    ids=[c['entity_id'] for c in consumers]
    if any(type(i) is not int or i<=0 for i in ids) or len(set(ids))!=2:
        raise ValueError('joint_consumer_identity')
    consumers=sorted(consumers,key=lambda c:c['entity_id'])
    slots=compiled_slots(forecast)
    base=dict(schema='hc.energy.joint.optimizer.v1',generated_at=instant(now).isoformat(),
        entity_ids=sorted(ids),forecast_sha256=forecast['forecast_sha256'],
        planning_only=True,can_create_session=False,can_issue_energy_commands=False,
        execution_eligible=False,physical_balance_verified=False,estimated=True,
        baseline_basis='historical_net_grid_plus_two_future_runs_no_load_disaggregation',
        device_state_required=False,existing_switch_policy_applied=False,
        objective='estimated_joint_additional_grid_import',
        search='exhaustive_two_consumers_utc_15minute_starts',max_candidate_pairs=MAX_PAIRS,
        baseline=None,recommended=None,consumers=[],scenarios_checked=0,
        actual_savings_kwh=None,actual_savings_huf=None,estimated_cost_difference=None)
    if pricing is not None:
        base.update(objective='estimated_joint_variable_energy_cost',tariff_ref=tariff_ref)
    alternatives=[]
    for item in consumers:
        ctx=item['context']
        if ctx.get('profile',{}).get('entity_id')!=item['entity_id']:
            raise ValueError('joint_context_identity')
        plan=optimize(item['document'],ctx,forecast,now=now,planning_only=True)
        base['consumers'].append(dict(entity_id=item['entity_id'],revision=item['revision'],
            name=ctx['profile'].get('name') or str(item['entity_id']),
            draft_sha256=plan['draft_sha256'],context_sha256=plan['context_sha256'],
            status=plan['status'],reasons=plan.get('reasons',[]),
            candidate_count=len(plan['candidates'])))
        if plan['status']!='ready':continue
        power=item['document']['power']
        alternatives.append([dict(entity_id=item['entity_id'],start=r['start'],end=r['end'],
            left=instant(r['start']),right=instant(r['end']),watts=power['watts'],
            uncertainty_w=power['uncertainty_w']) for r in plan['candidates']])
    if len(alternatives)!=2:
        return dict(base,status='insufficient_data',reasons=['joint_consumer_not_ready'])
    pairs=len(alternatives[0])*len(alternatives[1])
    if pairs>MAX_PAIRS:raise ValueError('joint_candidate_limit')
    best=None;baseline=None;checked=0
    for runs in product(*alternatives):
        result=score(slots,runs)
        if result is None:continue
        checked+=1
        row=dict(result,runs=[dict(entity_id=r['entity_id'],start=r['start'],end=r['end'],
            watts=r['watts'],uncertainty_w=r['uncertainty_w']) for r in runs])
        price=pricing(runs) if pricing is not None else None
        if price is not None:row.update({k:v for k,v in price.items() if k!='rank'})
        key=(price['rank'] if price is not None else result['additional_import_kwh'],*(r['left'] for r in runs))
        if baseline is None:baseline=row
        if best is None or key<best[0]:best=(key,row)
    if best is None:return dict(base,status='no_feasible_plan',reasons=['constraints_or_forecast_coverage'])
    recommendation=best[1]
    sha=fingerprint(dict(consumers=base['consumers'],forecast=base['forecast_sha256'],
        baseline=baseline,recommended=recommendation,planning_only=True,objective=base['objective'],**({'tariff_ref':tariff_ref} if pricing is not None else {})))
    return dict(base,status='ready',baseline=baseline,recommended=recommendation,
        estimated_import_reduction_kwh=baseline['additional_import_kwh']-recommendation['additional_import_kwh'],
        scenarios_checked=checked,recommendation_sha256=sha,
        cost_difference=(str(__import__('decimal').Decimal(baseline['incremental_cost'])-__import__('decimal').Decimal(recommendation['incremental_cost'])) if pricing is not None and baseline['incremental_cost'] is not None else '0' if pricing is not None and tariff_ref['settlement_mode']=='net_period' else None),
        reasons=['same_two_required_runs_compared','shared_export_counted_once',
                 'forecast_is_estimated','actual_savings_not_proven'])
