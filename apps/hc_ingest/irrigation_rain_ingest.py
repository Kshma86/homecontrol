"""Dedicated rain segments; duplicates, reordering and resets never add a second total."""
from irrigation_rain_contract import validate_rain_payload

RAIN_TOPIC='homecontrol/tele/irrigation/esp-irrigation-1/rain'


def persist_rain(cur, topic, raw, retained, received_at):
    if topic!=RAIN_TOPIC:
        return False
    if retained:
        return True
    try:
        p=validate_rain_payload(raw)
    except ValueError:
        return True
    cur.execute('''insert into hc.irrigation_rain_segment
      (device_id,segment_id,gateway_boot_id,sample_id,uptime_ms,enabled,valid,overflow,
       raw_count,accepted_count,calibration_nm_per_tip,debounce_ms,first_received_at,last_received_at)
      values ('esp-irrigation-1',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,to_timestamp(%s),to_timestamp(%s))
      on conflict(device_id,segment_id) do update set
        sample_id=excluded.sample_id,uptime_ms=excluded.uptime_ms,valid=excluded.valid,
        overflow=excluded.overflow,raw_count=excluded.raw_count,accepted_count=excluded.accepted_count,
        last_received_at=excluded.last_received_at
      where excluded.gateway_boot_id=hc.irrigation_rain_segment.gateway_boot_id
        and excluded.enabled=hc.irrigation_rain_segment.enabled
        and excluded.calibration_nm_per_tip=hc.irrigation_rain_segment.calibration_nm_per_tip
        and excluded.debounce_ms=hc.irrigation_rain_segment.debounce_ms
        and excluded.sample_id>hc.irrigation_rain_segment.sample_id
        and excluded.uptime_ms>=hc.irrigation_rain_segment.uptime_ms
        and excluded.raw_count>=hc.irrigation_rain_segment.raw_count
        and excluded.accepted_count>=hc.irrigation_rain_segment.accepted_count
        and (not hc.irrigation_rain_segment.overflow or excluded.overflow)''',
        (p['segment_id'],p['gateway_boot_id'],p['sample_id'],p['uptime_ms'],p['enabled'],p['valid'],p['overflow'],p['raw_count'],p['accepted_count'],p['calibration_nm_per_tip'],p['debounce_ms'],received_at,received_at))
    return True
