import test from 'node:test';
import assert from 'node:assert/strict';
import {readNanoSeason} from '../src/features/irrigation/nanoSeason.mjs';
const now=1000000;
function fixture() {
  const wrap=json=>({retain:false,timestamp:now/1000,connection_generation:1,json});
  return {mqtt_connected:true,connection_generation:1,topics:{
    esp_diag:wrap({boot_id:'g1'}),
    esp_nano_status:wrap({state_valid:true,online:true,last_status_sec_ago:0,
      gateway_boot_id:'g1',nano_boot_id:5,request_session:2,sample_request_session:2,
      request_protocol:3,request_session_ready:true,
      season:{known:true,profile:'winter',stored_profile:'winter',persistence_verified:true,age_sec:0}}),
  }};
}
test('Nano persisted Winter is shown independently of HC desired profile',()=>{
  const s=readNanoSeason(fixture(),now);assert.equal(s.profile,'winter');assert.equal(s.verified,true);
});
test('runtime Winter without saved evidence is never called persisted',()=>{
  const f=fixture();f.topics.esp_nano_status.json.season.stored_profile='summer';
  const s=readNanoSeason(f,now);assert.equal(s.known,true);assert.equal(s.verified,false);
});
test('old season inside a fresh status cannot appear current',()=>{
  const f=fixture();f.topics.esp_nano_status.json.season.age_sec=80;
  assert.equal(readNanoSeason(f,now).known,false);
});
test('offline, retained, old gateway and previous session become unknown',()=>{
  for(const change of [f=>f.mqtt_connected=false,f=>f.topics.esp_nano_status.retain=true,
    f=>f.topics.esp_diag.json.boot_id='g2',f=>f.topics.esp_nano_status.json.sample_request_session=1,
    f=>f.connection_generation=2]) {
    const f=fixture();change(f);assert.equal(readNanoSeason(f,now).known,false);
  }
});
test('old firmware with no season evidence stays unknown',()=>{
  const f=fixture();delete f.topics.esp_nano_status.json.season;
  assert.equal(readNanoSeason(f,now).known,false);
});
