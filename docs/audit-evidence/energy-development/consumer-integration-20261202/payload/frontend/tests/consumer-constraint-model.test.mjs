import test from 'node:test';
import assert from 'node:assert/strict';
import { emptyValues, documentFromValues, valuesFromDocument, editorRecord,
  checkedSimulation, simulationReason, simulationExpired } from '../src/features/powerWall/consumerConstraintModel.mjs';

const record = () => ({entity_id:1,revision:1,state:'draft',energy_control_approved:false,
  can_issue_energy_commands:false,document_sha256:'a'.repeat(64),actor:'operator',reason:'r',
  created_at:'2026-12-02T10:00:00Z',document:documentFromValues(emptyValues())});
const simulation = () => ({ok:true,entity_id:1,revision:1,simulation:{
  schema:'hc.energy.consumer.simulation.v1',status:'feasible',draft_sha256:'a'.repeat(64),
  scope:'single_contiguous_run_timing_and_capability',reasons:[],missing:[],
  energy_control_approved:false,can_issue_energy_commands:false,
  physical_balance_verified:false,comfort_and_safety_verified:false}});

test('empty controls preserve null and unknown power',()=>{
  const doc=documentFromValues(emptyValues());assert.equal(doc.control.can_stop,null);
  assert.equal(doc.timing.min_on_seconds,null);assert.equal(doc.power.basis,'unknown');
  assert.deepEqual(valuesFromDocument(doc),emptyValues());
});
test('explicit false and zero remain explicit values',()=>{
  const values=emptyValues();values['control.can_start']='false';values['timing.min_on_seconds']='0';
  const doc=documentFromValues(values);assert.equal(doc.control.can_start,false);assert.equal(doc.timing.min_on_seconds,0);
  assert.deepEqual(valuesFromDocument(doc),values);
});
test('decimal power accepted without rounding integer durations',()=>{
  const values=emptyValues();values['power.watts']='123.5';assert.equal(documentFromValues(values).power.watts,123.5);
  values['timing.max_on_seconds']='1.5';assert.throws(()=>documentFromValues(values));
});
test('bad numeric notation and oversize integer fail',()=>{
  for(const text of ['Infinity','NaN','1e3','-1','9007199254740992']) {
    const values=emptyValues();values['priority']=text;assert.throws(()=>documentFromValues(values));
  }
});
test('timestamps require explicit timezone and valid parse',()=>{
  for(const text of ['2026-12-02T10:00:00','tomorrow','2026-99-02T10:00:00Z']) {
    const values=emptyValues();values['timing.deadline']=text;assert.throws(()=>documentFromValues(values));
  }
  const values=emptyValues();values['timing.deadline']='2026-12-02T10:00:00+01:00';
  assert.equal(documentFromValues(values).timing.deadline,values['timing.deadline']);
});
test('record binds entity draft state and false execution flags',()=>{
  assert.equal(editorRecord(record(),1).revision,1);
  for(const patch of [{entity_id:2},{state:'approved'},{energy_control_approved:true},{can_issue_energy_commands:true},{revision:0}])
    assert.throws(()=>editorRecord({...record(),...patch},1));
});
test('missing nested fields never become editable defaults',()=>{
  const value=record();delete value.document.control.can_stop;assert.throws(()=>editorRecord(value,1));
});
test('simulation must match saved entity revision digest',()=>{
  assert.equal(checkedSimulation(simulation(),1,1,'a'.repeat(64)).status,'feasible');
  for(const args of [[2,1,'a'.repeat(64)],[1,2,'a'.repeat(64)],[1,1,'b'.repeat(64)]])
    assert.throws(()=>checkedSimulation(simulation(),...args));
});
test('unknown simulation codes and implicit approval fail closed',()=>{
  for(const patch of [{reasons:['unknown']},{can_issue_energy_commands:true},{comfort_and_safety_verified:true}]) {
    const data=simulation();Object.assign(data.simulation,patch);
    assert.throws(()=>checkedSimulation(data,1,1,'a'.repeat(64)));
  }
});
test('contradictory status and reasons fail closed',()=>{
  for(const patch of [{status:'feasible',missing:['state_unavailable']},{status:'blocked'},
    {status:'insufficient_data'},{status:'insufficient_data',missing:['state_unavailable'],reasons:['not_switchable']}]) {
    const data=simulation();Object.assign(data.simulation,patch);
    assert.throws(()=>checkedSimulation(data,1,1,'a'.repeat(64)));
  }
});
test('reason explanations distinguish override and unknown state',()=>{
  assert.match(simulationReason('manual_override_active'),/Kézi/);
  assert.match(simulationReason('state_unavailable'),/Nincs igazolt/);
});
test('simulation receipt expires after 30 seconds and on invalid monotonic clock',()=>{
  assert.equal(simulationExpired(100,30100),false);assert.equal(simulationExpired(100,30101),true);
  assert.equal(simulationExpired(100,99),true);assert.equal(simulationExpired(null,100),true);
});
