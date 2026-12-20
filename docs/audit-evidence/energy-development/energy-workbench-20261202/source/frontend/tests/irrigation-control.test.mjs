import test from 'node:test';
import assert from 'node:assert/strict';
import {readNanoControl} from '../src/features/irrigation/nanoControl.mjs';
const now=1000000;
const fixture=()=>({mqtt_connected:true,connection_generation:1,topics:{esp_diag:{json:{boot_id:'g'}},
  esp_nano_status:{timestamp:1000,retain:false,connection_generation:1,json:{
    state_valid:true,online:true,serial_healthy:true,last_status_sec_ago:0,request_protocol:3,request_session_ready:true,
    gateway_boot_id:'g',nano_boot_id:5,request_session:2,sample_request_session:2,
    control:{supported:true,known:true,selected_mode:'auto',stored_mode:'auto',persistence_verified:true,generation:4,owner:'esp',age_sec:0}}}}});
test('Auto remains Auto under confirmed internal Fallback',()=>{
  const f=fixture();f.topics.esp_nano_status.json.control.owner='fallback';
  const c=readNanoControl(f,now);assert.equal(c.verified,true);assert.equal(c.selectedMode,'auto');assert.equal(c.owner,'fallback');
});
test('Manual requires its own saved evidence',()=>{
 const f=fixture();const c=f.topics.esp_nano_status.json.control;
 Object.assign(c,{selected_mode:'manual',owner:'manual'});
 assert.equal(readNanoControl(f,now).verified,false);
 c.stored_mode='manual';assert.equal(readNanoControl(f,now).verified,true);
});
test('stale, retained, old session and offline never claim confirmed Fallback',()=>{
 for(const mutate of [f=>f.mqtt_connected=false,f=>f.topics.esp_nano_status.timestamp-=41,
  f=>f.topics.esp_nano_status.json.control.age_sec=71,f=>f.topics.esp_nano_status.retain=true,
  f=>f.topics.esp_nano_status.json.sample_request_session=1]) {
  const f=fixture();f.topics.esp_nano_status.json.control.owner='fallback';mutate(f);
  assert.equal(readNanoControl(f,now).known,false);
 }
});
test('legacy/unknown and contradictory authority cannot become saved selection',()=>{
 for(const mutate of [c=>c.supported=false,c=>c.owner='manual',c=>c.generation=0,c=>c.known=false]) {
  const f=fixture();mutate(f.topics.esp_nano_status.json.control);
  assert.equal(readNanoControl(f,now).verified,false);
 }
});
