# Radiator monitor and explicit manual controls — 2026-11-09

Scope: passive automatic SONOFF TRV-ZBT monitoring on HC Admin plus explicit user
commands for compatibility testing. Only the manual POST route may publish.
No automatic actuation, calibration or firmware changes.

## Ownership

- Service: `infra/backend/radiator_monitor_service.py`.
- API: `GET /api/admin/radiator-monitor`, a copied worker snapshot only.
- UI: `infra/frontend/src/features/admin/RadiatorMonitor.jsx`, mounted first in HC Admin.
- Migration: explicit `infra/db/063_radiator_monitor.sql`; never run at app startup.
- Thermostat: `0xa4c1385b77eef48c`, topic `zigbee/0xa4c1385b77eef48c`.
- Kitchen contact: `0xa4c138e8978f6832`, distinct from the summer-kitchen contact.
- Durable registration: `hc.device`, `hc.entity`, 43 `hc.metric`/`hc.entity_metric`
  telemetry fields. Existing ingest handles them without a new ingest image.
- Durable binding: `hc.radiator_monitor`, singleton, target 20 °C, monitor_only=true.
- Durable hypothetical changes: `hc.radiator_monitor_event`, command_sent=false.

## Decisions and freshness

The existing sole `peripheral-health` worker runs the monitor at startup and every
five seconds, behind an independent guarded callback. No extra controller or
actuation thread is created. Missing migration/active binding gives an unregistered
snapshot and does not mutate inventory or schema. GET performs no DB, evaluation,
publish or logging. Snapshot age >30 seconds or a worker error invalidates the
decision and clears its proposed mode/temperature.

Window `contact=false` means open, true means closed. The stored contact is an
event: no arbitrary periodic expiry, but require finite nonfuture timestamp,
explicit non-retained metadata and confirmed radio presence. No extractor
exemption is applied to the radiator, even though this contact is also the
combustion guard's primary air opening.

Confirmed open gives `window_blocked`: proposed OFF, no proposed target.
Unknown window gives `unknown`: no proposed mode or target. Confirmed closed and
valid thermostat gives `normal`: proposed `heat`, target 20. Thermostat data need
confirmed radio and non-retained valid local temperature, occupied setpoint,
system mode, running state and `fault_status=none` within 7200 seconds. This is
an explicit initial allowance for a battery thermostat, not continuous power
telemetry. Missing/retained/future/malformed/offline data cannot grant normal.
Readback/ingest receipt timestamps do not prove physical sampling/valve position.

Warnings include device Auto/weekly schedule, Boost/timer, external setpoint
linkage (including unknown), fault/calibration, low battery, a setpoint different
from 20 and reported heating while the contact is open. The raw `open_window`
setting enables built-in detection; it is not the physical kitchen contact.
`heating_valve_position` and `idle_valve_position` are displayed as configured
opening percentages, not independently measured physical valve feedback.
OFF maintains device frost protection; no unconditional physical zero-heat claim.

## Storage and UI

All registered telemetry fields update current state on each accepted message
using max_interval_sec=0 for this entity only. Temperature, target, mode, running
state, fault and detected-window state also go to measurement history. Other
settings, weekly programs, battery and firmware metadata use state only. No fake
samples are seeded from chat or retained snapshots. History starts after
registration and future received messages; retained samples cannot authorize a
shadow decision and are excluded from the plotted measurement history.

The worker logs decision/warning/mode/target/running transitions, not each tick or
temperature fluctuation. On restart it loads the latest event signature to avoid
duplicate initial events. History is bounded to 24h with 5-minute averages; recent
events are capped at 30. History/event reads refresh at most every minute unless
a transition occurs. No new Context section is added.

The panel polls every five seconds only while visible, provides GET refresh,
states that automatic operation is monitor-only, and invalidates old suggestions
on request failure. A separate manual fieldset provides explicit device commands. Detailed settings and raw
received data are collapsible; received temperatures and hypothetical event
history are available below the main display. The component is independent of
HC Admin and can later move to a heating page.

## Privileges and deployment

Migration creates additive tables and registration only. It refuses incompatible
existing metric types, preserves existing metric definitions and registrations,
and can be repeated. `hc_app`: SELECT on binding/events, INSERT on events and
sequence USAGE. `hc_lab`: SELECT only. Runtime roles cannot update configuration;
PUBLIC has no table/sequence access. Old frozen recovery bundles remain unchanged;
reapply this reviewed additive patch after recovering the old baseline. Migration
063 is a separate privilege delta; do not blindly reapply the baseline-only
HC-39 provisioner to an expanded schema.

Migration seed `value_type` must be `hc.value_type_t`, not text: PostgreSQL
cannot implicitly compare/INSERT SELECT text against the metric enum. The enum-v2
regression reproduces the initial failure and tests the corrected migration
twice on a data-free dump of the actual six core tables, their enums and triggers.
Use `lab-live-schema-setup.sql` and `enum_migration_probe.py` for this regression;
do not substitute text columns for runtime enum types in a migration fixture.

The release overlays the live peripheral-health backend and frozen r23 frontend,
excluding unrelated pending source changes. Root installer, build fingerprints,
rollback and validation: `maintenance/radiator-monitor-20261109/README.md`.

## Scenarios and checks

- Open kitchen contact always gives a hypothetical block, including missing TRV data.
- Closed contact plus valid TRV proposes 20 °C; unknown contact never proposes resume.
- Old known contact remains valid with radio presence; retained/future contact does not.
- Auto/Boost/remote setpoint appear as warnings; disabled timer's stored 30 °C is inactive.
- Restart does not duplicate the previous event; another peripheral's error cannot skip this monitor.
- GET performs no I/O; stale/error/removed binding clears a previous normal suggestion.
- UI refresh failure cannot display a previous normal suggestion as current.
- DB lab covers repeated migration, real queries/history, transitions, role restrictions
  and the explicit command_sent=false constraint; device command count is zero.

Tests: `tests.test_radiator_monitor_service`, frontend `tests/radiator-monitor.test.mjs`,
and `maintenance/radiator-monitor-20261109/test_install.py`.

## Explicit manual controls (064)

- Owner: `radiator_manual_service.py`; the shadow service still has no publisher.
- POST `/api/admin/radiator-monitor/command`: UUID request_id, system_mode
  `off`/`auto`/`heat`, optional occupied_heating_setpoint. Heat requires a finite
  numeric 5–30 °C target in half-degree steps. OFF forbids a target; Auto follows
  the device weekly program. Unknown fields/booleans/NaN are rejected before I/O.
- UI: `RadiatorManualControl.jsx`, independent of the automatic decision display;
  heat target, mode selection, 20 °C hold and OFF/frost-protection quick buttons.
  Edits/polling/rendering do not send; buttons only send an explicit POST.
- Every manual command includes temporary_mode_mode=disabled to leave Boost/timer.
  Other own-device rules remain active, including window detection and remote
  setpoint linkage. Manual control does not implement the future HC window guard;
  an open window is displayed, but does not block an explicit manual test.
- Resolve active monitor binding and validate exact address/model/topic before a
  command: `zigbee/0xa4c1385b77eef48c/set`, QoS 1, retain=false via existing MQTT
  client, credentials, port and deployment policy. No arbitrary topic/raw payload.
- Explicit additive migration `064_radiator_manual_commands.sql` creates the
  separate durable `hc.radiator_manual_command` receipts table. hc_app has SELECT,
  INSERT, UPDATE but no DELETE; hc_lab SELECT only. Monitor config remains readonly
  and hypothetical events still require command_sent=false. No Context section is
  added, and no unrelated contexts are invalidated; frontend refreshes the radiator
  GET after POST and polls it every five seconds.
- Commit a UUID claim before MQTT. Same ID/payload returns its receipt with no
  send, including pending after a crash/restart; changed payload with same ID
  is 409. Claim failure cannot publish. HTTP requests serialize with receipt ticks.
- published means MQTT server acknowledged, never hardware execution. False/exception
  is unconfirmed because delivery may be ambiguous. No automatic retry or replay,
  including startup, reconnect, GET or tick. UI prevents overlapping double clicks,
  retains attempted ID after timeout, and reconciles via GET only. A new explicit
  click creates a new ID and supersedes prior unfinished receipts.
- The existing sole peripheral worker has an independent guarded manual-feedback
  callback. It compares the latest pending/published/unconfirmed command to later
  non-retained device-state receipt timestamps and requested values, including
  disabled temporary mode. All matching fields must be <=120 s old and nonfuture;
  a cached matching state cannot confirm. Receipt timeout after 120 s becomes
  unconfirmed; a subsequent fresh agreeing report can still mark observed.
- observed means subsequently received data agree. Zigbee2MQTT state may include
  cached or optimistic fields: this is not independent physical valve verification
  or proof of command causality. No radiator temperature is measured by this system.
  The UI keeps requested and reported values separate and shows this limitation.
- GET merges independent cached snapshots; no DB read, evaluation, publish or audit
  write. Manual snapshot >30 s old or a failed tick disables the controls. Twenty
  recent receipts survive backend restarts. No automatic restoration after a test.

Tests: `tests.test_radiator_manual_service`, `radiator-manual.test.mjs`, updated
monitor tests, and `maintenance/radiator-manual-20261109/lab_probe.py` cover allowlist,
claim-before-publish, broker/device distinction, duplicate/restart/crash, ambiguous
transport, retained/old/future feedback, later agreement, actual Flask POST/GET,
real restricted-role SQL and repeated migration on the original live enum/trigger
fixture. Tests publish to a stub only. Release overlays the deployed monitor images;
see `maintenance/radiator-manual-20261109/README.md` for local-root installation.

Protocol source: https://www.zigbee2mqtt.io/devices/TRV-ZBT.html (checked 2026-11-09).
