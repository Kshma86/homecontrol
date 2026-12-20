"""Compare only the same original inverter record; HA update time is not a match."""
from datetime import datetime
import math
import re

METRICS=('output_power_w','energy_today_kwh','lifetime_energy_kwh')

def wall_key(value):
    try:
        parsed=datetime.fromisoformat(value)
        return parsed.isoformat() if parsed.tzinfo is None else None
    except (ValueError,TypeError):return None

def valid_metrics(value):
    return isinstance(value,dict) and all(type(value.get(k)) in (int,float) and math.isfinite(value[k]) and value[k]>=0 for k in METRICS)

def compare_records(shadow,references):
    by_time={};conflicts=set();invalid_references=0
    for row in references:
        key=wall_key(row.get('source_time_original'))
        if (row.get('schema')!='hc.grott.reference.v1' or row.get('expected_inverter_matched') is not True
                or row.get('same_record_fields') is not True or not key or not valid_metrics(row.get('metrics'))):
            invalid_references+=1;continue
        values=row['metrics']
        if key in by_time and any(abs(values[k]-by_time[key][k])>1e-5 for k in METRICS):conflicts.add(key)
        by_time[key]=values
    seen={};seen_times={};shadow_conflicts=0;matched=unmatched=excluded=duplicates=failed=0;maximum={k:0. for k in METRICS};clock_anomalies=0
    for row in shadow:
        if (row.get('schema')!='hc.grott.shadow.v1' or row.get('buffered') is not False
                or row.get('crc_validated') is not True or not valid_metrics(row.get('metrics'))):
            excluded+=1;continue
        key=wall_key(row.get('source_time_original'))
        if not key or key in conflicts:excluded+=1;continue
        fingerprint=row.get('wire_sha256')
        if not isinstance(fingerprint,str) or re.fullmatch(r'[0-9a-f]{64}',fingerprint) is None:excluded+=1;continue
        if fingerprint in seen:
            if seen[fingerprint]!=row['metrics']:excluded+=1
            else:duplicates+=1
            continue
        seen[fingerprint]=row['metrics']
        if key in seen_times:
            if seen_times[key]!=row['metrics']:shadow_conflicts+=1
            else:duplicates+=1
            continue
        seen_times[key]=row['metrics']
        clock_anomalies+=int(any(k in row.get('blockers',[]) for k in ('device_time_ahead_of_receipt','old_device_record','ambiguous_device_time','nonexistent_device_time')))
        if key not in by_time:unmatched+=1;continue
        matched+=1;bad=False
        for k in METRICS:
            difference=abs(row['metrics'][k]-by_time[key][k]);maximum[k]=max(maximum[k],difference)
            tolerance=max(20.,abs(by_time[key][k])*.02) if k=='output_power_w' else .11
            bad=bad or difference>tolerance
        failed+=int(bad)
    return dict(schema='hc.grott.shadow.comparison.v1',matched_pairs=matched,failed_pairs=failed,unmatched_records=unmatched,
                excluded_records=excluded,duplicate_records=duplicates,conflicting_reference_times=len(conflicts),
                invalid_reference_records=invalid_references,conflicting_shadow_times=shadow_conflicts,max_absolute_differences=maximum,clock_anomaly_records=clock_anomalies,
                numeric_pairs_passed=matched>0 and failed==0 and not conflicts and invalid_references==0 and shadow_conflicts==0,
                time_matching='same_original_naive_device_record_time_only',physical_balance_verified=False,
                cutover_allowed=False,cutover_blockers=['real_logger_profile_and_time_verification_required','sustained_shadow_observation_required','separate_release_acceptance_required'])
