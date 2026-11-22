# Irrigation Domain Context

This file is the canonical AI-facing contract for the HomeControl irrigation
module.

## Latest verified status, 2026-11-15 — S13a

**ESP2.9.1-S13a is already OTA-deployed; Nano0.14-S11 is unchanged.**
Nano SoftwareSerial TX blocks RX; the previous ESP could transmit after an
ACK while the Nano was still sending trailing status frames. Actual-sketch
timed regression reproduces the old collision and excludes it after RX-idle /
TX-drain scheduling. Delayed hardware-buffered ACK continuations also survive.
151 firmware host checks and the ESP32 3.3.7 target build pass; 82 frozen
release file hashes. UART OTA did not restart shared services; the later
HC context fix restarted only the backend (see the follow-up below).

In the live normal window, ESP boot6c27083d uptime175→703 s had32→168
successful requests, zero retries/timeouts/failures/parse/checksum/fragments.
Five of five correlated resource queries completed:778 B free /706 B observed
minimum RAM,1143684 us observed maximum loop,3363 ms setup. Nano has356 B
flash headroom; it was not changed to add transport diagnostics.

On the confirmed unloaded bench (normal battery/DC–DC, solar simulator .39;
no pump/valve/level/rain hardware), live solar entry gates/confirmation,
CRC227/no-response226/recovery, four persisted mode/season combinations,
full NVS write/readback, and OTA while Modbus is missing passed. HC Winter
scheduler inhibition stayed unchanged even while Nano Summer was tested.
Actual Auto run/cooldown and running voltage hysteresis were NOT validated:
the first attempt could not establish stable observed pump running without
controlled level inputs; failed evidence is preserved. The later successful
bench run explicitly skips these cases. Do not treat policy permission as
proof of a running pump or simulated solar voltage as Nano ADC protection.

An intentional watchdog stall reset Nano17→18 with reason watchdog/code4,
preserving Manual/Winter and saved CRC1241/60411/49571. Four CONTROL_LEASE
retry/timeouts/failures during that deliberate stall are expected evidence;
post-recovery counts did not keep growing and there was no reset loop.
The command-to-received-new-boot interval was about26 s including startup
and transport, not a direct8–16 s hardware reset measurement.

Final ESP boot912f4331, Nano18, persisted Manual/Winter, pump0, valve_drive0,
OTA ready. Original solar policy disabled and exact settings now persisted:
max charge1000 mA, PV15000 mV, start12200/stop11800 mV, age180 s,
run1800/cooldown600/confirm20 s. Simulator original values restored.
Nano EEPROM was not rewritten; autonomous runtime zero-calibration dirty1
can coexist with unchanged savedCRC1241. Existing valve206/manualCONFLICT
remain unacknowledged without hardware evidence.

The owner explicitly deferred the physical120 s one-way UART break until
separate wiring is available. S13 physical acceptance remains open. A2 h
GET-only observation started17:04 CET (earliest finish19:04); intermittent
context HTTP404 read errors were observed, while received firmware samples
still showed stable boots/counters. Do not claim a completed clean long run.
Review its job state/results separately; do not restart shared services for it.
The captured404 body is `read_model_changed_during_build`: ReadModelCache
aborts after three invalidated builds, and the context route maps any failed
payload to404. Diagnose invalidation/build contention separately; preserve
the anti-stale guarantee instead of returning superseded data as fresh.

[Current evidence](../../firmware/irrigation/acceptance/s13-uart-20261115/README.md),
[next acceptance steps](../../firmware/irrigation/S13_LEZARAS.md),
[frozen release](../../firmware/irrigation/releases/s13a-uart-20261115/README.md).
Older S12/S10b sections below are historical context, not current firmware.

### HC context-race fix DEPLOYED and live verified

The owner installed the prepared backend package. Backend started16:56:13 UTC
(17:56 CET), image
`sha256:175f0b050c43e4d357df64f24302f2222b4cb40d10566c593bd2e294cb9f6dce`;
all five deployed source hashes match. Backend healthy; frontend/broker/ingest/
PostgreSQL images and start times unchanged. No device commands or firmware
restarts during verification.

117 targeted tests pass;191 irrigation tests include35 DB-dependent skips;
45 tests against the built image pass. Live verification:80/80 HTTP200, ok
payload and fresh ESP–Nano pairs over42.3 s;4 history builds with80 distinct
live projections. No404/503/read_model_changed_during_build. Pump0/valve_drive0,
Winter and persisted disabled solar policy preserved. Mode was verified
Manual/generation19 in78 reads and correctly stale/unknown in2 near session
renewal, then verified Manual again. Do not claim all80 mode reads verified:
the original probe's overstrict assertion failed and evidence is preserved.

Important separate S13 finding: the long observer saw timeout4→6 by16:50:29
UTC and7 by16:55:03, BEFORE this HC deployment. These are three unexplained
CONTROL_LEASE timeouts beyond the intentional watchdog4. The live HTTP probe
stayed at7, ESP912f4331/Nano18 unchanged and RX error counters zero. Do not
claim long UART stability or attribute these pre-deployment events to the
HC patch. The original long observer now includes an annotated, intentional
backend-maintenance window; full S13 and deferred physical tests remain open.

Live projection uses one monitor snapshot and no DB/actuator access on every
read. DB history keeps10 s TTL; MQTT observations no longer invalidate that
projected section's build. Explicit command/invalidate-all protection remains,
other sections still invalidate. Retryable build races map to503/Retry-After:1;
unknown section stays404. Initial non-root deployment was blocked by protected
env files; a root-helper approach was rejected and not run. The owner used the
standard sudo installer successfully; no deployment permission block remains.
[Live evidence](../../maintenance/irrigation-context-live-20261115/LIVE_VERIFICATION.md).

Owner acceptance,2026-11-15: the HC context-read fix is accepted and closed.
UART is to be observed further, potentially over a longer period; do not
treat the three recorded extra timeouts as a request for another immediate
firmware change or fault injection. Compare fresh samples within matching
boots, tracking successful requests, timeout deltas, liveness/ages and resets.
Last observed baseline remains timeout7, ESP912f4331/Nano18. This decision
does not claim the deferred physical S13 tests were performed, and it did
not start a new permanent monitor or24-hour test.
[Owner decision](../../maintenance/irrigation-context-live-20261115/USER_ACCEPTANCE.md).

Development-plan reconciliation,2026-11-15: S01–S12 planned software
functions have been implemented and deployed; S13 software and achievable
bench checks have been performed. The agreed feature-development round
has reached its end, with no next mandatory feature change assigned.
Open acceptance checkboxes also include deferred physical commissioning;
do not infer missing implementation from those alone. Continue UART
observation and later level/load/valve/power/protection/rain commissioning
and calibration. Full physical/long-run S13 acceptance remains distinct.


## Scope

The irrigation module controls and observes garden watering through:

- An ESP irrigation controller.
- A motorized valve.
- A pump state/current telemetry stream.
- A manual valve sensor/state.
- Tank level telemetry.
- Soil moisture sensors.
- A Zigbee rain sensor.
- OpenWeather observations and forecast snapshots.
- Legacy and V2 scheduler execution paths.
- A pilot/navigator rule engine that can recommend or apply watering duration.

## Physical model clarified by the owner, 2026-11-12

The owner-confirmed hardware and parameter reference is
[`firmware/irrigation/README.md`](../../firmware/irrigation/README.md).
The current implementation order and acceptance checklist across **Nano,
ESP and HC** is
[`firmware/irrigation/FEJLESZTESI_TERV.md`](../../firmware/irrigation/FEJLESZTESI_TERV.md).
Use its S01–S13 steps for development order; the older defect list retains
historical findings. Open policy decisions are tied to the relevant step,
not silently resolved by implementation defaults.
Keep these two processes distinct when interpreting or changing this domain:

- **IBC refill:** a pump transfers water from a cistern to four IBC tanks.
  Two inductive level sensors on top of one IBC provide the Nano's pump
  start/stop level signals. The Nano autonomously controls refill using
  these signals, its own battery-voltage measurement, and local protections.
  A user may also request a manual pump start through HC; Nano protections
  still apply. Restored battery voltage may allow an existing refill demand
  to resume under the Nano's other conditions, without a new watering
  schedule or a fresh tank-level cycle.
- **Drip watering:** a separate motorized valve releases water from the IBCs.
  HC's watering scheduler commands this valve through ESP/Nano. Watering
  start, duration and stop refer to valve operation, independently of refill.
- **Ultrasonic level:** the UH sensor reports only to HC and currently
  serves display purposes. It is not a control input for the pump or valve,
  and must not substitute for the Nano's inductive start/stop signals.
- **Solar-aware refill:** ESP reads the solar charge controller. Restricting
  refill to suitable sunshine is a separate battery-saving feature. Code
  already exists, including the HC solar pump scheduler, but the owner
  reports it has not been operationally tested. Do not describe its solar
  pump batches as drip-watering sessions or as confirmed working behavior.

Pump runtime protection is a refill limit, not watering duration. Explicit
manual OFF, a temporary low-voltage inhibit, and solar-permission loss have
different recovery semantics. IRR-01's hold on every remote pump OFF still
requires reconciliation with these distinctions and the actual start/stop
level signals before hardware acceptance. This clarification does not
change the published firmware release or supply missing hardware evidence.

### Planned pump modes and internal fallback, agreed 2026-11-12

The detailed development requirements are in the firmware README under
“Pumpavezérlési fejlesztési terv – Auto, Manual és belső Fallback, 2026-11-12”.
These are planned behavior, not a claim about the current implementation:

- HC exposes only **Auto** and **Manual** pump modes. The system must not
  automatically overwrite the user's selection. Fallback is an internal
  control state within Auto, not a third selectable mode. Manual must not
  switch to autonomous refill on communication loss.
- Use **120 seconds** as the communication-loss timeout design baseline,
  with coordinated Nano/ESP liveness checks. Local protections remain active
  independently of this timeout. Existing 60-second Nano minimum and
  40-second ESP online detection have not been changed.
- In Auto, Nano uses local Fallback after ESP loss is detected. On reconnection,
  reconcile fresh Nano state with ESP permission. A running refill continues
  without interruption if permitted, or stops if denied. Never reset the
  continuous pump-runtime safety counter during control handoff.
- Keep selected mode separate from observed control state. If ESP cannot hear
  Nano, report communication loss and expected Auto fallback, not confirmed
  current Nano state. If ESP itself is unavailable, HC reports that separately.
- Solar-permission rules remain undecided. Low charge current can occur with
  a full battery; the proposed 2 A start threshold was not adopted. Keep solar
  pauses distinct from explicit manual OFF cycle inhibition.
- Manual loss-of-link stop behavior and restart persistence of the selected
  mode still require specification. Valve watering deadlines remain separate.

### Additional Nano requirements, agreed 2026-11-12

The firmware README's “Nano – egyeztetett funkciók és fejlesztési követelmények”
section records the detailed contract and remaining decisions. These are plans:

- Neither Nano nor ESP gets a watering scheduler. HC owns normal watering
  timing; Nano gets a configurable maximum continuous valve-open timer
  (5 hours suggested, final value undecided), independent of HC connectivity.
- Low battery blocks new motorized openings while the running watering may
  finish until HC closes it or the local maximum expires. Closing energy and
  voltage recovery conditions still require definition and verification.
- An open parallel manual valve always blocks new motorized openings.
  A separate setting controls only automatic closure of an already open
  motorized valve when the manual valve opens, allowing simultaneous opening
  during tests. It does not bypass the new-opening block or safety time limit.
- Preserve measurements, calibration, fault acknowledgement and boot valve
  checks; reconcile boot motion with the new interlocks. Make all operating
  parameters adjustable/readable. Separate valve faults from pump faults.
- DS18B20 measures the pump-switching FET heatsink. Temperature protection
  therefore belongs to the pump; valve motor current protection is separate.
  Both need defined thresholds and recovery rules before activation.
- Persist Winter/Summer in Nano and apply it before pump enable on every
  startup. Winter blocks all pump starts including manual; measurement and
  telemetry continue. Winter valve motion and possible monthly exercise
  remain undecided; no such exercise is authorized for implementation yet.
- Add continuous hardware watchdog supervision tied to real main-loop
  progress, with bootloader compatibility, reset-cause reporting and
  low-voltage recovery testing. Current watchdog use is only commanded reboot.
- S03 reduced Nano static RAM from 1,850 to 674/2,048 bytes. The owner uploaded
  V0.6.1 successfully with the standard ATmega328P setting. First observed free/min
  RAM was 1293/1215 bytes, maximum completed loop 400016 us, setup 4060 ms; these
  are short bench observations, not exhaustive stack/ISR or watchdog acceptance.

### S04a communication increment, owner confirmed 2026-11-12

[`S04a release`](../../firmware/irrigation/releases/s04a-telemetry-20261112/README.md)
provides Nano 0.7-S04a and ESP 1.8-S04a plus an HC display package. The owner confirmed
both firmware versions, UART v2 and OTA ready in HC; full physical sensor/load tests remain open.
The historical upgrade order was ESP first, then Nano. Nano starts
with legacy telemetry and switches to fixed-order numeric STATUS/TELE only on a
compatible ESP's explicit PROTO request. ESP restores the existing MQTT field names.
Commands, ACK/ERR, events and configuration remain textual in this increment.
Nano static RAM stays 674 B; flash rises to 27616 B while both encodings coexist.

The Nano ID carries firmware, supported/active telemetry version, capabilities and
uptime. Uptime is not a unique Nano boot identity. Detected BOOT or decreasing uptime
invalidates prior observations, pending-command certainty and the config mirror;
priority stop intent is preserved for requeueing. Explicit invalidation packets use
`state_valid=false`, unknown/null physical state and negative source ages. The HC
must not interpret these as confirmed OFF/CLOSED. Gateway boot identity is included
but full end-to-end boot/session binding, duplicate execution protection and complete
HC source freshness are still S04b. Do not mark all S04 complete from the S04a tests.

### S04b requests and observations, owner accepted 2026-11-12

[Release](../../firmware/irrigation/releases/s04b-requests-20261112/README.md):
Nano 0.8-S04b / ESP 1.9-S04b plus HC backend/frontend images and resumable installer.
The owner accepted S04b; deployment state is active. No detailed new physical
measurements accompanied acceptance; prior bench/power-loss/long-run limits remain.
It was not deployed or uploaded by the agent. Upgrade **HC, ESP, then Nano**. New HC/ESP
support Nano 0.7; new Nano requires new ESP. Roll firmware back Nano first, then ESP;
restart ESP on a Nano-only downgrade (the running gateway rejects protocol downgrades).

- Numeric UART requests type9, accepted/error type6/7; exact boot/session/request/
  command/argument matching. Latest full request/result cached; retry never repeats
  actuation, calibration or EEPROM save. Older sequence rejects; changed content
  under the same id conflicts. A cached rejection remains rejected. New HC attempt
  is a new request; no durable MQTT-level deduplication is claimed.
- Nano boot journal is eight 8-byte records in EEPROM128–191, separate from existing
  config v3 at0 (compile-time size guard). One verified rotating record per startup;
  no writes for retries/session changes. Failed readback or exhausted counter leaves
  boot0 and protected commands disabled. Physical power-loss tests pending; total
  journal erase/corruption does not promise global boot uniqueness.
- Explicit type8 session handshake, monotonically increasing session, duplicate
  handshake preserves cache. Retired sessions never execute. No uint32 wrap reuse.
  Nano bound STATUS12/TELE13 adds boot/session/last request/sample millis. ESP rejects
  old boot, unbound data after modern negotiation, old sequence or old-request samples.
  Five-minute reanchoring estimates sample age; not a certified synchronized clock.
- HC sends UUIDs for valve open/close attempts. ESP reports sent vs accepted vs
  rejected/unknown; ACK always physical_confirmed=false. HC requires matching
  accepted UUID/action and current gateway/Nano boot, session and bound fresh sample
  before physical confirmation. MOVING_OPEN is not OPEN. Legacy confirmation keeps
  the existing conservative post-publish sample-time checks.
- UI expires each source independently, merges common physical fields from the newer
  usable sample and never uses database history as current valve/pump state. Fresh
  solar/tank data cannot refresh Nano. Unknown/offline/retained/old-connection data
  stays unknown. Priority OFF/CLOSE/STOP intents survive invalidation in correct slots.
- Nano flash29890/30720, static RAM724/2048 (remaining1324). Flash headroom830 B:
  S05 must compact remaining CFG/EVT before adding features. CFG/EVT/reason text and
  complete configuration/readback correlation remain S05; config calibration/schema,
  current pump/valve policies, OTA and solar logic otherwise preserved.
- 46 actual-sketch host checks, 3 equivalence/resource checks, 2 IDE1.8.19 builds,
  73 backend tests, 10 UI tests, 4 installer tests and actual-sketch MQTT→HC fixture pass.
  AVR/ESP target builds, targeted ASan/UBSan (leak checker unavailable under ptrace)
  and isolated image scope/import checks pass. Owner acceptance is recorded above; detailed independent physical measurements remain open.

### S05 complete configuration and persistent readback, owner accepted 2026-11-12

[Release](../../firmware/irrigation/releases/s05-config-20261112/README.md),
[parameter/EEPROM contract](../../firmware/irrigation/PARAMETEREK_ES_EEPROM.md).
Nano0.9-S05 / ESP2.0-S05: owner confirmed operation and accepted S05.
[Acceptance record](../../firmware/irrigation/acceptance/s05-20261112.md).
Reported HC line: `FW 2.0-S05 | Nano FW 0.9-S05 | UART v2 | CMD v3: ready | Uptime: 885 s | OTA: ready | Age: 19 s`.
No separate GET all 12/12, hardware EEPROM save/reset/readback or fault/long-run
results were supplied; do not infer them from the version line. Release artifacts
remain immutable. Work for today is finished; next development step is S06
persistent Winter and EEPROM schema, with boot/winter valve rules to agree first.

2026-11-13 S05 closure audit: all 158 release hashes and current sketch sources
match; 67 firmware host checks, 69 backend tests, 4 installer tests and both
Nano/ESP-to-HC fixtures pass. Running frontend matches S05; running backend is a
later independent image but both S05 irrigation modules match byte-for-byte.
Do not reapply the old installer over that newer backend. Initial observation
was offline; the owner then confirmed the powered bench and live data arrived.
**S05 CLOSED 2026-11-13:** actual HC API GET/LOAD/SET/SAVE, MQTT Nano reboot,
new session/bootstrap and HC GET pass. All 12 parameters verified; test changed
pump_start_debounce_ms 2000→2100 and retained it over Nano boot4→5 with saved
CRC30108. Original EEPROM words including calibration were restored exactly;
final saved CRC1241 equals original CRC1241. Runtime auto-zero remains unchanged.
No explicit pump/valve/mode/defaults/fault-reset commands were sent; reboot ran
existing valve homing. Disconnected valve endpoints cause CLOSE_TIMEOUT and
manual valve CONFLICT; those were not acknowledged or treated as S05 regressions.
Initial bench runner expected SAVE-specific persistence_verified on LOAD, then
queried too early during automatic post-reboot GET (explicit busy rejection).
Both runner assumptions corrected; prior logs retained, final full test PASS.
Actual EEPROM write-failure/power-cut and long-run tests were not performed.
[Closure evidence](../../firmware/irrigation/acceptance/s05-20261113/README.md).
S06 implementation follows below; S05 release remains unchanged.

### S07 watchdog UPLOADED/REAL BENCH PROBE PASS 2026-11-14

CURRENT STATUS supersedes preparation notes below. Owner reports FW2.2-S07 /
Nano0.11-S07 / UART2 CMD3 ready, OTA ready, WDT8s, Nano boot9, reset unknown.
Read-only live confirmed deployment active, persisted Winter generation3, pump0,
12/12 config savedCRC1241. Unknown initial reset is expected with cleared MCUSR.
Owner explicitly confirmed bench with no physical pump/valve connected. Refreshed
CFG_GET, then executed released test-watchdog.py --apply ONCE. PASS: Nano9→10,
reset_reason=watchdog/code4 (RAM cookie), ESP boot63cf06a9 unchanged, fresh bound
status and12/12 readback, savedCRC1241 and Winter generation3 retained, pump0,
OTA ready. No repeated injection. All evidence in acceptance/s07-20261114:
upload-observation.json, bench-result.json, README.md. Core S07 real stall/reset
and recovery are verified; longrun, repeated/brownout and interrupts-disabled
physical tests remain unperformed. Do not claim exact hardware reset latency from
context timestamps (script also waits for bootstrap/readback). Next is S08 with
flash compaction; not started. Release sources/manifests remain immutable.


Owner authorized S07 today. [Release](../../firmware/irrigation/releases/s07-watchdog-20261114/README.md),
[protocol](../../firmware/irrigation/releases/s07-watchdog-20261114/PROTOCOL.md).
Nano0.11-S07 / ESP2.2-S07. Early naked `.init3` disables inherited WDT before
runtime init; captures remaining MCUSR. Standard ATmega328P/Optiboot used by owner;
old-bootloader target compiles but WDT runtime recovery unsupported there.
8s interrupt+reset mode starts at setup entry, feed/rearm only after full setup
and complete loop. ISR records `.noinit` cookie+complement, no feed/EEPROM. Next
expiry resets nominal<=16s; interrupts-disabled hang may reset at8s with unknown
reason because bootloader clears flags. Requested reboot has distinct cookie.
Completed iterations clear unconsumed interrupt cookie; no false old-cause carryover.

Capability32 (total63), bound event15/type26 packs cause0..5, period8 and flags.
ESP validates boot/session/sequence/source age; reset/session invalidates old metadata.
New `nano_status.watchdog` and UI fresh-only WDT/boot/reset labels. Periodic watchdog
metadata does not replace last runtime/fault event. No EEPROM/schema/policy change.
Protected command16/arg0 deliberately stalls only persisted Winter/pump0/valve idle.
ESP system nano_watchdog_test and HC command of same name require explicit
confirm WATCHDOG_TEST; HC also requires fresh verified Winter. No UI probe button.
Bench helper `test-watchdog.py` defaults read-only; --apply is one explicit test,
checks Nano boot+1, watchdog reason, unchanged ESP boot/Winter/CRC/generation,
fresh12/12 and OTA. Never run before user uploads S07 and confirms idle bench.

87 actual-sketch host checks, 80 actual-candidate backend tests, 33 UI tests,
4 installer tests; IDE1.8.19 both targets and native AVR/ESP builds pass. Binary
AVR init/noinit/ISR/checkpoint audit and ASan/UBSan pass. Wire-delay setup model
4222ms excludes real MCU/EEPROM time, not physical WDT evidence. Nano30582/30720
flash (138 free), staticRAM814/2048 (1234 free). ESP1018799 flash, RAM55856.
S08 needs flash compaction first. Legacy priority fixture audit: same7 failures
on untouched S06 baseline/current (missing saved-season fixture); not counted passed.

Only backend irrigation_service and normalized frontend Irrigation change. Exact
current S06 baseline pinned; other app.py/unrelated working-tree changes excluded.
S07 package130 hashes and image IDs verified. sudo -n check asks local password;
no HC deployment or firmware flashing performed this turn. Not an auto-review
rejection. Full physical stall/reset, longrun and low-voltage recovery pending.
[Preflight](../../firmware/irrigation/acceptance/s07-preflight-20261114.md).

### S06 persistent Winter, OWNER ACCEPTED/CLOSED 2026-11-13

Current status supersedes the earlier pending-acceptance notes below: owner said
“akkor az s06 kész, holnap mehet az s07?” Accept S06 with the documented testing
limits; do not reopen it solely because earlier notes said pending. S07 continuous
Nano watchdog is the next development step, planned for2026-11-14; not started.
Owner suspects Wi-Fi association caused the ESP return delay; plausible, not proven.
Retain the missing physical outage-output measurement, separate HC/Nano reset and
manual-valve test limits; no unperformed tests are claimed passed. Inspect serial
logs if the reconnection delay recurs. Release sources/manifests stay immutable.

[Release and upload order](../../firmware/irrigation/releases/s06-winter-20261113/README.md),
[storage/protocol](../../firmware/irrigation/releases/s06-winter-20261113/PROTOCOL.md).
Nano0.10-S06 / ESP2.1-S06 uploaded by owner; HC deployment active. Owner allowed choosing the
development baseline: Winter on first migration or invalid/missing season.
Owner explicitly chose manual motor-valve control available in Winter; HC scheduler
disabled. Existing valve protections/homing remain, no automatic monthly movement.

- Records at192/448 carry full exact v3/54B parameters, season, generation, record
  CRC and final commit marker; legacy0..53 and boot journal128..191 remain intact.
  Two-byte Summer permit at704..705 is invalidated before Winter persistence and
  released only after verified Summer commit. Corrupted newest Winter cannot
  resurrect a previous Summer. Every torn-write byte tested; total inability to
  write is an explicit error and runtime remains inhibited.
- Season change preserves saved calibration/config and does not implicitly save
  unrelated runtime edits. Pump OFF and all demand paths are guarded locally.
- New capability16 and bound frame16, protected command15 (0 Winter/1 Summer/2 GET).
  Existing config count12 and exact bits unchanged. Duplicate command replies
  replay without another EEPROM write; stale boot/session state rejected.
- HC Winter profile disables automation before device request; Summer profile
  activates only after matching fresh persisted Nano evidence. Transitions serialized.
  No automatic Summer push on HC/ESP restart. UI displays desired HC and actual Nano
  separately; unknown/stale Nano state blocks new scheduled opens and solar batches.
- Prepared installer patches only backend/frontend plus backed-up Winter policy:
  manual=True, scheduled=False, solar=False, logging=True. Conditional compare-and-set
  and rollback preserve independent policy changes. No DB schema migration.
- Exact running backend baseline captured; only five intended backend modules
  change. The unrelated working-tree app.py backup_settings edit is excluded.
  Normalized frontend delta only Irrigation/HcAdmin. HC deployment is now active.
- 81 firmware checks, 77 actual-candidate backend tests, 27 UI tests, 6 installer tests;
  target builds and IDE1.8.19 both bootloader builds pass. Upload/live verification
  succeeded; deliberate reset/outage acceptance remains pending. S07 has not started.

S06 final package verification passed for 119 files and baseline/candidate image
fingerprints. Full `sudo -n ... check` could not start: password required; this is
OS authentication, not auto-review rejection. This was the historical preflight;
the owner subsequently deployed HC and uploaded both firmwares.
Nano final flash30292/30720, static RAM808/2048 (428 flash/1240 RAM remaining).
[Preflight record](../../firmware/irrigation/acceptance/s06-preflight-20261113.md).

Owner confirmed all code uploaded. Read-only live HC observation: ESP2.1-S06,
Nano0.10-S06, UART2/CMD3 session ready, OTA ready, Nano online/serial healthy.
HC Winter and fresh Nano stored Winter agree, persistence_verified=true, generation3,
operation confirmed, pump0. Post-upload config response complete/verified12/12,
saved CRC1241 unchanged (snapshot already265s old); runtime dirty from auto-zero
is not an EEPROM failure. Existing disconnected-bench valve timeout/manual conflict
remain. No restart/outage/physical valve test performed in this observation.
[Upload/live evidence](../../firmware/irrigation/acceptance/s06-20261113/README.md).

Subsequent common USB power-cycle PASS, owner reports both restarted. Read-only
HC at2026-11-13T21:09:48Z: ESP boot ba4a3194→26927dc9, Nano boot6→7;
firmwares unchanged, fresh epoch-matched telemetry, Winter stored/runtime and
persistence verified, generation3 unchanged, pump0. Fresh complete/verified12/12
configuration, EEPROM valid, savedCRC1241; auto-zero runtime dirty expected.
OTA ready and UART2/CMD3 session recovered. HC policy unchanged. Existing bench
valve timeout/manual conflict remain. No physical output measurement. Separate
ESP-only outage, HC restart and individual controller restart acceptance remain
open; do not call all S06 physical acceptance closed.
[USB restart evidence](../../firmware/irrigation/acceptance/s06-20261113/usb-restart-observation.json).

Subsequent ESP-only outage test NOT accepted yet: owner confirmed USB reconnected
and LED lit, but HC polls at21:15:26Z/21:15:52Z/21:16:41Z show no fresh return.
Last poll availability offline, diag244s/status243s old, old ESP boot26927dc9
and Nano boot7 are stale evidence. HC MQTT remains connected. Do not claim Nano
uptime/Winter/pump state during outage or successful reconnection from stale data.
Cause unknown; next ask owner to press ESP EN/RESET only (Nano stays powered),
then inspect fresh boot/telemetry. No firmware/config edits. Evidence in acceptance
esp-outage-observation.json, esp-outage-followup.json, esp-outage-led-confirmed.json.

At21:19:16Z owner asked to check again after EN/RESET instructions; exact physical
intervention not explicitly described. ESP online, new bootb880ee38, OTA ready;
Nano boot7 unchanged, fresh epoch-matched online/serial healthy status, CMD3
session1→2. Persisted/runtime Winter verified, generation3, pump0, fresh12/12
config CRC1241 retained. Initial diag still has startup Nano-offline, newer
nano_status confirms recovery; check next diag if needed. Connection return is
verified, but preceding multi-minute failure and unattended USB-reconnection
recovery remain unresolved. Do not close all outage acceptance or assert pump
output during outage. Evidence esp-return-observation.json.

- Capability bit8: CFG14, one exact 29-field boot/session/request-bound snapshot,
  schema3/count12, runtime revision/source/origin/dirty, saved-match/EEPROM-valid,
  runtime/saved CRC, twelve exact 32-bit parameter words and effective heartbeat.
  CRC verifies the 54-byte AVR v3 layout. Partial/wrong schema/count/value/CRC,
  old boot/session/request and duplicate transmission cannot complete or refresh it.
- SAVE reads back and byte-compares EEPROM before ACK. Failure is rejected and remains
  unsaved; cached retry does not write again. The original dated full config response
  is cached separately (70B) so automatic calibration between lost ACK and retry does
  not change earlier save evidence. New requests invalidate that reply cache.
- The existing automatic pump-current zero calibration still runs at startup/off-pump
  on the original three-second cadence. Changed runtime zero is now marked dirty,
  RUNTIME/origin3 and not saved. It never writes EEPROM. Saved CRC/validity survives
  reboot even when automatic calibration changes RAM again. UI is a last-read snapshot,
  not a continuous calibration stream; do not treat its values as an eternal state.
- EVT15 encodes all 25 event kinds/values with boot/session/time/cursor checks. A new
  heartbeat does not suppress an earlier STATUS query's resource events. Read-only
  requests no longer advance the physical sample barrier; mutating commands still do,
  and HC confirmation still requires a sample at/after its own physical request.
- ESP requires ACK plus full snapshot, and exact SET/readback or SAVE/LOAD persistent
  match. It retains last user result across internal GET. Missing readback times out
  unknown; recovery issues GET, never automatic SAVE. Actual Nano0.8 legacy data waits
  for all 15 fields and remains explicitly unverified. Generic queue rejection carries
  the rejected request's own UUID, including callback queue and pending UART paths.
- HC validates the unchanged 12 parameter ranges and supplies a new UUID per config
  operation. HTTP transport success is only sent. UI shows edited vs observed values,
  accepted/waiting/confirmed/rejected/unknown/mismatch phases, persistence evidence,
  current/saved CRC and configured/effective heartbeat. It reconstructs float32 bits
  from parameter_words to avoid ArduinoJson numeric rounding. Later edits are preserved
  across repeated confirmation. Default/load actions do not silently save EEPROM.
- EEPROM config is still exactly v3/54B at0; boot journal128–191 untouched. Both old
  and new AVR builds have 54B cfg. No migration or automatic save/erase. Single-copy
  interrupted-write limits remain. Future redundant records at192–447/448–703 are a
  proposal, not implemented; initial Winter/invalid-data/rollback rules require S06 decisions.
- Nano flash28910/30720 (980B freed vs S04b), static RAM789/2048 (1259B remaining;
  +65B vs S04b, primarily original reply caching). No new runtime minimum measured.
  Existing actuator/mode/solar/OTA policies preserved; continuous WDT remains S07.

Primary implementation:

- `infra/backend/irrigation_service.py`
- `infra/backend/api_route_modules.py`
- `infra/backend/app.py`
- `infra/backend/scheduler_service.py`
- `infra/db/001_irrigation_admin.sql`
- `infra/db/004_v2_irrigation_plan_shadow_backfill.sql`
- `infra/db/005_v2_irrigation_execution_shadow_backfill.sql`
- `infra/backend/tests/test_irrigation_service.py`

## Core Safety Principles

- HC starts share one transactional admission gate: an existing `starting`,
  `running` or unresolved `stop_failed` session prevents a new reservation.
  Physical manual observations retain their separate tracking role.
- A scheduled run must not start when the manual valve guard is blocked.
- A physical open/close command must be confirmed from live valve telemetry.
- Failed open confirmation leaves `stop_failed` uncertainty until close is
  confirmed; only then does an interrupted/unconfirmed start become `start_failed`.
- Failed stop confirmation results in `stop_failed`, and the schedule should not
  be marked stopped.
- A session that reports both motorized and manual valves as closed after a
  startup grace period is failed as `failed_no_watering`.
- Every session has a requested stop time and a hard safety stop time.
- Duration is clamped to `IRRIGATION_MANUAL_MAX_MINUTES`.
- Shadow/audit records must not publish device commands.

## Environment And Defaults

Configured in `infra/backend/app.py`:

- `IRRIGATION_DEVICE_ID`: default `esp-irrigation-1`
- `IRRIGATION_MANUAL_MAX_MINUTES`: default `180`
- `IRRIGATION_SNAPSHOT_CACHE_TTL`: default `10`
- `IRRIGATION_PILOT_CACHE_TTL`: default `300`
- `IRRIGATION_WEATHER_SUMMARY_CACHE_TTL`: default `300`
- `IRRIGATION_DAILY_SUMMARY_DAYS`: default `200`
- `IRRIGATION_DAILY_SUMMARY_REFRESH_SEC`: default `300`
- `IRRIGATION_SCHEDULER_POLL_SECONDS`: default `5`
- `IRRIGATION_STOP_CONFIRM_ATTEMPTS`: default `3`
- `IRRIGATION_STOP_REACTION_DELAY_SECONDS`: default `5`
- `IRRIGATION_STOP_CLOSED_DELAY_SECONDS`: default `30`
- `IRRIGATION_OPEN_CONFIRM_ATTEMPTS`: default `3`
- `IRRIGATION_OPEN_REACTION_DELAY_SECONDS`: default `5`
- `IRRIGATION_OPEN_READY_DELAY_SECONDS`: default `30`
- `IRRIGATION_VALVE_TELE_MAX_AGE_SECONDS`: default `25`
- `IRRIGATION_VALVE_STATUS_MAX_AGE_SECONDS`: default `70`
- `IRRIGATION_NANO_ONLINE_MAX_AGE_SECONDS`: default `40`
- `IRRIGATION_START_RECOVERY_GRACE_SECONDS`: default `120` (never shorter
  than the configured nominal OPEN confirmation window plus 30 seconds)
- `IRRIGATION_RECOVERY_RETRY_SECONDS`: default `60`
- `IRRIGATION_RECOVERY_MAX_ATTEMPTS`: default `3` additional automatic CLOSE
  slots per session, persisted across process restarts
- `OPENWEATHER_API_KEY`
- `OPENWEATHER_LAT`
- `OPENWEATHER_LON`
- `OPENWEATHER_UNITS`: default `metric`
- `OPENWEATHER_LANG`: default `hu`
- `OPENWEATHER_POLL_SECONDS`: default `3600`

V2 execution flags:

- `HC_V2_EXECUTION_ENABLED`
- `HC_V2_EXECUTION_ALLOW_IRRIGATION`
- scheduler mode must include irrigation publishing, such as
  `v2_execute_irrigation` or `v2_execute_all` depending on current schema/code.

## MQTT Topics

Command base:

```text
homecontrol/cmd/irrigation/{IRRIGATION_DEVICE_ID}
```

Command topics:

- `.../valve`
- `.../system`
- `.../mode`
- `.../pump`
- `.../config`

Telemetry topics:

- `homecontrol/tele/irrigation/{IRRIGATION_DEVICE_ID}/pump_metrics`
- `homecontrol/tele/irrigation/{IRRIGATION_DEVICE_ID}/nano_status`
- `homecontrol/tele/irrigation/{IRRIGATION_DEVICE_ID}/diag`
- `homecontrol/tele/irrigation/{IRRIGATION_DEVICE_ID}/nano_cfg`
- `homecontrol/tele/irrigation/{IRRIGATION_DEVICE_ID}/nano_event`
- `homecontrol/tele/irrigation/{IRRIGATION_DEVICE_ID}/solar`
- `homecontrol/stat/irrigation/{IRRIGATION_DEVICE_ID}/availability`
- `homecontrol/stat/irrigation/{IRRIGATION_DEVICE_ID}/cmd_ack`

Known Zigbee topics used by the irrigation read model:

- `zigbee/0xa4c13880b130079c`: tank level.
- `zigbee/0xa4c138479ed598c1`: rain sensor.
- `zigbee/0xa4c13844a0908898`: `Moisture_02`.
- `zigbee/0xa4c1382abf3f8730`: additional irrigation sensor currently read by
  the snapshot builder.

## Command Payloads

Open valve:

```json
{
  "cmd": "set",
  "value": "open",
  "source": "homecontrol-admin",
  "duration_minutes": 20
}
```

Close valve:

```json
{
  "cmd": "set",
  "value": "close",
  "reason": "manual_stop"
}
```

Stop command reasons in current code:

- `manual_stop`
- `manual_command`
- `auto_timeout`
- `schedule_stop`
- `v2_effective_stop`

Direct command names accepted by `/api/irrigation/command`:

- `valve_close`
- `valve_stop`
- `valve_home`
- `valve_status`
- `valve_cal_zero`
- `fault_reset`
- `diag_now`
- `nano_status_now`
- `ping`
- `mode_auto`
- `mode_manual`
- `pump_on`
- `pump_off`
- `nano_get`
- `nano_save`
- `nano_load`
- `nano_defaults`

Nano config command:

```json
{
  "cmd": "nano_set",
  "key": "...",
  "value": "..."
}
```

## API Endpoints

Mutation endpoints:

- `POST /api/irrigation/manual/start`
- `POST /api/irrigation/manual/stop`
- `POST /api/irrigation/command`
- `POST /api/irrigation/nano-config`
- `POST /api/irrigation/schedules`
- `PUT /api/irrigation/schedules/<schedule_id>`
- `DELETE /api/irrigation/schedules/<schedule_id>`
- `PUT /api/irrigation/pilot/config`
- `POST /api/irrigation/pilot/evaluate`
- `POST /api/irrigation/weather/fetch`

Read endpoints:

- `GET /api/context/irrigation`
- `GET /api/context/irrigation_pilot`
- `GET /api/context/irrigation_statistics`
- `GET /api/irrigation/state`
- `GET /api/irrigation/pilot`
- `GET /api/irrigation/statistics`

Mutation responses should return a `context.read_after` hint for the affected
sections.

## Database Objects

Important durable tables:

- `hc.irrigation_manual_session`
- `hc.irrigation_schedule`
- `hc.irrigation_pilot_config`
- `hc.irrigation_pilot_decision`
- `hc.weather_observation`
- `hc.event`
- `hc.plan`
- `hc.execution`

Summary/cache tables created by `IrrigationService.ensure_summary_schema()`:

- `hc.irrigation_daily_energy_summary`
- `hc.irrigation_pump_daily_summary`
- `hc.irrigation_solar_daily_summary`
- `hc.irrigation_tank_daily_summary`
- `hc.irrigation_controller_temp_daily_summary`

Important views referenced by the service:

- `hc.irrigation_daily_energy`
- `hc.irrigation_pump_daily`
- `hc.irrigation_solar_daily`
- `hc.irrigation_tank_daily`
- `hc.irrigation_controller_temp_daily`
- `hc.irrigation_session_stats`

Tank statistics:

- `/api/irrigation/statistics` filters isolated upward tank level spikes from
  the chart series. A sample is treated as a spike when it jumps at least 20
  percentage points above both nearby samples, the nearby samples are within 8
  percentage points of each other, and both gaps are at most 20 minutes.
- Filtered tank samples keep `level_percent_raw` for diagnostics and expose
  `level_percent=null`, so charts bridge the bad point without deleting raw
  measurements.

## Session Lifecycle

Statuses currently used:

- `starting`: row inserted, open command is being confirmed.
- `running`: open command confirmed.
- `stopped`: manually stopped with successful close confirmation.
- `auto_stopped`: automatically stopped with successful close confirmation.
- `stop_failed`: physical result is uncertain (failed close or unconfirmed start).
- `start_failed`: historical failed start, or interrupted/unconfirmed start
  whose motorized valve was subsequently confirmed closed during recovery.
- `failed_no_watering`: controller accepted/start session exists, but physical
  telemetry indicates no watering after the grace period.

Manual start flow:

1. Clamp requested `duration_minutes` to `1..IRRIGATION_MANUAL_MAX_MINUTES`.
2. Initialize recovery before admission. Reject with HTTP `409` if a `running`,
   `starting` or `stop_failed` session exists, or recovery has not cleared its
   local interlock. DB failure cannot permit a new start.
3. Atomically recheck active sessions and insert `hc.irrigation_manual_session`
   with status `starting`. A concurrent loser returns HTTP `409` without OPEN.
4. After the reservation transaction commits, publish open and confirm valve
   state. DB exceptions or an unknown commit result do not authorize OPEN.
5. On confirmation, update session to `running`, store confirmation details, and
   invalidate `irrigation`.
6. On failure, keep uncertainty as `stop_failed`, store the failed start and
   recovery origin, and return HTTP `502`. Recovery may close it later; it must
   not reopen it. A late result cannot overwrite a session already reconciled;
   losing the conditional `starting → running` update returns HTTP `409`.

Manual stop flow:

1. If no `session_id` is provided, use the latest non-`physical_manual` session
   with `running`, `starting` or `stop_failed` status.
2. Return HTTP `404` if no running session exists.
3. Publish close command with reason `manual_stop`.
4. On confirmation, status becomes `stopped`.
5. On failure, status becomes `stop_failed`.
6. Invalidate `irrigation`.

Safety worker behavior:

- A single `irrigation-safety` worker performs stop supervision separately
  from the single serial `scheduler` worker that can wait for opening.
- Each safety callback has its own exception boundary. V2 effective-stop
  checks run first to preserve their stop policy/reason, then generic overdue
  sessions, then no-water detection. An exception in one does not skip the rest.
- `stop_overdue_sessions()` closes sessions whose `requested_stop_at` or
  `safety_stop_at` has passed.
- `fail_sessions_without_physical_watering()` marks old running sessions as
  `failed_no_watering` when both motorized and manual valves are reported
  closed.

Before these callbacks, the safety pass runs session recovery with its own
exception boundary. Recovery never issues OPEN. It is independent of the V2
domain flag, schedule weekday/date and seasonal start permissions.

## Session Recovery (HC-03)

On first service use after process start, persisted non-`physical_manual`
`starting` rows are classified as uncertain `stop_failed` rows before new HC
starts can pass. Existing retry counts are retained. The periodic pass also
classifies a `starting` row when its configurable grace expires or its requested
or safety stop deadline has passed. Young starts retain their existing window;
no automatic `starting → running` recovery or OPEN replay exists.

The existing `stop_payload.recovery` JSON stores origin status, reserved attempt
count, last/next attempt time, state and last message. No new schema or runtime
DDL is required. A conditional row UPDATE commits a slot and the next eligible
DB time before MQTT. At most one physical recovery attempt runs in a safety
pass, and that attempt allows exactly one CLOSE publish. The default budget is
three additional recovery slots; a crash before publish still spends its slot.
Normal/manual close attempts use their existing limits and do not reset this
automatic budget. This recovery claim is separate from HC-04 start admission.

Close success still needs HC-01's fresh, non-retained current-connection Nano
sample. A later fresh CLOSED observed after this recovery instance began
tracking the session may settle uncertainty without another command, including
during backoff or after budget exhaustion. Cached/retained/disconnected CLOSED
cannot. A failed or lost DB result commit leaves uncertainty and the spent
budget intact; a subsequent pass can reconcile it. Concurrent recovery claims
compare the previous recovery JSON and DB deadline, and cannot spend the same
slot twice.

Recovered failed closes become `auto_stopped`. Interrupted starts become
`start_failed` with a confirmed close in `stop_payload`, rather than being
reported as successful watering. Conditional final writes cannot overwrite an
explicit stop or newer recovery result. `physical_manual` records are excluded
from recovery classification, claims, final writes and status display.

After exhaustion the row stays `stop_failed`, blocks starts and requires
operator attention. It can still settle on fresh CLOSED or an explicit manual
close; the automatic budget never silently renews on restart. No historical
terminal `start_failed` records are blindly reclassified. With the safety
worker disabled, initial admission still scans/classifies persisted starts,
but automatic recovery needs the worker; manual close remains available.

The `session_recovery` read payload lists all unresolved sessions, including
ones outside the ten-row recent history: ID, status, age, reserved count,
next eligible time and attention/error. The irrigation page displays these
values and session error details. Read payload construction does not execute
recovery. The local interlock may conservatively remain set until the next
successful safety scan after the last row is resolved.

The initial stop-check pass precedes scheduler work. Both workers use
`IRRIGATION_SCHEDULER_POLL_SECONDS` (default 5 seconds, minimum 1), sleeping
after their respective passes; opening waits do not delay the safety worker.
The check interval also includes that worker's own DB/confirmation work.
This is not a hard physical-close deadline when DB, transport or a prior stop
is blocked. Solar-pump scheduling remains in its existing mixed start/stop
tick on the scheduler worker.

Process-local valve command ordering (HC-02):

- A close or raw manual `valve_stop` immediately invalidates pending OPEN
  confirmations/retries before waiting for any in-flight publication.
- Manual and V2 starts capture this generation before DB preparation, so a
  request already being prepared when stop arrives cannot publish afterwards.
  A request admitted during a pending stop also remains invalid after it ends.
- OPEN/CLOSE publication calls are ordered by a shared publication-only lock;
  opening reaction/ready waits hold no publication lock.
- A pending close blocks new OPEN publications until its confirmation ends.
  Concurrent close operations are serialized for this one physical valve.
- The old OPEN returns failed confirmation with `blocked_by=stop_request`
  after its current wait/observation returns; it cannot retry or accept a
  late OPEN result after cancellation. Existing 5/30-second waits, retry
  counts and fresh physical confirmation requirements are retained.
- The in-flight publication itself is not preempted. A stuck transport call
  can still delay the following CLOSE; DB/transport timeouts and physical
  failsafe behavior require their separate checks.

This command ordering is confined to one service/process. HC-04 supplies the
separate DB admission below; neither makes DB/physical completion atomic.
HC-03 adds the uncertain-session lifecycle while retaining publication order.

## Atomic Start Admission (HC-04)

`IrrigationSessionAdmission.reserve()` is shared by manual and V2 scheduled
starts. The unreachable legacy executor was removed in [HC-20](../hc-20-repair.md).
Admission uses a fresh connection and one short
READ COMMITTED transaction: acquire a SHARE ROW EXCLUSIVE lock on the session
table, recheck `starting`/`running`/`stop_failed`, and insert a `starting` row.
Reads remain available; session writers are serialized during this transaction.
The recheck gets a new snapshot after the lock wait, including a physical
manual observation committed while admission waited.

For scheduled starts, eligibility (active/day/window/not started today) is
rechecked and `last_started_on` updated in the same transaction as insertion.
The caller's preliminary SELECT and rule evaluation are preparation only.
A losing reservation sends no OPEN, consumes no schedule day and reports no
confirmed execution. Even after the first session closes, an already-prepared
request cannot start the same schedule again on that DB-local date. The pilot
skip/audit path is unchanged and remains outside this reservation transaction.

The transaction commits before MQTT, confirmation waits or audit writes.
Local PostgreSQL lock/statement timeouts are 2/5 seconds, scoped to admission;
errors fail closed and roll back both the session and schedule day. If the
commit happened but its response was lost, no OPEN is authorized. The retained
`starting` row blocks further admission and HC-03 can reconcile it using CLOSE.
A missing admission dependency also fails closed. No runtime DDL or migration
is required, and pre-existing duplicates are preserved while blocking starts.

Active `physical_manual` observations still block HC admission, but they are
never created/reclassified by this gate. Ingest can record physical activity
alongside an HC session; this is not a second HC command owner. A manual API
request cannot claim the reserved `physical_manual` origin. The ingest tracking
logic and recovery exclusions are unchanged.

This is a cooperative application transaction, not a database uniqueness
constraint for arbitrary SQL writers. All HC insert paths use it; mixed old/new
controllers and uncoordinated SQL writes are not supported. Keep one active
backend: HC-02 command ordering, HC-03 startup recovery and scheduler workers
are not distributed ownership mechanisms. Removing the legacy executor does
not change admission, audit-chain recovery or I/O/worker deadline behavior.

## Valve Confirmation

Live valve state is read directly from the MQTT monitor snapshot, using:

- `pump_metrics`
- `esp_nano_status`

Firmware timing supplied and verified by the operator on 2026-10-22: Nano
STATUS every 30 seconds, TELE every 10 seconds when enabled by Nano
configuration, UART offline timeout 40 seconds, and 250 ms TX silence after
a Nano command. Events and commands can also produce messages. ESP MQTT
publication is event driven and can repeat an older Nano sample.

Freshness and command waits are independent:

- TELE sample age is `pump_metrics.last_tele_sec_ago` plus elapsed time since
  MQTT receipt; its initial configurable limit is 25 seconds.
- STATUS sample age is `nano_status.last_status_sec_ago` plus elapsed time
  since MQTT receipt; its initial configurable limit is 70 seconds.
- Elapsed time uses a monotonic clock. MQTT wall-clock `timestamp` remains
  receipt metadata, not device sampling time. Repeating an old Nano sample
  with a new MQTT timestamp does not reset its sample age.
- Missing TELE is reported as unavailable (`tele_fresh=null`), and does not
  prevent use of valid STATUS feedback. Missing/invalid source-age fields
  cannot establish freshness.
- Nano liveness comes only from `nano_status.online`, independently of the
  two sample-age checks. A non-retained flag received on the current monitor
  connection is trusted for at most 40 seconds by default. An old `true`
  becomes unknown. `pump_metrics` and diagnostic flags cannot establish
  liveness. A fresh STATUS sample may coexist with unknown/offline Nano
  liveness; a fresh online flag may coexist with an old STATUS sample.
- Confirmation requires the monitor connected, Nano online, a non-retained
  sample from the current monitor connection, and an acceptable source age.
  It must prove sampling after the start of the current publish attempt.
  Since `*_sec_ago` counters have second resolution, proof uses
  `received_monotonic - source_age - 1 second > command_started_monotonic`.
  An immediate age-zero republication alone is insufficient; later fresh
  feedback can confirm within the existing wait. A retry gets a new boundary.
- The freshest eligible Nano sample wins per field, rather than a fixed
  preference for `pump_metrics`. Confirmation details preserve topic,
  receipt/source age, connection generation, and rejection reason.

Open confirmation:

- success if motorized valve is exactly `OPEN`;
- reaction is considered seen for `OPEN`, `OPENING`, `BETWEEN`, `MOVING_OPEN`,
  or eligible current above `0.01 A`;
- each attempt publishes the command, waits the configured reaction/ready
  delays, and records observed states.

Close confirmation:

- success if motorized valve is exactly `CLOSED`;
- reaction is considered seen if valve text indicates closed/closing or current
  is above `0.01 A`;
- each attempt publishes the command, waits the configured reaction/closed
  delays, and records observed states.

The initial 25/70/40-second freshness limits must be reviewed against measured
live delays. They do not change the existing 5/30-second reaction/final waits
or retry counts. Missing/stale feedback returns failed confirmation through
the existing API/session status handling; close publication remains available
while disconnected or Nano liveness is unknown. No-water session failure also
requires fresh samples of both valves acquired after that session started.

Manual valve guard:

- Reads latest `manual_valve_state` from the ESP irrigation entity.
- Blocks scheduled starts when state contains `OPEN`, `OPENING`, `BETWEEN`, or
  `MOVING`.
- Does not block when state contains `CLOSED`.

## Schedule Rules

`hc.irrigation_schedule` can have multiple rows per weekday, so one day can
contain several independent watering windows, for example evening and dawn:

- `day_of_week` is `0..6`.
- The code maps current day using `extract(isodow from now())::int - 1`, so
  Monday is `0` and Sunday is `6`.
- `start_time` must be before `stop_time`.
- Active schedules are eligible only on their configured day.
- A schedule starts only when local time is within `[start_time, stop_time)`.
- `last_started_on` prevents repeated starts on the same date per schedule row.
- `last_stopped_on` prevents repeated stop handling on the same date per
  schedule row.
- Updating today's active schedule resets `last_started_on` and
  `last_stopped_on` when start/stop/active values changed.
- The UI keeps at least one row per weekday; extra windows can be added and
  deleted.

Schedule status values emitted by `fetch_schedules()`:

- `due_now`
- `attempted_today`
- `done_today`
- `armed_today`
- `armed`
- `disabled`

Scheduled start (the active V2 path):

1. `scheduler_tick()` checks the V2 `irrigation` publish-domain gate, then calls
   `run_v2_due_schedules()` and the separate solar-pump tick. Stop supervision
   runs on the safety worker, independently of opening waits.
2. `run_v2_due_schedules()` checks the physical manual-valve guard, then selects
   due active rows ordered by `start_time, id`.
3. `start_v2_scheduled_session()` checks seasonal `scheduled_watering` capability,
   initializes session recovery and refuses unresolved starts/stops. Its schedule
   SELECT excludes `starting`, `running` and `stop_failed` sessions.
4. It evaluates the existing pilot rules. In `navigator` mode the scheduled
   duration is authoritative; the recommendation does not change it and this
   path does not create the former `navigator_only` execution log.
5. In `pilot` mode, `final_duration <= 0` logs `v2_skipped`, consumes the schedule
   day and marks the V2 open execution skipped with no reservation or OPEN.
6. Otherwise the duration is bounded by the existing `manual_max_minutes`.
   HC-04 atomically rechecks eligibility, consumes `last_started_on` and inserts
   a `starting` session before OPEN. A losing/failed reservation authorizes no
   command and consumes no day. The session uses `started_by = 'v2_scheduler'`.
7. OPEN carries the unchanged scheduler/pilot command payload. The stored
   session additionally records `hc_executor`, rule information and `stop_policy`.
   Navigator uses `schedule_stop_event`; pilot uses `v2_rule_effective_stop`.
   The effective deadline is the admitted session's `requested_stop_at`; pilot
   duration may differ from the original schedule window.
8. Fresh physical confirmation conditionally changes `starting` to `running`
   and marks V2 execution confirmed. Failed opening leaves `stop_failed`
   uncertainty and blocks further starts for recovery; it is not successful
   watering. MQTT publication and physical completion are separate evidence.

Scheduled stop:

- `scheduler_stop_tick()` applies the V2 domain gate and invokes
  `stop_v2_due_schedules()`. The generic safety/recovery passes remain separate.
- For an active schedule started today and not stopped today, V2 selects today's
  matching `v2_scheduler` session. Its `requested_stop_at` is authoritative;
  the original `stop_time` is only the fallback when no matching session exists.
- A due `running` session closes with reason `v2_effective_stop`; execution is
  confirmed only after successful close confirmation. Failed close does not
  consume `last_stopped_on`.
- A `stop_failed` session is not marked stopped. Already `stopped`/`auto_stopped`
  sessions, or the due no-session fallback, may mark the schedule day stopped.
- The three unreachable legacy executor methods are absent from current source.
  Historical `scheduler`/`pilot` sessions, SQL migrations, history/read APIs,
  manual controls and the separate solar-pump scheduler remain available.
  Generic overdue/no-water/recovery rules are unchanged by this removal.

## Pilot And Navigator

Pilot config fields:

- `mode`: `navigator` or `pilot`
- `base_duration_minutes`
- `rain_24h_threshold_mm`
- `forecast_rain_threshold_mm`
- `pop_threshold_percent`
- `heat_threshold_c`
- `heat_correction_percent`
- `cold_threshold_c`
- `cold_correction_percent`
- `soil_moisture_enabled`
- `soil_sensor_topic_base`: default `zigbee/0xa4c13844a0908898` (`Moisture_02`)
- `soil_wet_skip_threshold_percent`
- `soil_dry_threshold_percent`
- `soil_dry_correction_percent`
- `soil_sample_max_age_hours`

Modes:

- `navigator`: calculate a recommendation, but do not change scheduled watering
  duration. Explicit evaluation can log a decision; V2 start does not add the
  removed legacy `navigator_only` execution log.
- `pilot`: apply the calculated `final_duration`; may skip watering.

Analysis rule for AI:

- Always connect `irrigation.schedules`, `irrigation.sessions` or
  `irrigation.analysis.cycles`, `irrigation_pilot`, and `scheduler` when
  explaining watering behavior.
- `irrigation_pilot.config.mode` tells whether active rules are advisory
  (`navigator`) or execution-affecting (`pilot`).
- Active pilot rules are visible in `recommendation.triggered_rules`,
  `latest_decision.triggered_rules`, `today_decision.triggered_rules`, and the
  corresponding `reason`.
- `execution_status` tells how far the decision got: recommendation only,
  skipped, command confirmed, start failed, stop failed, completed, and so on.
- `scheduler.engine.publish_domains` and `scheduler.engine.command_owner` tell
  whether V2 may actually publish irrigation commands.
- Session `start_payload` may contain `pilot_final_duration`,
  `pilot_triggered_rules`, `pilot_reason`, `hc_executor`, and `stop_policy`;
  use these to link a concrete watering cycle back to scheduler/pilot intent.
- Do not say "the pilot watered" only because a recommendation exists. In
  `navigator` mode the recommendation is advisory; real watering still follows
  schedule duration unless another command path is present.

Base duration source:

- Scheduler execution passes the schedule duration as `base_duration`.
- Manual pilot evaluation uses the nearest active schedule if available.
- If no active schedule is available, it falls back to
  `base_duration_minutes`.

Rule order:

1. If rain in the last 24 hours is greater than
   `rain_24h_threshold_mm`, set `final_duration = 0` and trigger
   `rain_skip`.
2. Else if precipitation probability is greater than
   `pop_threshold_percent` and forecast rain is greater than
   `forecast_rain_threshold_mm`, set `final_duration = 0` and trigger
   `forecast_skip`.
3. Else if enabled `Moisture_02` soil moisture is fresh and greater than
   `soil_wet_skip_threshold_percent`, set `final_duration = 0` and trigger
   `soil_wet_skip`.
4. Else if enabled `Moisture_02` soil moisture is fresh and less than
   `soil_dry_threshold_percent`, apply `soil_dry_correction_percent` and
   trigger `soil_dry_increase`.
5. Else if expected temperature is greater than `heat_threshold_c`, apply
   `heat_correction_percent` and trigger `heat_increase`.
6. Else if expected temperature is less than `cold_threshold_c`, apply
   `cold_correction_percent` and trigger `cold_decrease`.
7. Else keep the base duration unchanged.

Comparison operators are strict `>` and `<`, not inclusive.

Duration corrections are rounded with Python `round()` and then clamped to at
least `1` minute. Skip rules are the only normal path to `0`.

Weather snapshot inputs:

- OpenWeather current/forecast observations.
- Aggregated rain over the last 24 hours.
- Outdoor local temperature/humidity sensor named `Udvar`.
- Zigbee rain sensor wet/dry, last wet timestamp, battery, and link quality.
- Garden soil moisture from `Moisture_02`, including latest percentage,
  sample age, and 24h min/avg/max. Stale samples are logged but ignored.

Pilot decision execution statuses currently used:

- `not_executed`
- `manual_evaluation`
- `navigator_only`
- `skipped`
- `command_sent`
- `command_confirmed`
- `completed`
- `stop_failed`
- `no_physical_watering`
- `start_failed`
- `v2_skipped`
- `v2_command_confirmed`
- `v2_start_failed`

## V2 Irrigation Execution

V2 scheduler audit creates `hc.event`, `hc.plan`, and `hc.execution` rows.
Shadow/audit rows use `side_effects: false` and must not publish commands.

V2 execution path:

- `IrrigationService.scheduler_tick()` only runs when the scheduler engine
  includes `irrigation` in `publish_domains`; it runs due starts and the
  existing solar-pump tick on the scheduler worker.
- `scheduler_stop_tick()` applies the same V2 domain gate and runs only
  `stop_v2_due_schedules()` on the safety worker. Generic overdue-session
  supervision remains available independently of the V2 domain gate.
- `run_v2_due_schedules()` checks the physical manual-valve guard and selects
  eligible schedules by local weekday/window and per-date markers. It is the
  sole scheduled-start dispatcher; no legacy executor remains.
- `start_v2_scheduled_session()` creates sessions with
  `started_by = 'v2_scheduler'`.
- V2 uses a single effective stop policy.
- In `pilot` mode, the effective stop time is based on `final_duration`.
- In `navigator` mode, the scheduled duration remains authoritative.
- V2 stop uses `requested_stop_at` for sessions created by `v2_scheduler` and
  publishes close with reason `v2_effective_stop`.

`stop_policy` fields:

- `stop_authority`
- `scheduled_start`
- `scheduled_stop`
- `scheduled_duration_minutes`
- `effective_duration_minutes`
- `effective_stop_at`
- `rule_engine_mode`
- `rule_engine_reason`
- `triggered_rules`
- `legacy_requested_stop_at_is_diagnostic`

Preflight checks for irrigation include:

- scheduler mode requests irrigation execution;
- V2 execution feature flag enabled;
- irrigation publish flag enabled;
- database connectivity;
- MQTT connectivity;
- manual valve guard not blocked;
- no active irrigation session;
- recent V2 audit chains available and matching when possible;
- historical stop timing drift warnings.

## Context Payload

`GET /api/context/irrigation` includes:

- `manual_max_minutes`
- `live`
- `latest`
- `soil_moisture_24h`
- `sessions`
- `session_stats`
- `scheduler_guard`
- `schedules`
- `energy_daily`
- `pump_daily`
- `solar_daily`
- `temp_daily`
- `tank_daily`

`GET /api/context/irrigation_pilot` includes:

- `config`
- `weather`
- `recommendation`
- `latest_decision`
- `today_decision`
- last 50 `decisions`

`GET /api/context/ai/summary` includes a compact `irrigation_pilot` block with:

- `config`
- `recommendation`
- `latest_decision`
- `today_decision`

This compact block is the preferred source for answering "which active
scheduler/pilot rules affected watering?" questions.

`GET /api/context/irrigation_statistics` includes:

- `tank_24h`
- `soil_moisture_24h`
- `tank_daily`
- `pump_daily`
- `solar_daily`
- `temp_daily`
- recent session statistics

## Editing Guidance

- If you change session lifecycle, update tests for start, stop, failed open,
  failed close, and no-physical-watering behavior.
- If you change scheduler timing, test one-run-per-day and stop marking rules.
- If you change pilot rules, test rule precedence and threshold equality.
- If you add an MQTT command, document topic, payload, and context invalidation.
- If you add telemetry, register metrics and decide whether it belongs in
  `latest`, daily summaries, `irrigation_statistics`, or `irrigation_pilot`.
- If you change V2 behavior, verify shadow records still have no side effects
  unless V2 publish flags explicitly allow execution.

S06 recovery follow-up21:20:02Z: fresh diag now also Nano online/serial healthy,
same ESPb880ee38/Nano7, Winter verified, pump0, OTA ready. Evidence
acceptance/s06-20261113/esp-return-followup.json. No further restart performed.


## S10b deployed solar policy (2026-11-15)

ESP 2.8-S10b owns local Auto permission; Nano 0.14-S11 unchanged. Deployed
and live GET readback verified; policy disabled, NVS save and simulator/physical
acceptance pending. 71 live HC file hashes matched. Six fresh paired samples
with unchanged boots; UART fail/retry/timeout4->6 means S13-05 remains open.
Evidence: firmware/irrigation/acceptance/s10b-20261115/README.md. See firmware/irrigation/SOLAR_AKKUKIMELO_S10B.md.
Default disabled; NVS authoritative; HC never pushes settings on startup.
The old HC batch ON/OFF executor remains retired. PUT solar-pump/config now
forwards the full versioned ESP settings after trusted fresh readback; UUID
and exact persisted settings/CRC/current boot confirm save. Existing solar
telemetry carries policy; no new ACL, ingest or schema change. Defaults 1A
maximum entry charge, PV>=15V, start battery>=12.2V, stop<11.8V, 20s entry
qualification, actual Auto running<=30min then10min pause from observed stop.
Nano local runtime and protections remain first authority; Manual untouched.
Solar absent/stale permits Nano protection-based operation, still subject to
cycle pause; known insufficient PV denies Auto. ESP reboot starts full pause
when policy/cycle enabled. Nano/ESP 120s Fallback unchanged; S13 serial timeout
issues and physical acceptance remain open.
