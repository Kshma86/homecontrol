"""Fixed historical forecast benchmarks. No production model selection."""
import copy
from datetime import timedelta
import math
from statistics import median, mean
from energy_consumer_simulation import instant, fingerprint
from energy_forecast import project, number
from baseline_backtest import evaluate, statistics, CHANNELS

METHODS=('same_utc_hour_median_v1','same_utc_hour_mean_v1',
         'same_utc_hour_last_v1','same_utc_hour_recency_weighted_v1')


def candidate(history, *, now, method):
    if method not in METHODS:raise ValueError('unknown_candidate_method')
    result=project(history,now=now)
    if method==METHODS[0]:return result
    clock=instant(now);groups={}
    for row in history:
        start,end=instant(row['start']),instant(row['end'])
        if (end>clock or end-start!=timedelta(hours=1) or start.minute or start.second
                or start.microsecond or clock-end>timedelta(days=4)):continue
        for key in CHANNELS:
            entry=row.get(key)
            if (type(entry) is dict and number(entry.get('kwh')) and number(entry.get('coverage'))
                    and .9<=entry['coverage']<=1):
                groups.setdefault((start.hour,key),[]).append((start,entry['kwh']))
    for slot in result['slots']:
        for key in CHANNELS:
            if slot[key] is None:continue
            values=[v for _,v in sorted(groups[(instant(slot['start']).hour,key)])]
            value=(mean(values) if method==METHODS[1] else values[-1] if method==METHODS[2]
                   else math.fsum(v*(i+1) for i,v in enumerate(values))/sum(range(1,len(values)+1)))
            if not number(value):raise ValueError('nonfinite_candidate')
            margin=max(.05,value*.25)
            slot[key].update(kwh=value,low_kwh=max(0,min(values)-margin),high_kwh=max(values)+margin)
    result['method']=method
    result['forecast_sha256']=fingerprint(dict(method=method,input=result['input_sha256'],
        start=result['slots'][0]['start'],slots=result['slots']))
    return result


def compare(dataset):
    # Keep the original fixed matching, timestamp, duplicate, stale and coverage
    # checks. Alternatives get EXACTLY the baseline's matched hours, no selection
    # of favourable days or model-specific omission of difficult observations.
    baseline=evaluate(**dataset)
    forecasts={method:{case['issued_at']:candidate(case['history'],now=case['issued_at'],method=method)
                       for case in dataset['cases']} for method in METHODS}
    results={}
    for method in METHODS:
        channels={}
        for key,channel in baseline['channels'].items():
            pairs=[]
            for matched in channel['pairs']:
                forecast=forecasts[method][matched['issued_at']]
                slot=next(s for s in forecast['slots'] if instant(s['start'])==instant(matched['start']))
                value=slot[key]
                if value is None:raise ValueError('unequal_candidate_coverage')
                pairs.append(dict(matched,predicted_kwh=value['kwh'],low_kwh=value['low_kwh'],high_kwh=value['high_kwh']))
            score=statistics(pairs)
            old=channel['statistics']['mae_kwh']
            score['mae_difference_vs_median_kwh']=(score['mae_kwh']-old if old is not None else None)
            by_window={case['issued_at']:statistics([r for r in pairs if r['issued_at']==case['issued_at']])
                       for case in dataset['cases']}
            # For production/export, night zeros can dominate envelope hit rates.
            # This diagnostic subset is labelled and never replaces overall scores.
            active=[r for r in pairs if max(r['predicted_kwh'],r['observed_kwh'])>.05]
            channels[key]=dict(statistics=score,by_checkpoint=by_window,
                active_hour_diagnostic=statistics(active),active_hour_threshold_kwh=.05,
                matching_basis='exact_baseline_pairs_no_model_specific_exclusions')
        results[method]=channels
    return dict(schema='hc.energy.forecast.comparison.v1',dataset_sha256=baseline['dataset_sha256'],
        methods=list(METHODS),results=results,baseline_exclusions={k:v['exclusions'] for k,v in baseline['channels'].items()},
        evaluation_kind='retrospective_current_model_current_inventory',
        pre_registered_holdout=False,automatic_model_selection=False,
        recommended_production_method=None,prospective_validation_complete=False,
        can_issue_energy_commands=False,production_changed=False)


def record_forecasts(sample, *, recorded_at):
    issued=instant(sample['issued_at']);recorded=instant(recorded_at)
    if not 0<=(recorded-issued).total_seconds()<=60:
        raise ValueError('capture_clock_or_duration')
    baseline=project(sample['history'],now=sample['issued_at'])
    if fingerprint(baseline)!=fingerprint(sample['forecast']):
        raise ValueError('current_forecast_mismatch')
    if any(instant(row['end'])>issued for row in sample['history']):
        raise ValueError('training_lookahead')
    # Exclude any target hour that has started before the immutable file record.
    # Mid-hour captures therefore have 23, never 24, fully prospective slots.
    eligible=[s['start'] for s in baseline['slots'] if instant(s['start'])>=recorded+timedelta(seconds=60)]
    if not eligible:raise ValueError('no_future_target_hours')
    forecasts={m:candidate(sample['history'],now=sample['issued_at'],method=m) for m in METHODS}
    document=dict(schema='hc.energy.forecast.prospective.v1',issued_at=sample['issued_at'],
        recorded_at=recorded_at,eligible_hour_starts=eligible,training=copy.deepcopy(sample['history']),
        forecasts=forecasts,baseline_method=METHODS[0],
        source='isolated_current_provider_comparison',production_model_changed=False,
        actual_live_api_cache_not_claimed=True,automatic_model_selection=False,
        targets_have_not_started_at_recording=True,historical_commit_availability_verified=False,
        can_issue_energy_commands=False,actual_savings_kwh=None)
    document['record_sha256']=fingerprint(document)
    return document


def score_record(record, truth, *, observed_at):
    original=copy.deepcopy(record);sha=original.pop('record_sha256')
    if fingerprint(original)!=sha:raise ValueError('prospective_record_changed')
    sample=dict(history=record['training'],issued_at=record['issued_at'],forecast=record['forecasts'][METHODS[0]])
    if record_forecasts(sample,recorded_at=record['recorded_at'])!=record:
        raise ValueError('prospective_forecast_mismatch')
    # Score only the saved full future target hours, using original issue time.
    from baseline_backtest import hourly_rows
    actual=hourly_rows(truth,limit=96);clock=instant(observed_at)
    if clock<instant(record['recorded_at']):raise ValueError('observation_before_recording')
    eligible=set(record['eligible_hour_starts']);results={}
    for method,forecast in record['forecasts'].items():
        channels={}
        for key in CHANNELS:
            pairs=[];pending=missing=0
            for slot in forecast['slots']:
                if slot['start'] not in eligible:continue
                if instant(slot['end'])>clock:pending+=1;continue
                row=actual.get(instant(slot['start']));entry=row.get(key) if row else None
                if (forecast['stale'] or slot[key] is None or type(entry) is not dict
                    or not number(entry.get('kwh')) or not number(entry.get('coverage'))
                    or not .9<=entry['coverage']<=1):missing+=1;continue
                p=slot[key];pairs.append(dict(predicted_kwh=p['kwh'],observed_kwh=entry['kwh'],
                                            low_kwh=p['low_kwh'],high_kwh=p['high_kwh']))
            channels[key]=dict(statistics=statistics(pairs),pending_hours=pending,
                               excluded_closed_hours=missing,expected_hours=len(eligible))
        results[method]=channels
    return dict(schema='hc.energy.forecast.prospective.score.v1',record_sha256=sha,
        observed_at=observed_at,results=results,production_changed=False,
        can_issue_energy_commands=False,automatic_model_selection=False,
        outcome_collection_complete=all(c['pending_hours']==0 for cs in results.values() for c in cs.values()),
        physical_measurement_accuracy_verified=False)
