import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { powerBalance, energyPowerModel } from "../src/features/energy/energyPowerModel.mjs";
import { markObservationReceived } from "../src/observationClock.mjs";
import { energyFlowModel } from "../src/features/home/energyFlowModel.mjs";
const powerReferences = JSON.parse(fs.readFileSync(new URL('./fixtures/energy_power_v1.json',import.meta.url),'utf8'));
function powerReferenceInput(reference) {
  let input=JSON.parse(JSON.stringify(powerReferences.base_input));
  for (const change of reference.changes) {
    if (change.path.length === 0) { input=change.value;continue; }
    let parent=input;
    for (const key of change.path.slice(0,-1)) parent=parent[key];
    const key=change.path[change.path.length-1];
    if (change.delete) delete parent[key];else parent[key]=change.value;
  }
  return input;
}
for (const reference of powerReferences.cases) test(`power contract: ${reference.id}`,()=>{
  const result=powerBalance(powerReferenceInput(reference),reference.elapsed_seconds);
  for (const [key,value] of Object.entries(reference.expected)) assert.deepEqual(result[key],value);
});
function powerPayload() {
  const input=JSON.parse(JSON.stringify(powerReferences.base_input));
  const payload={schema:"hc.energy.site.power.v1",ok:true,state:"available",generated_at:new Date(input.generated_at*1000).toISOString(),input,
    balance:{house_w:99999}};
  markObservationReceived(payload,0,100);
  return payload;
}
test("home recomputes common physical power and all displayed watts from the same contract",()=>{
  const power=powerPayload();const model=energyFlowModel({power,now:100});
  assert.equal(model.home,2800);assert.equal(model.production,2400);assert.equal(model.imported,400);assert.equal(model.exported,0);
  assert.equal(model.homeReason,null);assert.deepEqual(model.flows,{solar:2400,import:400,export:0,home:2800});
});
test("battery display preference cannot change physical topology",()=>{
  const power=powerPayload();assert.equal(energyFlowModel({power,now:100,batteryEnabled:true}).home,2800);
  power.input.topology="storage";
  for (const channel of Object.values(power.input.channels)) channel.topology="storage";
  for (const batteryEnabled of [false,true]) assert.equal(energyFlowModel({power,now:100,batteryEnabled}).home,null);
});
test("physical age expires locally and transport time counts, independent of browser wall clock",()=>{
  const power=powerPayload();assert.equal(energyPowerModel(power,38000).house_w,2800);
  assert.equal(energyPowerModel(power,38001).house_w,null);
  const before=Date.now;
  try {Date.now=()=>0;assert.equal(energyPowerModel(power,100).house_w,2800);} finally {Date.now=before;}
  markObservationReceived(power,100000,100001);assert.equal(energyPowerModel(power,38001).house_w,null);
});
test("unmarked cloned cached and failed payloads cannot supply a household power",()=>{
  const power=powerPayload();
  assert.equal(energyPowerModel(structuredClone(power),100).house_w,null);
  assert.equal(energyFlowModel({power,powerError:"network",now:100}).home,null);
  for (const state of ["disabled","power_unconfigured","unconfigured"]) {
    power.state=state;assert.equal(energyPowerModel(power,100).house_w,null);
  }
});
test("wire time and malformed schema cannot shift physical freshness",()=>{
  for (const alter of [p=>p.generated_at="bad",p=>p.input.generated_at+=1,p=>p.schema="other",p=>p.ok=false]) {
    const power=powerPayload();alter(power);assert.equal(energyPowerModel(power,100).house_w,null);
  }
});
test("unknown PV suppresses the shared house while preserving qualified grid readings",()=>{
  const power=powerPayload();power.input.channels.production.origin="unknown";
  const model=energyFlowModel({power,now:100});
  assert.equal(model.home,null);assert.equal(model.production,null);assert.equal(model.imported,400);assert.equal(model.gridFresh,true);
  assert.equal(energyPowerModel(power,100).grid_balance_w,-400);
});
test("known contradiction is not clamped into a zero home flow",()=>{
  const power=powerPayload();power.input.channels.grid_export.value=4000;
  const model=energyFlowModel({power,now:100});assert.equal(model.home,null);assert.equal(model.homeReason,"contradictory_balance");
});
test("invalid missing values and non-finite clocks stay unknown without throwing",()=>{
  for (const input of [null,[],{},true,"bad"]) assert.equal(powerBalance(input).house_w,null);
  for (const now of [NaN,Infinity,-1,0]) assert.equal(energyPowerModel(powerPayload(),now).house_w,null);
  for (const value of [NaN,Infinity,undefined]) {
    const power=powerPayload();power.input.channels.production.value=value;assert.equal(energyPowerModel(power,100).house_w,null);
  }
});
