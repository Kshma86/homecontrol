# Solar Scenarios And Eval Cases

## Missing Growatt Entity

Given:

- No active entity has topic base `homecontrol/tele/growatt/cloud`.

Expected:

- `GET /api/context/solar` returns `ok: false`.
- Error identifies the missing Growatt cloud entity.
- No write or MQTT publish is attempted.

## Current Values

Given:

- `entity_state` contains several Growatt keys.

Expected:

- `state` contains all available state rows keyed by metric.
- `current` contains only the prioritized dashboard values.
- `summary.state_count` equals the number of state rows.
- `summary.updated_at` is the latest state timestamp.

## 24 Hour Charts

Given:

- Measurements exist for `local_load_power_w` in the last 24 hours.

Expected:

- `charts.load_power_24h` contains hourly buckets.
- Empty hours are present with `sample_count = 0`.

## 30 Day Production

Given:

- Measurements contain daily production counters.

Expected:

- `charts.production_daily_30d` contains 30 date rows.
- Production ignores stale pre-reset samples just after midnight.
- Production uses `plant_energy_today_kwh`, then `energy_today_kwh`, then
  `solar_energy_today_kwh` fallback order.

## Suggested Tests

- Missing entity returns a non-throwing `ok: false` payload.
- Current priority list includes newly added metrics.
- Empty measurement periods still emit fixed chart buckets.


## Dashboard estimate with disabled physical site

With a fresh, explicit no-storage observation configuration, a fresh disabled
physical power response, PV 0 W, P1 import 1350 W and export 0 W, the dashboard
shows approximately 1.35 kW house load. Days of historical data are unnecessary.
A real zero remains zero; a negative result, stale/missing source, failed refresh,
unknown/storage configuration or rejected active physical contract shows no
approximate power. Battery display preferences do not change these rules.

Daily house energy uses only the monitor's validated common partial interval,
with an approximate label and its own time window. Missing historical coverage
must not suppress an otherwise authorized instantaneous estimate. Cover these
cases in `home-energy-flow.test.mjs` and the physical/observation render tests.
