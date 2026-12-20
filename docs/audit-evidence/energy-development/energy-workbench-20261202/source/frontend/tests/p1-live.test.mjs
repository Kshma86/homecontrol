import assert from "node:assert/strict";
import { test } from "node:test";
import { appendLiveSample, estimatedPhasePower, LIVE_WINDOW_MS, liveLinePath, readLiveHistory, mergeLiveHistory, DEFAULT_HIDDEN_SERIES } from "../src/features/utility/p1LiveModel.mjs";

const now = Date.parse("2026-11-16T14:00:00Z");
const field = (key, value, extra = {}) => ({ key: `instantaneous_power_${key}`, value, unit: "kW", status: "received", ...extra });
const sample = (ts = now, rows = [field("import", "1.234"), field("export", "0")], extra = {}) => ({
  status: "received", retained: false, received_at: new Date(ts).toISOString(), rows, ...extra,
});

test("live power uses the instantaneous kW fields, with zero distinct from missing", () => {
  const [point] = appendLiveSample([], sample(), now);
  const { provenance, ...measurements } = point;
  assert.equal(provenance.origin, "unknown");
  assert.deepEqual(measurements, { ts: now, import: 1.234, export: 0, l1: null, l2: null, l3: null,
    current_l1: null, current_l2: null, current_l3: null });
  for (const bad of [null, "", "bad", true, "Infinity", "-1"])
    assert.equal(appendLiveSample([], sample(now, [field("import", bad)]), now)[0].import, null);
  assert.equal(appendLiveSample([], sample(now, [field("import", "1234", { unit: "W" })]), now)[0].import, null);
  assert.equal(appendLiveSample([], sample(now, [field("import", "1", { status: "invalid" })]), now)[0].import, null);
});

test("repeat HTTP snapshots do not fabricate samples; equal values in a new MQTT message do", () => {
  const first = appendLiveSample([], sample(), now);
  assert.deepEqual(appendLiveSample(first, sample(), now + 10000), first);
  const second = appendLiveSample(first, sample(now + 15000), now + 15000);
  assert.equal(second.length, 2);
  assert.equal(second[1].import, first[0].import);
  assert.deepEqual(appendLiveSample(second, sample(now + 5000), now + 20000), second);
});

test("retained, disconnected, malformed and old receipts cannot enter the live curve", () => {
  for (const status of ["retained", "stale", "unavailable", "waiting", "unconfigured"])
    assert.deepEqual(appendLiveSample([], sample(now, undefined, { status }), now), []);
  for (const extra of [{ retained: true }, { error: "bad payload" }, { received_at: "bad" }])
    assert.deepEqual(appendLiveSample([], sample(now, undefined, extra), now), []);
  assert.deepEqual(appendLiveSample([], sample(now - 41000), now), []);
  assert.deepEqual(appendLiveSample([], sample(now + 10000), now), []);
});

test("rolling memory expires samples after fifteen minutes and has a hard bound", () => {
  const initial = [{ ts: now - LIVE_WINDOW_MS - 1, import: 1, export: 0 }, { ts: now - 10000, import: 2, export: 0 }];
  assert.equal(appendLiveSample(initial, sample(), now).length, 2);
  assert.deepEqual(appendLiveSample(initial, null, now + LIVE_WINDOW_MS), []);
  const many = Array.from({ length: 300 }, (_, i) => ({ ts: now - 301000 + i * 1000, import: 1, export: 0 }));
  assert.equal(appendLiveSample(many, sample(), now).length, 300);
});

test("missing values and forty-second gaps break each direction independently", () => {
  const points = [
    { ts: 0, import: 0, export: 1 }, { ts: 10000, import: null, export: 0 },
    { ts: 20000, import: 2, export: 0 }, { ts: 70000, import: 3, export: null },
  ];
  assert.equal(liveLinePath(points, "import", n => n / 1000, n => n), "M 0.0 0.0 M 20.0 2.0 M 70.0 3.0");
  assert.equal(liveLinePath(points, "export", n => n / 1000, n => n), "M 0.0 1.0 L 10.0 0.0 L 20.0 0.0");
});

const phaseFields = (phase, current = "2", factor = "0.9") => [
  { key: `voltage_phase_l${phase}`, value: "230", unit: "V", status: "received" },
  { key: `current_phase_l${phase}`, value: current, unit: "A", status: "received" },
  { key: `power_factor_l${phase}`, value: factor, unit: "", status: "received" },
];

test("phase estimates use their own U, meter I and absolute phase factor in kW", () => {
  const rows = [...phaseFields(1), ...phaseFields(2, "4", "-0.5"), ...phaseFields(3, "0", "1"),
    { key: "current_phase_Bl1", value: "9.99", unit: "A", status: "received" }, field("import_l1", "0")];
  const [point] = appendLiveSample([], sample(now, [...rows, field("import", "1.234"), field("export", "0")]), now);
  assert.ok(Math.abs(point.l1 - .414) < 1e-12);
  assert.equal(point.l2, .46);
  assert.equal(point.l3, 0);
  assert.equal(point.import, 1.234);
  assert.equal(point.export, 0);
});

test("a phase needs all three valid measurements and never borrows total or ADA calculated data", () => {
  for (let index = 0; index < 3; index++) {
    for (const patch of [{ status: "missing" }, { status: "invalid" }, { value: null }, { value: "bad" }, { unit: "wrong" }]) {
      const rows = phaseFields(1);rows[index] = { ...rows[index], ...patch };
      assert.equal(estimatedPhasePower(rows, 1), null);
    }
  }
  for (const factor of ["1.001", "-1.001", "Infinity"]) assert.equal(estimatedPhasePower(phaseFields(1, "2", factor), 1), null);
  assert.equal(estimatedPhasePower(phaseFields(1, "-2"), 1), null);
  assert.equal(estimatedPhasePower([...phaseFields(2), field("import", "5")], 1), null);
});

test("a missing phase breaks only its curve without altering the measured grid directions", () => {
  const first = appendLiveSample([], sample(now, [...phaseFields(1), field("import", "1")]), now);
  const second = appendLiveSample(first, sample(now + 10000, [field("import", "2")]), now + 10000);
  const third = appendLiveSample(second, sample(now + 20000, [...phaseFields(1), field("import", "3")]), now + 20000);
  assert.equal((liveLinePath(third, "l1", n => n, n => n).match(/M/g) || []).length, 2);
  assert.equal((liveLinePath(third, "import", n => n, n => n).match(/M/g) || []).length, 1);
  assert.equal(liveLinePath([{ ts: now }], "l1", n => n, n => n), "");
});

test("phase current uses the meter's A fields directly and works without voltage or power factor", () => {
  const rows = [
    { key: "current_phase_l1", value: "0.000", unit: "A", status: "received" },
    { key: "current_phase_l2", value: "2.000", unit: "A", status: "received" },
    { key: "current_phase_l3", value: "3.125", unit: "A", status: "received" },
    { key: "current_phase_Bl2", value: "9.99", unit: "A", status: "received" },
  ];
  const [point] = appendLiveSample([], sample(now, rows), now);
  assert.deepEqual([point.current_l1, point.current_l2, point.current_l3], [0, 2, 3.125]);
  assert.deepEqual([point.l1, point.l2, point.l3], [null, null, null]);
});

test("missing or malformed currents stay missing and each current curve breaks independently", () => {
  const current = { key: "current_phase_l1", value: "2", unit: "A", status: "received" };
  for (const patch of [{ value: null }, { value: "bad" }, { value: "-1" }, { value: true }, { unit: "mA" }, { status: "invalid" }]) {
    const [point] = appendLiveSample([], sample(now, [{ ...current, ...patch }]), now);
    assert.equal(point.current_l1, null);
  }
  const first = appendLiveSample([], sample(now, [current]), now);
  const second = appendLiveSample(first, sample(now + 10000, [field("import", "1")]), now + 10000);
  const third = appendLiveSample(second, sample(now + 20000, [current]), now + 20000);
  assert.equal((liveLinePath(third, "current_l1", n => n, n => n).match(/M/g) || []).length, 2);
  assert.equal(third[1].import, 1);
});

const epoch = "a".repeat(32);
const receipt = (sequence, ts = now, values = {}) => ({ sequence, received_at: new Date(ts).toISOString(),
  values: { instantaneous_power_import: "1.234", instantaneous_power_export: "0", current_phase_l1: "2", ...values } });
const history = (samples, extra = {}) => ({ version: 1, epoch, after: samples.at(-1)?.sequence || 0, reset: true,
  window_seconds: 900, samples, ...extra });

test("cold history restores older MQTT points, including more than the old 300-point browser cap", () => {
  const samples = Array.from({ length: 900 }, (_, i) => receipt(i + 1, now - (899 - i) * 1000));
  const points = mergeLiveHistory([], readLiveHistory(history(samples), now), now);
  assert.equal(points.length, 900);
  assert.equal(points[0].import, 1.234);
  assert.equal(points[0].current_l1, 2);
  assert.equal(points[0].l1, null);
});

test("delta history fills missed polls without duplicates or conflating equal receipt timestamps", () => {
  const first = mergeLiveHistory([], readLiveHistory(history([receipt(1)]), now), now);
  const update = readLiveHistory(history([receipt(2), receipt(3)], { reset: false }), now);
  const all = mergeLiveHistory(first, update, now);
  assert.equal(all.length, 3);
  assert.equal(new Set(all.map(point => point.id)).size, 3);
  assert.deepEqual(mergeLiveHistory(all, update, now), all);
});

test("a restarted server replaces the old buffer and empty deltas expire old points", () => {
  const first = mergeLiveHistory([], readLiveHistory(history([receipt(1, now - 600000)]), now), now);
  const replacement = readLiveHistory(history([receipt(1)], { epoch: "b".repeat(32) }), now);
  const current = mergeLiveHistory(first, replacement, now);
  assert.equal(current.length, 1);
  assert.equal(current[0].epoch, "b".repeat(32));
  const empty = readLiveHistory(history([], { after: 1, reset: false, epoch: "b".repeat(32) }), now + LIVE_WINDOW_MS + 1);
  assert.deepEqual(mergeLiveHistory(current, empty, now + LIVE_WINDOW_MS + 1), []);
});

test("malformed history is rejected before it can change cursor or displayed samples", () => {
  for (const extra of [{ version: 2 }, { epoch: "bad" }, { after: -1 }, { reset: "false" }, { window_seconds: 60 }, { samples: {} }])
    assert.throws(() => readLiveHistory(history([receipt(1)], extra), now));
  for (const samples of [[receipt(2), receipt(1)], [receipt(1), receipt(1)], [{ ...receipt(1), values: [] }], [receipt(1, now + 10000)]])
    assert.throws(() => readLiveHistory(history(samples), now));
  assert.match(liveLinePath([{ ts: 20, import: 1 }, { ts: 10, import: 2 }], "import", n => n, n => n), /M 20.*M 10/);
});

test("phase current curves are excluded from the default visible live series", () => {
  assert.deepEqual(DEFAULT_HIDDEN_SERIES, ["current_l1", "current_l2", "current_l3"]);
});


test("receiver provenance survives cold history and delta merge without copying credentials", () => {
  const evidence = {origin:"simulated", authentication:"unknown", source_id:"lab", configuration_version:"1", password:"do-not-copy"};
  const update = readLiveHistory(history([{...receipt(1), provenance:evidence}]), now);
  const point = mergeLiveHistory([], update, now)[0];
  assert.equal(point.provenance.origin, "simulated");
  assert.equal(point.provenance.source_id, "lab");
  assert.equal(point.provenance.password, undefined);
  evidence.origin = "measured";
  assert.equal(point.provenance.origin, "simulated");
});

test("legacy live history remains explicitly unknown", () => {
  const point = readLiveHistory(history([receipt(1)]), now).points[0];
  assert.equal(point.provenance.origin, "unknown");
  assert.equal(point.provenance.authentication, "unknown");
});

test("identical values with different origins never join one live line segment", () => {
  const points = [{ts:0, import:1, provenance:{origin:"measured"}}, {ts:1000, import:1, provenance:{origin:"simulated"}},
                  {ts:2000, import:1, provenance:{origin:"simulated"}}];
  assert.equal(liveLinePath(points,"import",x=>x/1000,y=>y),"M 0.0 1.0 M 1.0 1.0 L 2.0 1.0");
});

test("source and configuration changes also break live line continuity", () => {
  for (const field of ["source_id","configuration_version","channel_id","principal_id"]) {
    const points = [{ts:0,import:0,provenance:{origin:"measured",[field]:"a"}},
                    {ts:1000,import:0,provenance:{origin:"measured",[field]:"b"}}];
    assert.equal(liveLinePath(points,"import",x=>x/1000,y=>y),"M 0.0 0.0 M 1.0 0.0");
  }
});

test("snapshot fallback also keeps provenance independently of its displayed values", () => {
  const [point] = appendLiveSample([],sample(now,undefined,{provenance:{origin:"simulated",crc_validated:false}}),now);
  assert.equal(point.import,1.234);
  assert.equal(point.provenance.origin,"simulated");
  assert.equal(point.provenance.crc_validated,false);
});
