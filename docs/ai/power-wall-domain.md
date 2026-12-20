# Power Wall Domain Context

## Scope

The power wall module manages smart plugs, power telemetry, battery-powered
Zigbee devices, always-on protection, climate auto-sync, and randomized plug
scheduling.

Important naming rule:

- `HC szerver` is a smart plug / consumption-meter entity for the physical
  HomeControl server.
- It is selected by display name `HC szerver`, known Tuya external id
  `bf6ac883a687a6a2a2ci8l`, or entity name `hc szerver`.
- Do not confuse it with the AI server service, Ollama, or remote AI node.

Primary implementation:

- `infra/backend/power_wall_service.py`
- `infra/backend/energy_device_service.py`
- `infra/backend/api_route_modules.py`
- `infra/db/011_power_wall_zigbee_switch.sql`
- `infra/db/012_power_wall_always_on.sql`
- `infra/db/013_zigbee_power_wall_plugs.sql`
- `infra/db/017_power_wall_scheduler.sql`
- `infra/db/021_power_wall_display_names.sql`
- `infra/backend/tests/test_power_wall_service.py`

## Ownership

- Durable truth: `hc.power_wall_policy`, `hc.power_wall_schedule_session`,
  entity state/measurements.
- Command owner: `PowerWallService`.
- Context section: `power_wall`.
- Related context: `tuya`, `climate`, `performance`.

## Supported Device Platforms

Commandable entities must be active and on one of:

- `zigbee`
- `tuya`

Zigbee command:

```text
{topic_base}/set
```

Payload:

```json
{"state": "ON"}
```

Tuya command:

```text
homecontrol/cmd/tuya/{entity_name}/switch
```

Payload:

```json
{
  "value": true,
  "entity_id": 123,
  "entity_name": "Plug",
  "source": "homecontrol-power-wall",
  "ts": 1234567890
}
```

## API Endpoints

Read endpoints:

- `GET /api/context/power_wall`
- `GET /api/power-wall/state`
- `GET /api/power-wall/history?entity_id=...`
- `GET /api/power-wall/scheduler/sessions?entity_id=...`

Mutation endpoints:

- `POST /api/power-wall/policy`
- `PUT /api/power-wall/display-name`
- `PUT /api/power-wall/scheduler`
- `POST /api/power-wall/command`

Tuya tab command endpoint also affects power wall:

- `POST /api/tuya/command`

## Policy Fields

`hc.power_wall_policy` contains:

- `always_on`
- `auto_climate`
- `display_name`
- `scheduler_enabled`
- `scheduler_window_start`
- `scheduler_window_end`
- `scheduler_min_on_minutes`
- `scheduler_max_on_minutes`
- `scheduler_min_off_minutes`
- `scheduler_max_off_minutes`
- `scheduler_jitter_minutes`
- `last_action_at`
- `last_action`
- `last_error`

Rules:

- Enabling `always_on` disables scheduler for that entity.
- Enabling scheduler sets `always_on` false.
- `display_name` is optional and capped at 80 characters.
- Duplicate display names get a suffix from location, platform, or external id.

## Always-On Guard

`guard_tick()`:

- selects active online Zigbee/Tuya entities with `always_on = true`;
- acts only when `switch_state` is false;
- respects `POWER_WALL_GUARD_REPEAT_SECONDS`;
- publishes ON;
- records last action and error in policy.

Safety rule:

- Do not repeatedly spam ON commands; keep the repeat window.

## Scheduler

`scheduler_tick()`:

- only considers entities where `scheduler_enabled = true` and `always_on` is
  false;
- skips offline/unknown devices for start actions;
- supports windows that cross midnight;
- creates a `planned` session when the switch is off and inside the window;
- after planned delay, turns switch on and marks session `running`;
- after planned duration, turns switch off and marks `completed` or `failed`;
- outside the window, turns off running switches and cancels planned/running
  sessions as needed.

Window behavior:

- equal start/end means always inside the window;
- normal windows use `start <= now < end`;
- overnight windows use `now >= start OR now < end`.

Random duration rules:

- on/off durations are random within configured min/max;
- jitter can add or subtract minutes;
- final duration is clamped to at least 1 minute;
- if max is below min, max is treated as min.

## Climate Auto Sync

`sync_auto_climate(power)`:

- accepts only `on` or `off`;
- targets policies with `auto_climate = true`;
- publishes matching switch value;
- records `last_action` as `climate_auto_on` or `climate_auto_off`.

## State Payload

`state_payload()` returns:

- `devices`: commandable power devices with policy and state.
- `battery_devices`: Zigbee battery-only devices.
- `state_rows`: raw state rows for power devices.
- `recent_measurements`: six-hour measurement aggregates.
- `summary`: totals by platform/status and battery counts.

Cache:

- `power_wall_state` for about 8 seconds.
- History payloads are cached by entity for about 30 seconds.

## Safety Rules

- Do not command inactive devices or unsupported platforms.
- Do not command a Zigbee entity without `topic_base`.
- Do not let scheduler and always-on fight each other.
- Do not mark scheduler sessions completed when publish failed.
- When a command changes power-wall state or policy, invalidate
  `power_wall`.


## Shelly PM Mini measurement-only extension (deployed 2026-12-01)

The requested meter is at `192.168.1.199`, identity
`shellypmminig3-3030f9e88904`, MAC `3030F9E88904`, entity 866. It is registered as
`wifi` / manufacturer `Shelly`; no platform enum or schema extension is needed.
The deployed state/history read queries include Wi-Fi/Shelly meters and
return `meter_only=true`. Command, always-on and scheduler admission keep the
original Zigbee/Tuya whitelist. The UI hides command and policy controls for
measurement-only meters. No boiler process binding or operating-state detector
is configured.

A dedicated non-root collector reads local HTTP every 15 seconds, verifies
identity on each status, converts Wh to kWh and publishes only four numeric
measurements to its own MQTT telemetry topic. Missing, invalid or wrong-device
responses do not become zero samples. Dedicated availability and MQTT last will
mark communication loss offline. Non-retained, validated samples go through the
existing ingest/state/history policy. The household physical energy model is
not changed or promoted by these device readings.

Source and operational receipts are in
`maintenance/shelly-boiler-meter-20261201/`; its successful deployment and live browser/offline-recovery receipts are preserved there. The full frontend there retains the preceding
home-energy-estimate fix. Backend and ingest are overlays on the immutable
baseline images recorded in its manifest. Original workspace app files are
historical and must not replace the current deployed source.


## Play boiler meter history (deployed 2026-12-01)

The user has confirmed live readings on entity866. Play contains a
measurement-only boiler chart using the House Stats range switch and chart.
Ranges are 1h, 24h, 7d and custom integer hours 1–720; selection polls every 30s.
`GET /api/power-wall/history?entity_id=866&hours=N` reuses active-device/meter
admission and caches separately by entity+hours for 30s. Without hours the
legacy 24h payload remains unchanged. The new response contains `hours`,
`bucket_seconds`, `samples` and `summary`. Power is averaged across the complete
window in 1/10/30-minute buckets (at most1441 points), with raw-sample peak.
The chart uses elapsed time and breaks large telemetry gaps. Energy is the sum
of nonnegative cumulative-kWh deltas between the first and last actual in-window
counter samples; less than two samples is missing, a reset is explicitly partial.
Actual measured bounds remain visible, including for newly commissioned meters.
No command/policy/process binding or operating-state detector is added.

Current full frontend and backend overlays, immutable image references,
tests and deployment/live receipts: `maintenance/boiler-play-chart-20261201/`.
The preceding Shelly collector/ingest source and deployment remain in its
original kit; those services were not changed by the chart release.


## Final labels and Play ordering (2026-12-01)

Entity866/device879 use the final name `Kazán fogyasztásmérő`, location `Kazán`.
The user plans to install the meter the following morning; UI inventory carries
no bench/trial/test suffix. Admin API updated the labels while retaining the
identity/topic/history and all four metric rules. Play renders Karácsony first
and the boiler chart below. Latest full frontend and frontend-only deployment
receipts: `maintenance/boiler-final-labels-20261201/`. Backend and collector/ingest
remain on the preceding releases. The final name does not enable automation.


## Utility chart includes Shelly meters (2026-12-02)

The user confirms the boiler has joined consumption measurement. Utility's
Fogyasztás és termelés history now discovers active wifi/Shelly meters alongside
Zigbee/Tuya, retaining the enabled-metric and non-consumer-capability filters.
Entity866 appears as Kazán fogyasztásmérő with hourly measured-counter kWh,
coverage and the existing day/rolling windows. The frontend's dynamic legend
selects it initially and supports independent hiding. Prior series and physical
balance inputs remain unchanged. Backend-only single-query overlay and live
receipts: `maintenance/utility-boiler-20261202/`, based on the then-current
EN-04 production backend; no historical frontend is rebuilt by this release.


## Physical light button (deployed 2026-12-02)

Paired TS0041 `0xa4c13880389669f1` controls Play slots through the existing
manual domain: single toggles outdoor, double toggles second, hold turns both
assigned channels off. Currently outdoor=entity4 (Kinti fény), second unassigned.
A future second socket is selected on Play; no hardcoded second target.
Manual override lasts until the next scheduled transition (or until changed
when scheduling is disabled). The same scheduler/advisory locks, protected
bindings, online/command admission and publish failure rollback apply.
Toggle requires a bool switch_state observed in the last120s; hold OFF does
not require known switch state. An unassigned slot never falls back to another
entity. A failed first OFF does not suppress the second channel's OFF attempt.

LightButtonMonitor uses one exact main JSON topic, ignores retained/invalid/
missing actions and same-action repeats within0.8s. It starts/stops under the
single backend worker owner, reconnects without replay and exposes latest
result in the performance worker status. No API accepts implicit toggle values;
UI manual still takes explicit bool. Broker ACL and Zigbee config unchanged.
Backend overlays, tests, deployment and real single/double/hold→ON/OFF receipts:
`maintenance/zigbee-light-button-20261202/`. The user confirmed the physical test.


## Consumer counter plateau fallback (deployed 2026-12-03, verified 2026-12-04)

Utility energy history compares consumer cumulative counters with independently
observed power. A continuous unchanged-counter span of at least2hours, >20Wh
of integrated measured power, and at least95% power coverage selects the power
trace for the entire selected consumer window. True0W and small quantization
noise keep the counter. The whole-window choice avoids adding delayed counter
catch-up to energy already integrated. Existing15minute power gap and no-tail
extension remain; missing power time stays missing. No raw history is rewritten.

The API adds estimated/estimation_reason/counter_check. Legend, hourly details
and column titles label power energy as estimated; the plateau reason is shown.
The consumer check never selects PV/P1 this way or changes the independent
physical balance input. A native meter counter can remain coarse as well as
stuck; this is source selection, not a proven firmware diagnosis.

Deployed overlays/full frontend,47backend+726frontend tests and actual
PC Dec3 11–19h replay (0.947973kWh) are in
`maintenance/pc-power-fallback-20261203/`. Deployment/acceptance status is in
its deployment.json,postcheck.json and live-browser.json receipts.

Dec4 postcheck verifies 179 backend modules (only energy_history_service.py changed),
all 77 deployed frontend files and both healthy containers with zero restarts.
Live desktop/mobile checks use real current API; historical-replay-browser.json
separately verifies the eight Dec3 hours with explicitly injected historical data
computed read-only by the installed backend before the evening counter reset.

## Daily PV after an internet gap (deployed 2026-12-04)

EnergyHistoryService keeps hourly values, total_kwh and physical balance intact.
A day-only production counter may add reported_daily_total after an observed
early same-day zero and valid nondecreasing readings. Cross-day, invalid/reset
and unanchored readings cannot supply a daily total. UI daily summary/legend
use this separately labelled register and show hourly_total_kwh/unallocated_kwh.
Rolling totals continue using hourly observations. Receipt time does not prove
cloud/inverter freshness; UI states that limit. The actual Dec3 day replays as
9.9 kWh daily, 7.7 kWh hourly and 2.2 kWh with unknown hourly distribution.
Evidence: maintenance/growatt-reconnect-20261204/, 61 backend / 730 frontend
tests, installed-file checks, desktop/mobile live acceptance and WAN impact notes.

## Dashboard lower daily rows (deployed 2026-12-04)

HomeEnergyFlow lower grid row uses the current-day P1 register balance
(export minus import), respecting estimated/partial evidence. The lower house
row uses same-day reported PV plus P1 import minus export, explicitly estimated.
It requires an anchored nonpartial P1 day, a fresh reported PV counter from the
same midnight window and configured no-storage observation mode. Missing/stale,
inconsistent, cross-day or storage inputs cannot fall back to a short monitor
interval as a full-day number. Instantaneous flows and monitor calculations
are unchanged; dailySummary is separate from the existing partial model fields.
The current installation timezone is preserved. Evidence and 742 frontend tests:
maintenance/dashboard-daily-totals-20261204/README.md, postcheck.json and
live-browser.json. Only frontend is deployed; all backend/control containers
remain identical and continuously running, including an active deterrent cycle.

## Former AI plug repurposed as spare mini PC (2026-12-14)

User confirmed the AI SSD fault persists and reassigned Tuya entity121
(`bf1d8186d331470cafxzfz`) to a spare mini PC. Display label is now
`Tartalék mini PC`. Internal entity/topic `Mosógép` remains for continuity.
The explicit `ai_node_power_plug` binding is NULL, suppressing legacy fallback.
AI APIs and remote operations remain disabled; the socket is independently
commandable through Power Wall. Backend and Tuya policy overlays explicitly
record `power_plug_detached=true` with empty actuator block lists. Future releases
must preserve this policy and NULL binding. Current source and deployment/live
receipts: `maintenance/minipc-plug-20261214/`. A single ON command received fresh,
non-retained physical switch feedback at 14:51:44 Budapest time. This verifies
the socket relay, not mini PC boot or operating-system readiness.
