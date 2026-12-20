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
test("legacy snapshots preserve source readings without inventing a common physical-time balance", () => {
  const input = fixture(); input.solar.state.local_load_power_w = { value: 9999 };
  const model = energyFlowModel(input);
  assert.equal(model.production, 2400); assert.equal(model.home, null);
  assert.equal(model.todayProduction, 12.3); assert.equal(model.monthProduction, 234.8);
  assert.equal(model.daily.balance_kwh, 12); assert.equal(model.annual.balance_kwh, 522.6);
});
test("export and simultaneous exchange preserve both measured directions", () => {
  const input = fixture(); input.p1.rows[1].value = "1.5";
  const model = energyFlowModel(input);
  assert.equal(model.home, null); assert.equal(model.flows.import, 400); assert.equal(model.flows.export, 1500);
});
test("real zero solar power remains available at night", () => {
  const input = fixture(); input.solar.state.plant_output_power_w.value = 0;
  const model = energyFlowModel(input);
  assert.equal(model.production, 0); assert.equal(model.home, null); assert.equal(model.flows.solar, 0); assert.equal(model.solarFresh, true);
});
test("inconsistent asynchronous power never becomes a fabricated zero household load", () => {
  const input = fixture(); input.p1.rows[1].value = "4";
  const model = energyFlowModel(input);
  assert.equal(model.home, null); assert.equal(model.homeReason, "physical_time_unverified"); assert.equal(model.flows.home, null);
});
test("battery display is not proof of storage topology or household balance", () => {
  const input = fixture(); input.solar.state.battery_soc_percent = { value: 0 };
  assert.equal(energyFlowModel(input).home, null);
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
  assert.equal(model.home, null); assert.equal(model.flows.import, null); assert.equal(model.production, 2400);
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
    assert.equal(model.production, null); assert.equal(model.home, null); assert.equal(model.flows.solar, null);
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
  try { Date.now = () => 0; assert.equal(energyFlowModel(input).home, null); } finally { Date.now = oldNow; }
  assert.equal(energyFlowModel({ p1: structuredClone(input.p1), now: 100 }).gridFresh, false);
});
test("Hungarian power and energy formatting keeps real zero and unknown separate", () => {
  assert.equal(powerText(2400), "2,4 kW"); assert.equal(powerText(400), "400 W"); assert.equal(powerText(0), "0 W");
  assert.equal(powerText(null), "—"); assert.equal(energyText(0), "0 kWh"); assert.equal(energyText(null), "—"); assert.equal(energyText(-3.12, true), "-3,12 kWh");
});
function addHistory(input, pv = 2, imported = 1, exported = .5) {
  const start = Date.parse("2026-11-23T23:00:00Z")/1000, end = Date.parse(at)/1000;
  const contract = {schema:"hc.energy.balance.v1",unit:"kWh",start,end,topology:"grid_pv_no_storage",
    boundary_id:"site-ac",configuration_version:"c1",channels:{}};
  for (const [role,value] of [["production",pv],["grid_import",imported],["grid_export",exported]])
    contract.channels[role] = {value,unit:"kWh",start,end,covered_seconds:end-start,origin:"measured",time_basis:"physical",boundary_id:"site-ac",configuration_version:"c1"};
  input.history = {window:"day",start:"2026-11-23T23:00:00Z",end:"2026-11-24T23:00:00Z",observed_until:at,generated_at:at,balance_input:contract};
  markObservationReceived(input.history,0,100);
}

test("daily home uses the same explicit common-period contract as history, not saldo or daily PV", () => {
  const input = fixture(); addHistory(input);
  assert.equal(energyFlowModel(input).todayHome,2.5);
  assert.equal(energyFlowModel(input).todayGrid,-.5);
  input.saldo.daily.import_kwh = 900;
  input.solar.state.plant_energy_today_kwh.value = 999;
  assert.equal(energyFlowModel(input).todayHome,2.5);
  assert.equal(energyFlowModel(input).todayGrid,-.5);
  addHistory(input,0,0,0);
  assert.equal(energyFlowModel(input).todayHome,0);
});

test("daily household balance rejects stale, failed, wrong-day, shifted and storage contexts", () => {
  for (const alter of [i=>i.now=120001, i=>i.historyError="network", i=>i.history.window="rolling",
    i=>i.history.generated_at="2026-11-25T00:00:00Z", i=>i.history.balance_input.start+=1,
    i=>i.history.balance_input.topology="storage",
    i=>i.history.balance_input.channels.production.covered_seconds-=1,
    i=>i.history.balance_input.channels.production.origin="unknown"]) {
    const input = fixture();addHistory(input);alter(input);
    assert.equal(energyFlowModel(input).todayHome,null);
  }
});

test("saldo alone cannot establish a daily household balance", () => {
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

test("battery display toggle cannot change a configured daily household balance or measured zero", () => {
  for (const values of [[2,1,.5],[0,0,0]]) {
    const input=fixture();addHistory(input,...values);
    const hidden=energyFlowModel({...input,batteryEnabled:false});
    const shown=energyFlowModel({...input,batteryEnabled:true});
    assert.equal(shown.todayHome,hidden.todayHome);assert.equal(shown.todayHomeReason,hidden.todayHomeReason);
    assert.equal(shown.todayGrid,hidden.todayGrid);assert.equal(shown.todayHome,values[0]+values[1]-values[2]);
    input.history.balance_input.topology="storage";
    for (const batteryEnabled of [false,true]) assert.equal(energyFlowModel({...input,batteryEnabled}).todayHome,null);
  }
});

function observedFixture() {
  const input = fixture();
  input.power = {schema:"hc.energy.site.power.v1",ok:true,state:"disabled",input:null,generated_at:at};
  const end = Date.parse(at)/1000 - 60;
  input.monitor = {schema:"hc.energy.monitor.balance.v1",generated_at:at,requested_start:"2026-11-23T23:00:00Z",
    window:"day",estimated:true,partial:true,physical_balance_verified:false,time_basis:"common_receipt_observation_intervals",
    state:"available",available:true,configuration:{revision:"no-storage-v1",boundary_id:"house-ac",topology:"grid_pv_no_storage"},
    period:{start:end-3600,end,covered_seconds:3600,partial:true},channels_kwh:{production:4,grid_import:1,grid_export:2},house_kwh:3,grid_balance_kwh:1};
  for (const payload of [input.power,input.monitor]) markObservationReceived(payload,0,100);
  return input;
}
test("configured observation mode restores current home power and its common partial energy period",()=>{
  const input=observedFixture(), model=energyFlowModel(input);
  assert.equal(model.home,2800);assert.equal(model.homeEstimated,true);assert.equal(model.homeReason,null);
  assert.equal(model.todayHome,3);assert.equal(model.todayGrid,1);assert.deepEqual(model.observedPeriod,input.monitor.period);
  input.saldo.daily.import_kwh=999;input.solar.state.plant_energy_today_kwh.value=999;
  assert.equal(energyFlowModel(input).todayHome,3);
});
test("observed zero solar and real zero home remain valid, negative balance is never clamped",()=>{
  const input=observedFixture();input.solar.state.plant_output_power_w.value=0;
  input.p1.rows[0].value="1.35";
  assert.equal(energyFlowModel(input).home,1350);
  input.p1.rows[0].value="0";assert.equal(energyFlowModel(input).home,0);assert.equal(energyFlowModel(input).homeEstimated,true);
  input.p1.rows[1].value="1";const m=energyFlowModel(input);
  assert.equal(m.home,null);assert.equal(m.homeEstimated,false);assert.equal(m.homeReason,"contradictory_balance");
});
test("observation estimates require explicit current no-storage opt-in and a fresh disabled physical response",()=>{
  for(const change of [i=>delete i.monitor,i=>i.monitorError="network",i=>i.powerError="network",i=>i.power.state="insufficient_evidence",
    i=>i.power.ok=false,i=>i.power.input={},i=>i.power.storage_configured=true,i=>i.monitor.configuration.topology="storage",
    i=>i.monitor.configuration.revision="",i=>i.monitor.configuration.boundary_id="",i=>i.monitor.state="disabled",
    i=>i.monitor.state="binding_unavailable",i=>i.monitor.physical_balance_verified=true,i=>i.monitor.estimated=false,
    i=>i.monitor.time_basis="physical",i=>i.monitor.generated_at="invalid",i=>i.monitor.requested_start="2026-11-22T23:00:00Z",
    i=>i.now=120001]) {
    const input=observedFixture();change(input);assert.equal(energyFlowModel(input).home,null);
  }
});
test("unreceived monitor objects, expired disabled status and delayed cached config cannot authorize an estimate",()=>{
  const input=observedFixture();input.monitor=structuredClone(input.monitor);assert.equal(energyFlowModel(input).home,null);
  const fresh=observedFixture();fresh.now=40001;assert.equal(energyFlowModel(fresh).home,null);
  const cached=observedFixture();markObservationReceived(cached.monitor,90000,90001);
  assert.equal(energyFlowModel({...cached,now:120001}).observationMode,false);
});
test("observation estimate immediately stops on missing, stale or failed source readings",()=>{
  for(const change of [i=>i.p1Error="network",i=>i.solarError="network",i=>i.p1.retained=true,
    i=>i.p1.rows.pop(),i=>i.solar.entity.status="offline",i=>i.solar.state.meta.value={},i=>i.now=38001]) {
    const input=observedFixture();change(input);assert.equal(energyFlowModel(input).home,null);
  }
});
test("instantaneous observation estimate does not need a full day's historical coverage",()=>{
  const input=observedFixture();Object.assign(input.monitor,{state:"insufficient_evidence",available:false,period:null,house_kwh:null});
  const model=energyFlowModel(input);assert.equal(model.home,2800);assert.equal(model.todayHome,null);
});
test("bad observed energy totals do not become daily home energy",()=>{
  const input=observedFixture();input.monitor.house_kwh=999;
  assert.equal(energyFlowModel(input).todayHome,null);assert.equal(energyFlowModel(input).home,2800);
});
test("display preference and browser wall clock cannot change the authorized observation estimate",()=>{
  const input=observedFixture(), original=Date.now;
  try {Date.now=()=>0;
    for(const batteryEnabled of [false,true]) {
      const model=energyFlowModel({...input,batteryEnabled});assert.equal(model.home,2800);assert.equal(model.todayHome,3);
    }
  } finally {Date.now=original;}
});
