import test from 'node:test';
import assert from 'node:assert/strict';
import { readSolar } from '../src/features/irrigation/irrigationSolar.mjs';
const live = () => ({ mqtt_connected:true, connection_generation:3, topics:{ esp_diag:{json:{boot_id:'e1'}},
  solar:{retain:false,timestamp:999,connection_generation:3,json:{measurement_protocol:1,gateway_boot_id:'e1',valid:true,
  state:'valid',sample_id:1,sample_age_sec:1,stale_after_ms:35000,battery_voltage:13,charge_current:0,pv_voltage:18,pv_current:0,controller_temp:25}} }});
test('zero charge current is a real measurement; Nano is not required for solar',()=>{
  const s=readSolar(live(),1000000);assert.equal(s.valid,true);assert.equal(s.charge_current,0);assert.equal(s.ageSec,2);
});
test('retained, old connection/boot, offline, future, missing and nonnumeric samples are unknown',()=>{
  const edits=[s=>s.topics.solar.retain=true,s=>s.connection_generation=4,s=>s.mqtt_connected=false,
    s=>s.topics.solar.timestamp=1001,s=>s.topics.solar.json.gateway_boot_id='old',s=>s.topics.solar.json.charge_current=null,
    s=>s.topics.solar.json.controller_temp='25',s=>s.topics.solar.json.measurement_protocol=true];
  for(const edit of edits){const s=live();edit(s);assert.equal(readSolar(s,1000000).valid,false);}
});
test('source age and receipt age expire independently; repeated MQTT does not freshen a sample',()=>{
  const s=live();s.topics.solar.json.sample_age_sec=35;
  assert.equal(readSolar(s,1000000).state,'stale');assert.equal(readSolar(s,1000000).battery_voltage,null);
  s.topics.solar.timestamp=1000;s.topics.solar.json.sample_age_sec=36;assert.equal(readSolar(s,1000000).valid,false);
  s.topics.solar.json.sample_id=2;s.topics.solar.json.sample_age_sec=1;assert.equal(readSolar(s,1000000).valid,true);
  assert.equal(readSolar(s,1041000).known,false);
});
test('a failed attempt immediately hides previous values without substituting zero',()=>{
  const s=live();Object.assign(s.topics.solar.json,{valid:false,state:'read_error'});
  const result=readSolar(s,1000000);assert.equal(result.known,true);assert.equal(result.valid,false);
  assert.equal(result.charge_current,null);assert.equal(result.state,'read_error');
});
