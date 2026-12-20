"""Read-only observations for one archived recommendation; no task attribution."""
import math
from energy_consumer_simulation import instant

METRICS=('energy_kwh','energy_calc_kwh')
def valid_number(value):return type(value) in (int,float) and math.isfinite(value) and value>=0
class RecommendationObservation:
    def __init__(self,evidence,clock,power_evidence=None):self.evidence=evidence;self.clock=clock;self.power_evidence=power_evidence
    def __call__(self,entity,plan):
        period=plan['recommended'];start,end=period['start'],period['end'];left,right=instant(start),instant(end);duration=(right-left).total_seconds();now=self.clock()
        if not 0<duration<=21600:raise ValueError('observation_period')
        pending=right>instant(now);channels=[]
        for metric in (*METRICS, 'power_w_integrated_kwh') if self.power_evidence is not None else METRICS:
            evidence={} if pending else self.power_evidence(entity,start,end) if metric=='power_w_integrated_kwh' else self.evidence(entity,start,end,metric_key=metric)
            if evidence.get('reason')=='run_period_not_completed':raise ValueError('observation_clock_mismatch')
            value=evidence.get('known_energy_kwh');covered=evidence.get('covered_seconds',0)
            if not valid_number(covered) or covered>duration or value is not None and not valid_number(value):raise ValueError('observation_invalid_evidence')
            if value is not None and covered==0 or value is None and covered>0:raise ValueError('observation_missing_coverage')
            state='pending' if pending else 'no_data' if value is None else 'complete' if covered==duration else 'partial'
            channels.append(dict(metric_key=metric,basis='device_counter' if metric=='energy_kwh' else 'saved_power_samples' if metric=='power_w_integrated_kwh' else 'hc_power_integration',
                estimated=metric!='energy_kwh',state=state,known_energy_kwh=value,covered_seconds=covered,
                coverage_ratio=covered/duration,rows=evidence.get('rows',0),issues=evidence.get('issues',[]),
                source_metric_key=evidence.get('source_metric_key'),max_gap_seconds=evidence.get('max_gap_seconds'),mapping_basis=evidence.get('mapping_basis'),historical_mapping_verified=False,physical_time_verified=False,causal_savings_verified=False))
        expected=period.get('load_kwh')
        if expected is not None and not valid_number(expected):raise ValueError('observation_invalid_estimate')
        return dict(schema='hc.energy.recommendation.observation.v1',entity_id=entity,generated_at=now,
            recommendation_sha256=plan['recommendation_sha256'],period=dict(start=start,end=end),period_complete=not pending,
            expected_task_energy_kwh=expected,channels=channels,task_execution_verified=False,
            actual_savings_kwh=None,actual_savings_huf=None,can_issue_energy_commands=False,read_only=True)
