import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { powerBalance, energyPowerModel } from "../src/features/energy/energyPowerModel.mjs";
import { energyFlowModel } from "../src/features/home/energyFlowModel.mjs";
import { markObservationReceived } from "../src/observationClock.mjs";
const storageReferences = JSON.parse(fs.readFileSync(new URL('./fixtures/energy_storage_v1.json',import.meta.url),'utf8'));
function storageReferenceInput(reference) {
  let input=JSON.parse(JSON.stringify(storageReferences.base_input));
  for (const change of reference.changes) {
    if (!change.path.length) {input=change.value;continue;}
    let parent=input;for (const key of change.path.slice(0,-1)) parent=parent[key];
    const key=change.path[change.path.length-1];
    if (change.delete) delete parent[key];else parent[key]=change.value;
  }
  return input;
}
for (const reference of storageReferences.cases) test(`AC storage: ${reference.id}`,()=>{
  const result=powerBalance(storageReferenceInput(reference),reference.elapsed_seconds);
  for (const [key,value] of Object.entries(reference.expected)) assert.deepEqual(result[key],value);
});
function storagePayload() {
  const input=JSON.parse(JSON.stringify(storageReferences.base_input));
  const power={schema:"hc.energy.site.power.v1",ok:true,state:"available",generated_at:new Date(input.generated_at*1000).toISOString(),input,balance:{house_w:999999}};
  markObservationReceived(power,0,100);return power;
}
test("storage consumer computes charge subtraction and discharge addition without wire balance trust",()=>{
  const power=storagePayload();let model=energyFlowModel({power,now:100});
  assert.equal(model.home,2200);assert.equal(model.storageConfigured,true);assert.equal(model.batteryCharge,600);assert.equal(model.batteryDischarge,0);
  power.input.channels.battery_charge.value=0;power.input.channels.battery_discharge.value=900;
  model=energyFlowModel({power,now:100});assert.equal(model.home,3700);assert.equal(model.storageState,"discharging");
});
test("display checkbox cannot disable a configured physical storage balance",()=>{
  const power=storagePayload();
  for (const batteryEnabled of [false,true]) {
    const model=energyFlowModel({power,now:100,batteryEnabled});assert.equal(model.home,2200);assert.equal(model.storageConfigured,true);
  }
});
test("missing or expired storage measurements pause storage and household while preserving valid grid",()=>{
  const power=storagePayload();power.input.channels.battery_charge.measured_at-=41;
  const model=energyFlowModel({power,now:100});assert.equal(model.home,null);assert.equal(model.batteryCharge,null);assert.equal(model.batteryDischarge,null);
  assert.equal(model.imported,400);assert.equal(model.storageReason,"stale_input");
});
test("independent valid storage survives unknown PV without fabricating household power",()=>{
  const power=storagePayload();power.input.channels.production.origin="unknown";
  const model=energyFlowModel({power,now:100});assert.equal(model.home,null);assert.equal(model.batteryCharge,600);assert.equal(model.batteryDischarge,0);
  assert.equal(model.production,null);assert.equal(model.imported,400);
});
test("bidirectional conflict never animates two invented battery directions",()=>{
  const power=storagePayload();power.input.channels.battery_discharge.value=1;
  const model=energyFlowModel({power,now:100});assert.equal(model.batteryCharge,null);assert.equal(model.batteryDischarge,null);
  assert.equal(model.homeReason,"storage_direction_conflict");assert.equal(model.home,null);
});
test("storage-disabled unmarked cloned failed and expired responses provide no battery power",()=>{
  const power=storagePayload();
  assert.equal(energyPowerModel(structuredClone(power),100).house_w,null);
  assert.equal(energyFlowModel({power,powerError:"network",now:100}).batteryCharge,null);
  assert.equal(energyFlowModel({power,now:38001}).batteryCharge,null);
  power.state="storage_disabled";assert.equal(energyFlowModel({power,now:100}).home,null);
});
test("instantaneous storage is never integrated or mixed into a legacy daily house total",()=>{
  const power=storagePayload();const start=Date.parse('2026-11-28T23:00:00Z')/1000,end=power.input.generated_at;
  const contract={schema:'hc.energy.balance.v1',unit:'kWh',start,end,topology:'grid_pv_no_storage',boundary_id:'lab-house-ac',configuration_version:'lab-site-r1',channels:{}};
  for (const [role,value] of [['production',2],['grid_import',1],['grid_export',.5]]) contract.channels[role]={value,unit:'kWh',start,end,covered_seconds:end-start,origin:'measured',time_basis:'physical',boundary_id:'lab-house-ac',configuration_version:'lab-site-r1'};
  const history={window:'day',start:new Date(start*1000).toISOString(),end:'2026-11-29T23:00:00Z',observed_until:power.generated_at,generated_at:power.generated_at,balance_input:contract};
  markObservationReceived(history,0,100);
  const model=energyFlowModel({power,history,now:100});assert.equal(model.todayHome,null);assert.equal(model.todayHomeReason,'storage_history_unsupported');
  assert.equal(model.todayGrid,-.5);
  const failed=energyFlowModel({power,history,powerError:'network',now:100});
  assert.equal(failed.todayHome,null);assert.equal(failed.storageConfigured,true);assert.equal(failed.home,null);
  power.state='storage_disabled';power.input=null;power.storage_configured=true;
  assert.equal(energyFlowModel({power,history,now:100}).todayHome,null);
});
