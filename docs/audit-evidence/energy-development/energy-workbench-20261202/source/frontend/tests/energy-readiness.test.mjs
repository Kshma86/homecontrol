import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { markObservationReceived } from "../src/observationClock.mjs";
import { energyReadinessModel,readinessReasonText,readinessRoleText } from "../src/features/energy/energyReadinessModel.mjs";
const readinessReferences = JSON.parse(fs.readFileSync(new URL('./fixtures/energy_readiness_v1.json',import.meta.url),'utf8'));
function diagnostic(name="synthetic_eligible") {
  const payload=JSON.parse(JSON.stringify(readinessReferences.cases.find(c=>c.id===name).payload));
  markObservationReceived(payload,0,100);return payload;
}
test("current ESP and HA diagnosis explains both physical-time and origin blockers",()=>{
  const data=diagnostic("current_esp_ha_unknown_pv");const model=energyReadinessModel(data,100);
  assert.equal(model.state,"inspected");assert.equal(model.powerBalance,false);
  for (const stream of model.streams.filter(s=>s.role==="production")) {
    assert.ok(stream.blockers.includes("unverified_origin"));assert.ok(stream.blockers.includes("physical_time_unverified"));
  }
});
test("synthetic valid inputs describe contract eligibility without release certification",()=>{
  const data=diagnostic();const model=energyReadinessModel(data,100);
  assert.equal(model.powerBalance,true);assert.equal(model.counterInputs,true);assert.equal(model.powerApiEnabled,true);
  assert.equal(data.summary.physical_acceptance_verified,false);assert.equal(data.summary.release_verified,false);
});
test("physical age expires locally before the entire report expires",()=>{
  const data=diagnostic("near_power_expiry");
  assert.equal(energyReadinessModel(data,100).powerBalance,true);
  const model=energyReadinessModel(data,1100);assert.equal(model.state,"inspected");assert.equal(model.powerBalance,false);
  assert.equal(model.powerReason,"stale_input");assert.equal(model.counterInputs,true);
});
test("report timeout cached receipt reuse and a backward monotonic clock cannot renew diagnostics",()=>{
  const data=diagnostic();assert.equal(energyReadinessModel(data,30001).state,"stale");
  markObservationReceived(data,30001,30002);assert.equal(energyReadinessModel(data,30002).state,"stale");
  assert.equal(energyReadinessModel(data,99).state,"unavailable");
});
test("cloned unmarked failed and malformed responses cannot claim usable inputs",()=>{
  const data=diagnostic();assert.equal(energyReadinessModel(structuredClone(data),100).state,"unavailable");
  assert.equal(energyReadinessModel(data,100,"network").state,"unavailable");
  for (const alter of [d=>d.schema="other",d=>d.generated_at="bad",d=>d.ok=false,d=>d.profile="storage",d=>d.streams.pop()]) {
    const item=diagnostic();alter(item);assert.equal(energyReadinessModel(item,100).state,"unavailable");
  }
});
test("unsupported storage disabled and unconfigured states are explicit without invented channels",()=>{
  for (const state of ["unsupported_profile","disabled","unconfigured"]) {
    const data=diagnostic(state);const model=energyReadinessModel(data,100);assert.equal(model.state,state);assert.equal(model.streams.length,0);assert.equal(model.powerBalance,false);
  }
});
test("duplicate roles missing kinds and contradictory summary flags are rejected",()=>{
  for (const alter of [d=>d.streams[0]=d.streams[1],d=>d.streams[0].kind="bad",d=>d.summary.power_inputs_eligible=false,
    d=>d.summary.common_physical_time=false,d=>d.summary.release_verified=true,d=>d.summary.historical_coverage_checked=true,
    d=>d.streams[0].blockers.push("bad"),d=>d.streams[0].evidence.origin="unknown",d=>d.streams[0].evidence.retained=true]) {
    const data=diagnostic();alter(data);assert.equal(energyReadinessModel(data,100).state,"unavailable");
  }
});
test("date millisecond parsing does not merge physically different microsecond timestamps",()=>{
  const data=diagnostic("different_microsecond_power_times");const model=energyReadinessModel(data,100);
  assert.equal(model.state,"inspected");assert.equal(model.commonTime,false);assert.equal(model.powerReason,"physical_time_mismatch");
});
test("individually eligible streams cannot hide a contradictory house balance",()=>{
  const model=energyReadinessModel(diagnostic("contradictory_balance"),100);
  assert.equal(model.state,"inspected");assert.equal(model.powerInputs,true);assert.equal(model.commonTime,true);
  assert.equal(model.powerBalance,false);assert.equal(model.powerReason,"contradictory_balance");
});
test("unknown authentication stays separate from measured origin and feature activation",()=>{
  const data=diagnostic("power_feature_disabled");const model=energyReadinessModel(data,100);
  assert.equal(model.powerBalance,true);assert.equal(model.powerApiEnabled,false);
  assert.ok(model.streams.every(s=>s.evidence.authentication==="unknown"));
});
test("Hungarian labels preserve specific blockers and unknown enums never become success",()=>{
  assert.equal(readinessRoleText("production"),"PV-termelés");assert.equal(readinessRoleText("other"),"Ismeretlen csatorna");
  assert.equal(readinessReasonText("unverified_origin"),"A mérési eredet nincs igazolva");assert.equal(readinessReasonText("other"),"Ismeretlen ellenőrzési eredmény");
});

test("unknown prototype names and non-string label codes always return plain fallback text",()=>{
  for (const code of ["constructor","toString","__proto__","hasOwnProperty","valueOf",null,undefined,{},42]) {
    assert.equal(readinessRoleText(code),"Ismeretlen csatorna");
    assert.equal(readinessReasonText(code),"Ismeretlen ellenőrzési eredmény");
  }
  assert.equal(readinessReasonText("contradictory_balance"),"Az adatok ellentmondó házfogyasztást adnának");
});
