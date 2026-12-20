import test from "node:test";
import assert from "node:assert/strict";
import { markObservationReceived, responseElapsedMs } from "../src/observationClock.mjs";
import { energyFlowModel, powerText, energyText } from "../src/features/home/energyFlowModel.mjs";
const at = "2026-11-24T12:00:00Z";
export function fixture() {
  const p1 = { status: "received", retained: false, receipt_age_sec: 2,
    rows: ["import", "export"].map(direction => ({ key: `instantaneous_power_${direction}`, status: "received", unit: "kW", value: direction === "import" ? "0.4" : "0" })) };
  const values = { plant_output_power_w: 2400, output_power_w: 2000, plant_energy_today_kwh: 12.3, energy_today_kwh: 11 };
  const solar = { entity: { status: "online", last_seen_ts: at }, _context: { built_at: at }, summary: { production_month_kwh: "234.8" }, state: {
    ...Object.fromEntries(Object.entries(values).map(([key, value]) => [key, { value, ts: at, meta: { retained: false } }])),
    meta: { value: Object.fromEntries(Object.keys(values).map(key => [key, { observed_at: at, last_updated: at, unit: key.endsWith("kwh") ? "kWh" : "W" }])) },
  } };
  const saldo = { available: true, generated_at: at, billing_start: "2026-08-28", billing_end: "2027-08-28",
    daily: { start: "2026-11-23T23:00:00Z", observed_start: "2026-11-23T23:05:00Z", import_kwh: 3, export_kwh: 15, balance_kwh: 12, partial: true }, annual: { balance_kwh: 522.6, import_kwh: 967, export_kwh: 1489.6, estimated: true } };
  for (const payload of [p1, solar, saldo]) markObservationReceived(payload, 0, 100);
  return { p1, solar, saldo, now: 100 };
}
test("house balance uses P1 exchange and plant power; never Growatt's unmetered load", () => {
  const input = fixture(); input.solar.state.local_load_power_w = { value: 9999 };
  const model = energyFlowModel(input);
  assert.equal(model.production, 2400); assert.equal(model.home, 2800);
  assert.equal(model.todayProduction, 12.3); assert.equal(model.monthProduction, 234.8);
  assert.equal(model.daily.balance_kwh, 12); assert.equal(model.annual.balance_kwh, 522.6);
});
test("export and simultaneous exchange preserve both measured directions", () => {
  const input = fixture(); input.p1.rows[1].value = "1.5";
  const model = energyFlowModel(input);
  assert.equal(model.home, 1300); assert.equal(model.flows.import, 400); assert.equal(model.flows.export, 1500);
});
test("real zero solar power remains available at night", () => {
  const input = fixture(); input.solar.state.plant_output_power_w.value = 0;
  const model = energyFlowModel(input);
  assert.equal(model.production, 0); assert.equal(model.home, 400); assert.equal(model.flows.solar, 0); assert.equal(model.solarFresh, true);
});
test("inconsistent asynchronous power never becomes a fabricated zero household load", () => {
  const input = fixture(); input.p1.rows[1].value = "4";
  const model = energyFlowModel(input);
  assert.equal(model.home, null); assert.equal(model.contradictory, true); assert.equal(model.flows.home, 0);
});
test("battery is opt in and missing storage power disables the household estimate", () => {
  const input = fixture(); input.solar.state.battery_soc_percent = { value: 0 };
  assert.equal(energyFlowModel(input).home, 2800);
  const model = energyFlowModel({ ...input, batteryEnabled: true });
  assert.equal(model.home, null); assert.equal(model.production, 2400); assert.equal(model.imported, 400);
});
test("malformed readings, wrong units, retained and missing values are never converted to zero", () => {
  for (const value of [null, undefined, true, false, "", " ", "broken", -1, Infinity]) {
    const input = fixture(); input.p1.rows[0].value = value;
    assert.equal(energyFlowModel(input).imported, null);
    input.solar.state.plant_output_power_w.value = value; input.solar.state.output_power_w.value = value;
    assert.equal(energyFlowModel(input).production, null);
  }
  const input = fixture(); input.p1.rows[0].unit = "W"; assert.equal(energyFlowModel(input).home, null);
  input.p1.retained = true; assert.equal(energyFlowModel(input).gridFresh, false);
});
test("P1 expires locally without another response; failed refresh immediately stops its flow", () => {
  const input = fixture(); assert.equal(energyFlowModel({ ...input, now: 38000 }).gridFresh, true);
  assert.equal(energyFlowModel({ ...input, now: 38001 }).gridFresh, false);
  const model = energyFlowModel({ ...input, p1Error: "network" });
  assert.equal(model.home, null); assert.equal(model.flows.import, 0); assert.equal(model.production, 2400);
});
test("solar respects presence and per sensor provenance, with throttled state timestamps", () => {
  const input = fixture(); input.solar.state.plant_output_power_w.ts = "2026-11-24T11:56:00Z";
  assert.equal(energyFlowModel(input).production, 2400);
  assert.equal(energyFlowModel({ ...input, now: 180001 }).production, null);
  delete input.solar.state.meta.value.plant_output_power_w;
  assert.equal(energyFlowModel(input).production, 2000);
  input.solar.state.output_power_w.meta.retained = true;
  assert.equal(energyFlowModel(input).production, null);
});
test("missing, offline and obsolete solar sources pause the solar and household paths", () => {
  for (const alter of [s => s.entity.status = "offline", s => s.entity.last_seen_ts = "2026-11-24T10:00:00Z",
    s => { s.state.meta.value = {}; }, s => { for (const key of ["plant_output_power_w", "output_power_w"]) s.state[key].ts = "2026-11-24T10:00:00Z"; }]) {
    const input = fixture(); alter(input.solar); const model = energyFlowModel(input);
    assert.equal(model.production, null); assert.equal(model.home, null); assert.equal(model.flows.solar, 0);
  }
});
test("daily data is discarded across Budapest midnight and stale full day solar cannot masquerade as today", () => {
  const input = fixture();
  input.saldo.generated_at = "2026-11-24T22:59:59Z";
  assert.equal(energyFlowModel({ ...input, now: 2000 }).daily, null);
  for (const key of ["plant_energy_today_kwh", "energy_today_kwh"]) input.solar.state.meta.value[key].last_updated = "2026-11-23T12:00:00Z";
  assert.equal(energyFlowModel(input).todayProduction, null);
  assert.equal(energyFlowModel({ ...input, now: 120001 }).annual, null);
});
test("annual rollover respects Budapest summer midnight", () => {
  const input = fixture(); input.saldo.generated_at = "2027-08-27T22:00:00Z";
  assert.equal(energyFlowModel(input).annual, null);
});
test("invalid server time cannot crash the dashboard or expose undated annual balances", () => {
  const input = fixture(); input.saldo.generated_at = "invalid";
  const model = energyFlowModel(input); assert.equal(model.daily, null); assert.equal(model.annual, null);
});
test("transport delay, cached responses and wrong browser clocks cannot rejuvenate measurements", () => {
  const input = fixture();
  markObservationReceived(input.p1, 100000, 100001);
  assert.equal(responseElapsedMs(input.p1, 40000), 40000);
  assert.equal(energyFlowModel({ ...input, now: 40000 }).gridFresh, false);
  const oldNow = Date.now;
  try { Date.now = () => 0; assert.equal(energyFlowModel(input).home, 2800); } finally { Date.now = oldNow; }
  assert.equal(energyFlowModel({ p1: structuredClone(input.p1), now: 100 }).gridFresh, false);
});
test("Hungarian power and energy formatting keeps real zero and unknown separate", () => {
  assert.equal(powerText(2400), "2,4 kW"); assert.equal(powerText(400), "400 W"); assert.equal(powerText(0), "0 W");
  assert.equal(powerText(null), "—"); assert.equal(energyText(0), "0 kWh"); assert.equal(energyText(null), "—"); assert.equal(energyText(-3.12, true), "-3,12 kWh");
});
test("daily home estimate combines today's PV with the daily exchange and preserves zero", () => {
  const input = fixture(); input.solar.state.plant_energy_today_kwh.value = 20.2;
  assert.ok(Math.abs(energyFlowModel(input).todayHome - 8.2) < 1e-10);
  input.solar.state.plant_energy_today_kwh.value = 12;
  assert.equal(energyFlowModel(input).todayHome, 0);
});
test("a late day opening, absent counters, incompatible daily readings or battery leave daily home unknown", () => {
  for (const change of [i => i.saldo.daily.observed_start = "2026-11-24T08:00:00Z",
    i => delete i.saldo.daily.observed_start, i => i.saldo.daily.import_kwh = null,
    i => i.saldo.daily.export_kwh = 30, i => i.batteryEnabled = true]) {
    const input = fixture(); change(input); assert.equal(energyFlowModel(input).todayHome, null);
  }
});
test("daily estimate waits for current day energy even while current solar power is valid", () => {
  const input = fixture();
  for (const key of ["plant_energy_today_kwh", "energy_today_kwh"]) input.solar.state.meta.value[key].last_updated = "2026-11-23T12:00:00Z";
  assert.equal(energyFlowModel(input).production, 2400); assert.equal(energyFlowModel(input).todayHome, null);
});

test("phase currents use fresh measured A rows, preserving zero and ignoring ADA calculated currents", () => {
  const input = fixture();
  input.p1.rows.push(...[["current_phase_l1", "003.000", "A"], ["current_phase_l2", "0", "A"],
    ["current_phase_l3", "1.234", "A"], ["current_phase_Bl1", "99", "A"]]
    .map(([key, value, unit]) => ({key, value, unit, status: "received"})));
  assert.deepEqual(energyFlowModel(input).phaseCurrents, [3, 0, 1.234]);
  for (const change of [i => i.now = 40001, i => i.p1Error = "network", i => i.p1.retained = true]) {
    const copy = fixture(); copy.p1.rows = input.p1.rows; change(copy);
    assert.deepEqual(energyFlowModel(copy).phaseCurrents, [null, null, null]);
  }
  for (const value of [null, "", "broken", -1, true]) {
    input.p1.rows[2].value = value;
    assert.deepEqual(energyFlowModel(input).phaseCurrents, [null, 0, 1.234]);
  }
  input.p1.rows[3].unit = "kW"; input.p1.rows[4].status = "missing";
  assert.deepEqual(energyFlowModel(input).phaseCurrents, [null, null, null]);
});
