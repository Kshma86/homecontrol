"""One fixed-duration consumer, 15-minute candidates, same service obligation."""
import copy
from datetime import timedelta
import math
from zoneinfo import ZoneInfo
from energy_consumer_constraints import validate_draft,_digest
from energy_consumer_simulation import simulate,instant,fingerprint


def window_allows(start,end,policy):
    left,right=policy.get('window_start'),policy.get('window_end')
    if left is None and right is None:return True
    try:
        from datetime import datetime
        a=datetime.strptime(left,'%H:%M').time();b=datetime.strptime(right,'%H:%M').time()
    except (ValueError,TypeError):return False
    if a==b:return True
    cursor=start
    while cursor<end:
        current=cursor.astimezone(ZoneInfo('Europe/Budapest')).time().replace(tzinfo=None)
        if not (a<=current<b if a<b else current>=a or current<b):return False
        cursor=min(cursor+timedelta(minutes=1),end)
    current=(end-timedelta(microseconds=1)).astimezone(ZoneInfo('Europe/Budapest')).time().replace(tzinfo=None)
    return a<=current<b if a<b else current>=a or current<b


def readiness(document,profile,*,reviewed_policy_sha256=None,planning_only=False):
    document=validate_draft(document);missing=[]
    if document['power']['basis']=='unknown':missing.append('power_estimate_required')
    if document['power']['watts'] is not None and document['power']['watts']<=0:missing.append('positive_power_required')
    if planning_only:
        for key in ('required_run_seconds','earliest_start','deadline'):
            if document['timing'][key] is None:missing.append('timing.'+key)
        if (type(profile) is not dict or type(profile.get('entity_id')) is not int
                or profile.get('capability_basis')!='configured_metric_inventory'):
            missing.append('inventory_unavailable')
    else:
        for key,value in document['timing'].items():
            if value is None:missing.append('timing.'+key)
        for key,value in document['control'].items():
            if value is None:missing.append('control.'+key)
        if not document['safety_note']:missing.append('safety_note')
        if not document['comfort_note']:missing.append('comfort_note')
        if type(profile) is not dict:missing.append('inventory_unavailable')
        else:
            if profile.get('kind')!='switch_candidate' or not profile.get('switch_command_supported'):missing.append('not_switchable')
            if profile.get('existing_automation'):missing.append('domain_reservation')
            if reviewed_policy_sha256!=fingerprint(profile.get('existing_policy',{})):missing.append('policy_review_required')
    return dict(ready=not missing,missing=missing,draft_sha256=_digest(document),
                policy_sha256=fingerprint(profile.get('existing_policy',{})) if isinstance(profile,dict) else None,
                energy_control_approved=False)


def scenario(slots,start,end,watts,*,prices=None):
    import_delta=export_lost=coverage=0.;cost=0. if prices else None
    for slot in slots:
        a,b=instant(slot['start']),instant(slot['end']);seconds=max(0,(min(end,b)-max(start,a)).total_seconds())
        if not seconds:continue
        imp,exp=slot['grid_import'],slot['grid_export']
        if imp is None or exp is None:return None
        baseline=(imp['kwh']-exp['kwh'])*(seconds/(b-a).total_seconds())
        addition=watts*seconds/3600000
        import_delta+=max(0,baseline+addition)-max(0,baseline)
        export_lost+=max(0,-baseline)-max(0,-baseline-addition)
        coverage+=seconds
        # A caller may supply validated per-slot gross tariffs. No annual-net
        # marginal price is invented from an incomplete annual period.
        if prices:
            rate=prices.get(slot['start'])
            if type(rate) is not dict or set(rate)!={'import','export'}:cost=None
            elif any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in rate.values()):raise ValueError('invalid_prices')
            elif cost is not None:
                di=max(0,baseline+addition)-max(0,baseline)
                lost=max(0,-baseline)-max(0,-baseline-addition)
                cost+=di*rate['import']+lost*rate['export']
    if abs(coverage-(end-start).total_seconds())>.001:return None
    return dict(additional_import_kwh=import_delta,lost_export_kwh=export_lost,
                load_kwh=watts*(end-start).total_seconds()/3600000,incremental_cost=cost)


def optimize(document,context,forecast,*,now,reviewed_policy_sha256=None,prices=None,planning_only=False):
    document=validate_draft(document);clock=instant(now)
    profile=context.get('profile');observation=context.get('observation')
    ready=readiness(document,profile,reviewed_policy_sha256=reviewed_policy_sha256,planning_only=planning_only)
    base=dict(schema='hc.energy.optimizer.v1',generated_at=clock.isoformat(),readiness=ready,
              draft_sha256=_digest(document),context_sha256=fingerprint(dict(profile=profile) if planning_only else context),
              planning_only=planning_only,execution_eligible=not planning_only,can_create_session=not planning_only,
              device_state_required=not planning_only,existing_switch_policy_applied=not planning_only,
              forecast_sha256=forecast['forecast_sha256'],baseline=None,recommended=None,candidates=[],
              forecast_input_sha256=forecast['input_sha256'],
              estimated=True,can_issue_energy_commands=False,physical_balance_verified=False,
              baseline_basis='historical_net_grid_plus_one_future_run_no_load_disaggregation',
              monetary_savings_verified=False)
    if not ready['ready']:return dict(base,status='insufficient_data',reasons=ready['missing'])
    if forecast['stale'] or instant(forecast['valid_until'])<=clock or instant(forecast['generated_at'])>clock+timedelta(seconds=5):
        return dict(base,status='insufficient_data',reasons=['forecast_stale'])
    run=document['timing']['required_run_seconds']
    if run>21600:return dict(base,status='blocked',reasons=['pilot_run_limit_6h'])
    horizon_start=instant(forecast['slots'][0]['start']);horizon_end=instant(forecast['slots'][-1]['end'])
    start=max(instant(document['timing']['earliest_start']),horizon_start,clock)
    # Round up to an absolute UTC 15-minute boundary, including seconds.
    start=type(start).fromtimestamp(math.ceil(start.timestamp()/900)*900,tz=start.tzinfo)
    stop=min(instant(document['timing']['deadline']),horizon_end)
    policy=profile.get('existing_policy',{});candidate_profile=copy.deepcopy(profile)
    # The exact domain policy is reviewed and its actual local window checked
    # below; the old single-run simulator cannot interpret local-clock windows.
    candidate_profile['existing_policy']=dict(policy,window_start=None,window_end=None)
    while start+timedelta(seconds=run)<=stop and len(base['candidates'])<97:
        end=start+timedelta(seconds=run)
        if planning_only or window_allows(start,end,policy):
            feasibility=(dict(status='feasible') if planning_only else simulate(document,candidate_profile,observation,dict(start_at=start.isoformat(),run_seconds=run),now=now))
            if feasibility['status']=='feasible':
                result=scenario(forecast['slots'],start,end,document['power']['watts'],prices=prices)
                if result:
                    high=scenario(forecast['slots'],start,end,document['power']['watts']+document['power']['uncertainty_w'])
                    base['candidates'].append(dict(start=start.isoformat(),end=end.isoformat(),**result,
                        high_power_additional_import_kwh=high['additional_import_kwh']))
        start+=timedelta(minutes=15)
    if not base['candidates']:return dict(base,status='no_feasible_plan',reasons=['constraints_or_forecast_coverage'])
    baseline=base['candidates'][0]
    monetary=all(row['incremental_cost'] is not None for row in base['candidates'])
    best=min(base['candidates'],key=lambda row:(row['incremental_cost'] if monetary else row['additional_import_kwh'],row['start']))
    objective='configured_gross_incremental_cost' if monetary else 'estimated_additional_grid_import'
    return dict(base,status='ready',baseline=baseline,recommended=best,objective=objective,
                estimated_import_reduction_kwh=baseline['additional_import_kwh']-best['additional_import_kwh'],
                estimated_cost_difference=baseline['incremental_cost']-best['incremental_cost'] if monetary else None,
                recommendation_sha256=fingerprint(dict(draft=base['draft_sha256'],context=base['context_sha256'],
                    forecast=base['forecast_sha256'],baseline=baseline,recommended=best,objective=objective,planning_only=planning_only)),
                reasons=['same_required_run_compared','forecast_is_estimated','actual_savings_not_proven'])
