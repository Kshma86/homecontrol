import test from 'node:test';
import assert from 'node:assert/strict';
import { readNanoObservations } from '../src/features/irrigation/nanoObservation.mjs';
const now = 1000000;
function fixture() {
  const wrap = json => ({ retain:false, timestamp:now/1000, connection_generation:1, json });
  return {mqtt_connected:true, connection_generation:1, topics:{
    esp_diag:wrap({boot_id:'g1'}),
    esp_nano_status:wrap({online:true,state_valid:true,last_status_sec_ago:0,gateway_boot_id:'g1',request_protocol:3,request_session_ready:true,nano_boot_id:2,request_session:4,sample_request_session:4,pump:1}),
    pump_metrics:wrap({state_valid:true,last_tele_sec_ago:0,gateway_boot_id:'g1',nano_boot_id:2,sample_request_session:4,pump:1,current_a:2}),
  }};
}
test('fresh stream data remains visible',()=>assert.equal(readNanoObservations(fixture(),now).metrics.json.current_a,2));
test('solar and tank updates cannot refresh Nano sample age',()=>{
  const live=fixture();live.topics.esp_nano_status.json.last_status_sec_ago=90;
  live.topics.solar={timestamp:now/1000,json:{battery_voltage:13}};live.topics.tank_level={timestamp:now/1000,json:{percent:50}};
  assert.equal(readNanoObservations(live,now).status.json,null);
});
test('a fresh republication cannot conceal an old measurement',()=>{
  const live=fixture();live.topics.pump_metrics.json.last_tele_sec_ago=100;
  const result=readNanoObservations(live,now);assert.equal(result.metrics.json,null);assert.ok(result.status.json);
});
test('local elapsed time expires Nano liveness without a new snapshot',()=>assert.equal(readNanoObservations(fixture(),now+41000).status.json,null));
test('retained, invalidated and previous connection data remain unknown',()=>{
  for(const mutate of [x=>x.retain=true,x=>x.json.state_valid=false,x=>x.connection_generation=0]) {
    const live=fixture();mutate(live.topics.esp_nano_status);assert.equal(readNanoObservations(live,now).metrics.json,null);
  }
});
test('different gateway boot or Nano session cannot supply physical readings',()=>{
  for(const [key,value] of [['gateway_boot_id','g0'],['nano_boot_id',1],['sample_request_session',3]]) {
    const live=fixture();live.topics.pump_metrics.json[key]=value;assert.equal(readNanoObservations(live,now).metrics.json,null);
  }
});
test('MQTT disconnection or unknown source age hides values',()=>{
  const live=fixture();live.mqtt_connected=false;assert.equal(readNanoObservations(live,now).status.json,null);
  live.mqtt_connected=true;delete live.topics.pump_metrics.json.last_tele_sec_ago;assert.equal(readNanoObservations(live,now).metrics.json,null);
});
test('a missing Nano or historical database row is never a live source',()=>assert.equal(readNanoObservations({mqtt_connected:true,topics:{}} ,now).status.json,null));

test('a modern session must be ready before readings are usable',()=>{
  const live=fixture();live.topics.esp_nano_status.json.request_session_ready=false;
  assert.equal(readNanoObservations(live,now).metrics.json,null);
});

test('common physical fields come from the most recent sample; invalid measurements stay unknown',()=>{
  const live=fixture();live.topics.esp_nano_status.json.last_status_sec_ago=10;
  live.topics.esp_nano_status.json.pump=0;live.topics.esp_nano_status.json.temp_c=20;
  live.topics.pump_metrics.json.temp_c=null;
  let result=readNanoObservations(live,now);assert.equal(result.physical.pump,1);assert.equal(result.physical.temp_c,null);
  live.topics.esp_nano_status.json.last_status_sec_ago=0;live.topics.pump_metrics.json.last_tele_sec_ago=10;
  result=readNanoObservations(live,now);assert.equal(result.physical.pump,0);
});
