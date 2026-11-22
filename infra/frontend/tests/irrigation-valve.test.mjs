import test from 'node:test';
import assert from 'node:assert/strict';
import {readNanoValveGuard} from '../src/features/irrigation/nanoValve.mjs';
import {readNanoConfiguration,nanoConfigFields,nanoValveConfigFields} from '../src/features/irrigation/nanoConfiguration.mjs';
const now=1000000;
function fixture() {
 const wrap=json=>({json,timestamp:now/1000,retain:false,connection_generation:1});
 const status={online:true,state_valid:true,last_status_sec_ago:0,gateway_boot_id:'g',request_protocol:3,request_session_ready:true,nano_boot_id:1,request_session:2,sample_request_session:2,
  valve_guard:{supported:true,known:true,block_reason:'manual_valve_not_closed',elapsed_ms:10000,max_open_ms:18000000,close_reason:0,age_sec:1}};
 return {mqtt_connected:true,connection_generation:1,topics:{esp_diag:wrap({boot_id:'g'}),esp_nano_status:wrap(status)}};
}
test('fresh bound Nano valve guard shows local blocking reason and independent limit',()=>{
 const guard=readNanoValveGuard(fixture(),now);assert.equal(guard.known,true);assert.match(guard.label,/kézi csap/);assert.equal(guard.max_open_ms,18000000);
});
test('new STATUS publication cannot refresh an old valve guard',()=>{
 const live=fixture();live.topics.esp_nano_status.json.valve_guard.age_sec=80;assert.equal(readNanoValveGuard(live,now).known,false);
});
test('unknown, retained, previous connection/epoch, offline and malformed valve data remain unknown',()=>{
 for(const mutate of [x=>x.topics.esp_nano_status.retain=true,x=>x.mqtt_connected=false,x=>x.connection_generation=2,x=>x.topics.esp_nano_status.json.sample_request_session=1,
  x=>x.topics.esp_nano_status.json.valve_guard.known=false,x=>x.topics.esp_nano_status.json.valve_guard.max_open_ms=0,x=>x.topics.esp_nano_status.json.valve_guard.block_reason='invalid']) {
  const live=fixture();mutate(live);assert.equal(readNanoValveGuard(live,now).known,false);
 }
});
test('S09 config requires complete policy; legacy common configuration remains readable',()=>{
 const live=fixture();const cfg={complete:true,verified:true,configuration_protocol:1,cfg_version:3,parameter_count:12,last_cfg_sec_ago:0,gateway_boot_id:'g',nano_boot_id:1,request_session:2,parameter_words:[]};
 const bits=new DataView(new ArrayBuffer(4));nanoConfigFields.forEach(([key,,min],i)=>{cfg[key]=min;bits.setFloat32(0,min,true);cfg.parameter_words.push(i<7?min:bits.getUint32(0,true));});
 live.topics.nano_config={json:cfg,timestamp:now/1000,retain:false,connection_generation:1};assert.equal(readNanoConfiguration(live,now).verified,true);
 cfg.valve_policy_supported=true;assert.equal(readNanoConfiguration(live,now).verified,false);
 cfg.valve_policy={complete:true,verified:true};nanoValveConfigFields.forEach(([key,,min])=>cfg[key]=min);
 assert.equal(readNanoConfiguration(live,now).valveVerified,true);assert.equal(readNanoConfiguration(live,now).verified,true);
 cfg.valve_manual_auto_close=2;assert.equal(readNanoConfiguration(live,now).verified,false);
});
