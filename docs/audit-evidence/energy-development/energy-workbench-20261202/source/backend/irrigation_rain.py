"""Live rain freshness is separate from durable, observed per-segment totals."""
import time
from irrigation_solar import received_item
from irrigation_rain_contract import validate_rain_payload


def read_rain(live,now=None):
    now=time.time() if now is None else now
    item,raw,receipt,trusted=received_item(live,'rain',now,40)
    unknown={'known':False,'valid':False,'state':'unknown','amount_mm':None,'accepted_count':None,'raw_count':None,'filtered_count':None}
    if not trusted:
        return unknown
    try:
        validate_rain_payload(raw)
    except ValueError:
        return unknown
    diag=((live.get('topics') or {}).get('esp_diag') or {}).get('json') or {}
    if diag.get('boot_id')!=raw['gateway_boot_id']:
        return unknown
    age=receipt+raw['sample_age_ms']/1000
    if age>40:
        return unknown
    return {**raw,'known':True,'age_sec':age}


def rain_history(fetch_all):
    rows=fetch_all('''select segment_id,gateway_boot_id,enabled,valid,overflow,raw_count,accepted_count,
        calibration_nm_per_tip,debounce_ms,first_received_at,last_received_at,
        round(accepted_count*calibration_nm_per_tip/1000000.0,6) as observed_mm,
        sum(case when enabled then accepted_count*calibration_nm_per_tip/1000000.0 else 0 end) over() as total_observed_mm,
        count(*) filter(where enabled) over() as measured_segment_count
        from hc.irrigation_rain_segment where device_id='esp-irrigation-1'
        order by last_received_at desc limit 20''') or []
    # No daily attribution: a recovered interval may span midnight or a long outage.
    return {'segments':rows,'scope':'all_stored_segments','total_observed_mm':float(rows[0]['total_observed_mm']) if rows else None,
            'measured_segment_count':int(rows[0]['measured_segment_count']) if rows else 0,
            'complete_lifetime_total':False,'restart_gap_possible':True}
