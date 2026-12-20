"""Bounded, read-only meter trends; energy comes from the cumulative meter."""

def build_meter_history(fetch_all, entity, hours):
    if type(hours) is not int or not 1 <= hours <= 720:
        raise ValueError("hours must be an integer from 1 to 720")
    # At most 1441 points, across the complete requested window (never LIMIT oldest).
    bucket = 60 if hours <= 24 else 600 if hours <= 168 else 1800
    rows = fetch_all("""
        with measurements as (
          select ts, v_num as power_w,
                 to_timestamp(floor(extract(epoch from ts) / %s) * %s) as bucket
          from hc.measurement
          where entity_id = %s and key in ('power', 'power_w')
            and ts >= statement_timestamp() - (%s * interval '1 hour')
            and ts <= statement_timestamp() and v_num is not null
            and v_num >= 0 and v_num < 'Infinity'::float8
        )
        select bucket as ts, avg(power_w) as power_w, max(power_w) as peak_power_w,
               count(*) as sample_count, min(ts) as first_ts, max(ts) as last_ts
        from measurements group by bucket order by bucket
        """, (bucket, bucket, entity['entity_id'], hours))
    energy = fetch_all("""
        with readings as (
          select ts, v_num, lag(v_num) over (order by ts) as previous
          from hc.measurement
          where entity_id = %s and key = 'energy_kwh'
            and ts >= statement_timestamp() - (%s * interval '1 hour')
            and ts <= statement_timestamp() and v_num is not null
            and v_num >= 0 and v_num < 'Infinity'::float8
        )
        select count(*) as samples, min(ts) as first_ts, max(ts) as last_ts,
               sum(case when previous is not null and v_num >= previous
                        then v_num - previous end) as energy_kwh,
               count(*) filter (where v_num < previous) as resets
        from readings
        """, (entity['entity_id'], hours))
    totals = energy[0] if energy else {}
    return {
        'ok': True, 'entity': entity, 'hours': hours, 'bucket_seconds': bucket,
        'samples': rows,
        'summary': {
            'samples': sum(row['sample_count'] for row in rows),
            'max_power_w': max((row['peak_power_w'] for row in rows), default=None),
            'latest_power_w': rows[-1]['power_w'] if rows else None,
            'first_ts': rows[0]['first_ts'] if rows else None,
            'last_ts': rows[-1]['last_ts'] if rows else None,
            'energy_kwh': totals.get('energy_kwh'),
            'energy_first_ts': totals.get('first_ts'),
            'energy_last_ts': totals.get('last_ts'),
            'energy_samples': totals.get('samples', 0),
            'energy_resets': totals.get('resets', 0),
        },
    }
