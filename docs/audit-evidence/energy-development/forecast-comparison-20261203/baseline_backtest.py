"""Offline walk-forward evaluation of the existing model, never a controller.

Each issue time is a completed UTC hour. Training is reconstructed with its
own receipt-time ceiling by the collector, not sliced from today's aggregate.
The current model/configuration is evaluated retrospectively; this does not
claim that any forecast was actually issued or archived in the past.
"""
from collections import Counter
from datetime import timedelta
import math
from energy_consumer_simulation import instant, fingerprint
from energy_forecast import project, number

CHANNELS = ('grid_import', 'grid_export', 'production', 'household')


def hourly_rows(rows, *, limit):
    if type(rows) is not list or len(rows) > limit:
        raise ValueError('history_limit')
    result = {}
    for row in rows:
        if type(row) is not dict:
            raise ValueError('history_row')
        start, end = instant(row['start']), instant(row['end'])
        if (start.minute or start.second or start.microsecond
                or end-start != timedelta(hours=1)):
            raise ValueError('full_utc_hour_required')
        if start in result:
            raise ValueError('duplicate_history_hour')
        result[start] = row
    # Fail on NaN/Infinity and non-JSON inputs, never emit them as statistics.
    fingerprint(rows)
    return result


def statistics(pairs):
    if not pairs:
        return dict(matched_hours=0, mae_kwh=None, rmse_kwh=None,
                    bias_kwh=None, observed_sum_kwh=None, predicted_sum_kwh=None,
                    normalized_absolute_error=None, envelope_hit_ratio=None)
    observed = math.fsum(p['observed_kwh'] for p in pairs)
    predicted = math.fsum(p['predicted_kwh'] for p in pairs)
    errors = [p['predicted_kwh']-p['observed_kwh'] for p in pairs]
    absolute = math.fsum(abs(e) for e in errors)
    return dict(matched_hours=len(pairs), mae_kwh=absolute/len(pairs),
                rmse_kwh=math.sqrt(math.fsum(e*e for e in errors)/len(pairs)),
                bias_kwh=math.fsum(errors)/len(pairs),
                observed_sum_kwh=observed, predicted_sum_kwh=predicted,
                normalized_absolute_error=absolute/observed if observed > 0 else None,
                envelope_hit_ratio=sum(p['low_kwh'] <= p['observed_kwh'] <= p['high_kwh']
                                       for p in pairs)/len(pairs))


def evaluate(cases, truth, *, observed_at):
    """Up to three non-overlapping 24h horizons, 90% observation coverage.

    Missing/partial observations are excluded, not zero-filled/rescaled.
    MAE/RMSE/bias and sums refer only to exactly matched hourly pairs.
    An empirical envelope hit ratio is not calibrated confidence coverage.
    """
    observed = instant(observed_at)
    if type(cases) is not list or not 1 <= len(cases) <= 3:
        raise ValueError('checkpoint_limit')
    actual = hourly_rows(truth, limit=96)
    channels = {key: dict(expected_hours=0, predicted_hours=0, exclusions=Counter(), pairs=[])
                for key in CHANNELS}
    windows = []
    seen_targets = set()
    last_issue = None
    for case in cases:
        if type(case) is not dict or set(case) != {'issued_at', 'history', 'forecast'}:
            raise ValueError('checkpoint_fields')
        issued = instant(case['issued_at'])
        if (issued.minute or issued.second or issued.microsecond or issued > observed
                or last_issue is not None and issued <= last_issue):
            raise ValueError('checkpoint_time')
        last_issue = issued
        training = hourly_rows(case['history'], limit=96)
        if any(instant(row['end']) > issued for row in training.values()):
            raise ValueError('training_lookahead')
        # A pinned current model output must reproduce byte-for-byte, including
        # its training fingerprint. No caller-supplied prediction substitution.
        forecast = project(case['history'], now=case['issued_at'])
        if fingerprint(forecast) != fingerprint(case['forecast']):
            raise ValueError('forecast_reconstruction_mismatch')
        windows.append(dict(issued_at=issued.isoformat(),
                            end=(issued+timedelta(hours=24)).isoformat(),
                            training_hours=len(training),
                            input_sha256=forecast['input_sha256'],
                            forecast_sha256=forecast['forecast_sha256'],
                            stale=forecast['stale']))
        for slot in forecast['slots']:
            start, end = instant(slot['start']), instant(slot['end'])
            if start in seen_targets:
                raise ValueError('overlapping_evaluation_horizons')
            seen_targets.add(start)
            row = actual.get(start)
            for key in CHANNELS:
                ch = channels[key]
                ch['expected_hours'] += 1
                prediction = slot[key]
                if prediction is not None:
                    ch['predicted_hours'] += 1
                entry = row.get(key) if row else None
                reason = None
                if end > observed:
                    reason = 'target_not_closed'
                elif forecast['stale']:
                    reason = 'forecast_stale'
                elif prediction is None:
                    reason = 'prediction_missing'
                elif entry is None:
                    reason = 'observation_missing'
                elif (type(entry) is not dict or not number(entry.get('kwh'))
                      or not number(entry.get('coverage')) or entry['coverage'] > 1):
                    reason = 'observation_invalid'
                elif entry['coverage'] < .9:
                    reason = 'observation_partial'
                if reason:
                    ch['exclusions'][reason] += 1
                    continue
                ch['pairs'].append(dict(issued_at=issued.isoformat(), start=start.isoformat(),
                    end=end.isoformat(), predicted_kwh=prediction['kwh'],
                    low_kwh=prediction['low_kwh'], high_kwh=prediction['high_kwh'],
                    observed_kwh=entry['kwh'], observation_coverage=entry['coverage']))
    for key, ch in channels.items():
        ch['statistics'] = statistics(ch['pairs'])
        ch['exclusions'] = dict(sorted(ch['exclusions'].items()))
        ch['matched_fraction'] = len(ch['pairs'])/ch['expected_hours']
        ch['status'] = ('no_matched_data' if not ch['pairs'] else
                        'complete' if len(ch['pairs']) == ch['expected_hours'] else 'partial')
        ch['observation_basis'] = ('derived_grid_plus_cloud_pv' if key == 'household'
                                   else 'receipt_history_cloud_pv' if key == 'production'
                                   else 'p1_receipt_history')
    return dict(schema='hc.energy.forecast.backtest.v1', observed_at=observed.isoformat(),
                dataset_sha256=fingerprint(dict(cases=cases, truth=truth, observed_at=observed_at)),
                checkpoints=windows, channels=channels,
                method='same_utc_hour_median_v1', minimum_observation_coverage=.9,
                evaluation_kind='retrospective_current_model_current_inventory',
                historical_forecasts_actually_issued=False, no_future_receipts_in_training=True,
                historical_commit_availability_verified=False,
                historical_inventory_configuration_verified=False,
                physical_measurement_accuracy_verified=False, prospective_validation_complete=False,
                envelope_is_calibrated_confidence=False, read_only=True,
                production_changed=False, can_issue_energy_commands=False,
                actual_savings_kwh=None, actual_savings_huf=None)
