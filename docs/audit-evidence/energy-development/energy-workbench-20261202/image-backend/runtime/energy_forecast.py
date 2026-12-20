"""Local same-UTC-hour historical projection, never a physical measurement."""
from datetime import datetime,timedelta,timezone
import math
from statistics import median
from energy_consumer_simulation import instant,fingerprint


def number(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def project(history,*,now):
    """Only complete, >=90% covered individual hours enter the baseline.

    Ranges are scenario envelopes, not calibrated statistical confidence bounds.
    Missing PV never becomes zero production, including at night.
    """
    clock=instant(now)
    if type(history) is not list or len(history)>96:raise ValueError('history_limit')
    groups={};seen=set();latest={}
    for row in history:
        if type(row) is not dict:raise ValueError('history_row')
        start,end=instant(row['start']),instant(row['end'])
        if start in seen:raise ValueError('duplicate_history_hour')
        seen.add(start)
        if end>clock or end-start!=timedelta(hours=1) or start.minute or start.second or start.microsecond:
            continue
        if clock-end>timedelta(days=4):continue
        for key in ('grid_import','grid_export','production','household'):
            entry=row.get(key)
            if (type(entry) is dict and number(entry.get('kwh')) and number(entry.get('coverage'))
                    and .9<=entry['coverage']<=1):
                groups.setdefault((start.hour,key),[]).append(entry['kwh'])
                latest[key]=max(latest.get(key,end),end)
    first=clock.replace(minute=0,second=0,microsecond=0)
    slots=[]
    for index in range(24):
        start=first+timedelta(hours=index);item=dict(start=start.isoformat(),end=(start+timedelta(hours=1)).isoformat())
        for key in ('grid_import','grid_export','production','household'):
            values=groups.get((start.hour,key),[])
            if not values or key not in latest or clock-latest[key]>timedelta(hours=30):item[key]=None;continue
            centre=median(values);margin=max(.05,centre*.25)
            item[key]=dict(kwh=centre,low_kwh=max(0,min(values)-margin),high_kwh=max(values)+margin,
                           samples=len(values),confidence='low' if len(values)<3 else 'historical_only')
            item[key]['history_until']=latest[key].isoformat()
        slots.append(item)
    revision=fingerprint(history)
    stale=any(key not in latest or clock-latest[key]>timedelta(hours=30) for key in ('grid_import','grid_export'))
    return dict(schema='hc.energy.forecast.v1',method='same_utc_hour_median_v1',generated_at=clock.isoformat(),
                valid_until=(clock+timedelta(minutes=15)).isoformat(),input_sha256=revision,
                usable_from=clock.isoformat(),
                forecast_sha256=fingerprint(dict(input=revision,start=first.isoformat(),slots=slots)),
                slots=slots,stale=stale,estimated=True,physical_time_verified=False,
                uncertainty_basis='uncalibrated_historical_scenario_envelope',
                source_basis='receipt_history_cloud_pv_if_available',
                missing_channels=[key for key in ('grid_import','grid_export','production','household') if any(row[key] is None for row in slots)],
                weather_model_used=False,can_issue_energy_commands=False)
