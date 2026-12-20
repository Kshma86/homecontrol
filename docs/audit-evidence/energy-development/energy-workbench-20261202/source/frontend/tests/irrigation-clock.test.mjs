import test from 'node:test';
import assert from 'node:assert/strict';
import {markObservationReceived,observationTime} from '../src/observationClock.mjs';
import {readNanoObservations} from '../src/features/irrigation/nanoObservation.mjs';
const epoch=1700000000000;
function fixture(){
 const wrap=json=>({timestamp:epoch/1000,retain:false,connection_generation:1,json});
 return {_context:{section:'irrigation',live_built_at:new Date(epoch).toISOString()},live:{mqtt_connected:true,connection_generation:1,topics:{
  esp_diag:wrap({boot_id:'boot'}),esp_nano_status:wrap({online:true,last_status_sec_ago:1,gateway_boot_id:'boot'}),
  pump_metrics:wrap({state_valid:true,last_tele_sec_ago:2,gateway_boot_id:'boot',voltage_12v:12.5})}}};
}
test('server clock plus monotonic elapsed remains independent of browser wall clock and jumps',()=>{
 const data=fixture();markObservationReceived(data,100,180);
 const original=Date.now;
 try{for(const skew of [-86400000,-15000,0,15000,86400000]){
  Date.now=()=>epoch+skew;
  assert.equal(readNanoObservations(data.live,observationTime(data,180)).metrics.json.voltage_12v,12.5);
  assert.equal(observationTime(data,1180),epoch+1080);
 }}finally{Date.now=original;}
});
test('whole request delay counts towards age; a late response cannot appear fresh',()=>{
 const data=fixture();markObservationReceived(data,100,30100);
 assert.equal(readNanoObservations(data.live,observationTime(data,30100)).metrics.reason,'stale');
});
test('same cached response keeps its original clock anchor after repeated renders and reads',()=>{
 const data=fixture();markObservationReceived(data,0,100);markObservationReceived(data,30000,30100);
 assert.equal(observationTime(data,30100),epoch+30100);
 assert.equal(readNanoObservations(data.live,observationTime(data,30100)).metrics.json,null);
});
test('samples expire locally without another API response at the original thresholds',()=>{
 const data=fixture();markObservationReceived(data,0,100);
 assert.ok(readNanoObservations(data.live,observationTime(data,23000)).metrics.json);
 assert.equal(readNanoObservations(data.live,observationTime(data,23001)).metrics.reason,'stale');
 assert.equal(readNanoObservations(data.live,observationTime(data,41000)).online,null);
});
test('a response arriving after a previous UI tick uses current monotonic time',()=>{
 const data=fixture();markObservationReceived(data,1000,1300);
 assert.ok(Number.isNaN(observationTime(data,900)));
 assert.ok(readNanoObservations(data.live,observationTime(data,1300)).metrics.json);
});
test('invalid server metadata, invalid transport timing and future MQTT receipt stay unknown',()=>{
 for(const time of [undefined,'bad']){const data=fixture();data._context.live_built_at=time;markObservationReceived(data,0,100);assert.ok(Number.isNaN(observationTime(data,100)));}
 const data=fixture();markObservationReceived(data,100,0);assert.ok(Number.isNaN(observationTime(data,100)));
 const future=fixture();future.live.topics.pump_metrics.timestamp+=1;markObservationReceived(future,0,100);
 assert.equal(readNanoObservations(future.live,observationTime(future,100)).metrics.reason,'stale');
});
test('bootstrap and direct context responses use the same section identity without changing payload',()=>{
 const data=fixture(),before=JSON.stringify(data);markObservationReceived({irrigation:data},0,100);
 assert.equal(observationTime(data,100),epoch+100);assert.equal(JSON.stringify(data),before);
});
