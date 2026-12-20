# Power Wall Scenarios And Eval Cases

## Boolean Parsing

Given:

- Request values include `true`, `false`, `on`, `off`, `1`, `0`, `yes`, `no`.

Expected:

- They map to booleans.
- Unknown values return validation errors for policy/scheduler endpoints.

## Always-On Policy

Given:

- `always_on` is set true for an entity.

Expected:

- Policy is upserted.
- Scheduler is disabled for that entity.
- `power_wall_state` cache is invalidated.

## Always-On Guard

Given:

- Entity is online.
- `always_on = true`.
- Latest switch state is false.
- Last guard action is older than repeat window.

Expected:

- Publish ON.
- Update policy `last_action_at`, `last_action`, and `last_error`.

## Scheduler Plan

Given:

- Scheduler is enabled.
- Entity is online.
- Current time is inside scheduler window.
- Switch is off.
- No planned/running session exists.

Expected:

- Insert a `planned` session with randomized future start.
- Do not publish immediately.

## Scheduler Start

Given:

- A planned session has `planned_start_at <= now()`.

Expected:

- Publish ON.
- Mark session `running` on success or `failed` on publish failure.
- Set `planned_end_at` based on randomized on-duration.

## Scheduler Stop

Given:

- A running session has `planned_end_at <= now()`.

Expected:

- Publish OFF.
- Mark session `completed` on success or `failed` on publish failure.

## Outside Window

Given:

- Current time is outside scheduler window.
- Switch is on.

Expected:

- Publish OFF.
- Running session becomes `completed` on success or `failed` on failure.
- Planned sessions are cancelled with error `outside scheduler window`.

## Climate Auto Sync

Given:

- Climate command turns power on.
- Power-wall policy has `auto_climate = true`.

Expected:

- Matching smart plugs are turned ON.
- Policy last action records `climate_auto_on`.

## HC Server Plug Identity

Given:

- User asks about `HC szerver` consumption.

Expected:

- Resolve the question to the Tuya smart plug / consumption meter named
  `HC szerver`.
- Use `server_power` summary if available.
- If only `power_wall.devices` is available, answer with instantaneous
  `power_w` and state that historical averages are unavailable.
- Do not answer from irrigation pump runtime or AI server status.

## Suggested Tests

- Scheduler/always-on mutual exclusion.
- Overnight window calculation.
- Publish failure does not mark session completed.
- Tuya and Zigbee command payloads are correct.
- Display-name duplicate suffix behavior.


## Shelly measurement-only meter

Given a Wi-Fi/Shelly PM Mini with no load, valid identified local status and live
telemetry, expect 0 W, 0 A, the measured mains voltage and 0 kWh to remain visible.
The card and history can be read; command/policy/scheduler eligibility does not
expand beyond the existing Zigbee/Tuya platforms. No relay or always-on controls
are rendered on this meter. No boiler automation is inferred from its name.

Given a missing/error/nonfinite measurement or a different MAC at the configured
IP, expect no new numeric sample and an offline availability notification.
A real zero must not be confused with missing data. MQTT messages are
non-retained; retained telemetry or availability must not refresh live presence.
The collector's Wh counter is converted once to kWh. Current/power/voltage are
not re-scaled. Test real load only after the user connects a consumer; bench
zero does not establish accuracy under load or boiler operating thresholds.


## Play boiler chart

With the user's test lightbulb on entity866, Play shows the House Stats style
chart with 1h/24h/7d/custom-hours controls, W hover values and measured-window
kWh/peak/time bounds. Switching ranges fetches the complete selected period,
clears previous-range presentation while loading, and continues polling.
Invalid hours (including zero, fractional, nonnumeric and >720) return400;
an unsupported/inactive entity returns404. The legacy endpoint without hours
keeps its existing contract. No load or a flat counter preserves numeric zero;
no readings or a single counter reading must not become zero energy.
A reset is reported as partial and never produces negative energy. Telemetry
gaps break the plotted line. Desktop/mobile have no horizontal overflow.


## Final inventory labels and Play order

Device879/entity866 appear as `Kazán fogyasztásmérő`, location `Kazán`, with no
trial/test/bench suffix. Their IDs, topic, metric rules and history remain intact.
On Play the Karácsony panel precedes the boiler chart on desktop and mobile.


## Utility boiler consumer

An active wifi/Shelly meter with an enabled energy/power metric appears in the
Utility Fogyasztás és termelés legend and hourly consumption bars for day and
rolling24h. Entity866 retains its label Kazán fogyasztásmérő and native kWh scale.
Its legend checkbox hides/restores only that consumer. Existing series, P1/PV
and independent balance inputs are unchanged. Inactive devices/entities,
disabled meter rules and non-consumer capabilities stay excluded.


## Two light strings from one TS0041

Single press toggles only the current Play outdoor socket, double toggles only
second, hold attempts OFF on both assigned sockets. Empty second means no
command, never a fallback to outdoor. Later assignment works without code edits.
Retained/other-topic/invalid action and duplicate same-action messages within0.8s
never create extra commands. Startup does not replay a prior button press.
Offline/protected/no fresh bool state rejects toggle; OFF can proceed with
unknown switch state if the command target is otherwise allowed. Send failure
rolls back manual override. Next weekly transition resumes schedule ownership.
Verify actual button source, target command and target state feedback; initial
physical single/double/hold test succeeded on outdoor, second remains unassigned.


## Frozen counter during internet outage

Given a local consumer with a constant energy counter over>=2h and >20Wh from
>=95% observed power during that span, select its actual power integration for
the entire window and label it estimated. Low5W over six hours must remain
0.03kWh; never substitute nominal load. PC Dec3 11–19h stored watt samples
recover0.947973kWh with full hourly coverage. Truezero, insignificant noise,
short quantization plateaus or inadequate power evidence do not imply a stall.
Counter reset/gap/invalid values break a plateau. Delayed catch-up/reset must
not add a second counter energy to the power trace. Missing tails remain
missing. P1/PV series and independent physical balance input remain unchanged.
