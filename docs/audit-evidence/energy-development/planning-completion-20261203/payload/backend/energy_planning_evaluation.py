"""Observed baseline and suggested periods, explicitly not counterfactual savings."""
from energy_consumer_simulation import instant


def evaluate(document,observation):
    result=document['simulation'];consumers=[]
    baseline={r['entity_id']:r for r in result['baseline']['runs']}
    for run in result['recommended']['runs']:
        entity=run['entity_id'];first=baseline[entity]
        def report(period):
            seconds=(instant(period['end'])-instant(period['start'])).total_seconds()
            return observation(entity,dict(recommended=dict(period,load_kwh=period['watts']*seconds/3600000),recommendation_sha256=result['recommendation_sha256']))
        actual=report(run)
        same=first['start']==run['start'] and first['end']==run['end']
        comparison=actual if same else report(first)
        differences=[]
        for observed,reference in zip(actual['channels'],comparison['channels']):
            if observed['metric_key']!=reference['metric_key']:raise ValueError('joint_observation_channel_mismatch')
            full=observed['state']=='complete' and reference['state']=='complete'
            differences.append(dict(metric_key=observed['metric_key'],comparable_coverage=full,
                observed_period_difference_kwh=(observed['known_energy_kwh']-reference['known_energy_kwh']) if full else None,
                reason='same_observed_period' if same else 'different_observed_periods_not_counterfactual',causal_savings_verified=False))
        consumers.append(dict(entity_id=entity,recommended=actual,first_start_period=comparison,same_period=same,comparisons=differences))
    return dict(schema='hc.energy.joint.evaluation.v1',consumers=consumers,
        baseline_basis='observed_first_feasible_period_not_a_counterfactual',
        task_execution_verified=False,actual_savings_kwh=None,actual_savings_huf=None,
        no_cross_channel_sum=True,read_only=True,can_issue_energy_commands=False)
