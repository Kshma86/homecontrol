import test from 'node:test';
import assert from 'node:assert/strict';
import {readNanoConfiguration,nanoConfigRequestState,nanoConfigFields,configValueText} from '../src/features/irrigation/nanoConfiguration.mjs';
const now=1000000;
function fixture() {
  const wrap=json=>({retain:false,timestamp:now/1000,connection_generation:1,json});
  const operation={client_request_id:'cfg-1',command:'CFG_SAVE',phase:'confirmed',accepted:true,persistence_verified:true,request_id:9,gateway_boot_id:'g1',nano_boot_id:1,request_session:2};
  const cfg={complete:true,verified:true,configuration_protocol:1,cfg_version:3,parameter_count:12,last_cfg_sec_ago:0,gateway_boot_id:'g1',nano_boot_id:1,request_session:2,operation,last_user_operation:operation};
  cfg.parameter_words=[];const bits=new DataView(new ArrayBuffer(4));
  nanoConfigFields.forEach(([key,,minimum],index)=>{cfg[key]=minimum;bits.setFloat32(0,minimum,true);cfg.parameter_words.push(index<7?minimum:bits.getUint32(0,true));});
  return {mqtt_connected:true,connection_generation:1,topics:{
    esp_diag:wrap({boot_id:'g1'}),
    esp_nano_status:wrap({online:true,state_valid:true,last_status_sec_ago:0,gateway_boot_id:'g1',request_protocol:3,request_session_ready:true,nano_boot_id:1,request_session:2,sample_request_session:2}),
    nano_config:wrap(cfg),
  }};
}
const request={id:'cfg-1',name:'nano_save',startedMs:now};
function state(live,r=request,at=now){return nanoConfigRequestState(readNanoConfiguration(live,at),r,at);}
test('complete accepted readback with persistence evidence confirms SAVE',()=>assert.equal(state(fixture()).phase,'confirmed'));
test('sent/accepted-only phases never claim a saved value',()=>{
  for(const phase of ['sent','accepted_waiting_snapshot']) {
    const live=fixture();live.topics.nano_config.json.last_user_operation.phase=phase;
    assert.equal(state(live).phase,phase);
  }
});
test('another user request cannot complete the current request',()=>assert.equal(state(fixture(),{...request,id:'cfg-2'}).phase,'sent'));
test('EEPROM success needs explicit persistence evidence and exact command',()=>{
  for(const [key,value] of [['persistence_verified',false],['accepted',false],['command','CFG_GET'],['request_id',true]]) {
    const live=fixture();live.topics.nano_config.json.last_user_operation[key]=value;
    assert.equal(state(live).phase,'unknown');
  }
});
test('partial snapshot, missing parameter or unverified legacy data cannot confirm SAVE',()=>{
  for(const mutate of [x=>x.complete=false,x=>delete x.current_zero_v,x=>x.verified=false,x=>x.configuration_protocol=0]) {
    const live=fixture();mutate(live.topics.nano_config.json);assert.equal(state(live).phase,'unknown');
  }
});
test('retained, old connection, stale source, offline and prior boot data cannot confirm',()=>{
  for(const mutate of [x=>x.topics.nano_config.retain=true,x=>x.connection_generation=2,x=>x.topics.nano_config.json.last_cfg_sec_ago=999,
    x=>x.mqtt_connected=false,x=>x.topics.nano_config.json.nano_boot_id=2,x=>x.topics.nano_config.json.request_session=3]) {
    const live=fixture();mutate(live);assert.notEqual(state(live).phase,'confirmed');
  }
});
test('missing result times out as unknown even if the browser receives no new snapshot',()=>assert.equal(state({mqtt_connected:false},request,now+21000).phase,'unknown'));
test('SET confirmation cannot be mistaken for another key',()=>{
  const live=fixture();Object.assign(live.topics.nano_config.json.last_user_operation,{command:'CFG_SET',requested_key:'current_zero_v'});
  assert.equal(state(live,{...request,name:'nano_set',key:'supply_offset_v'}).phase,'unknown');
});
test('display/input text preserves float32 including small values and negative zero',()=>{
  for(const value of [4.74,4.7412345,11.8,0.000000013,1.40129846e-45,-0,3600000]) {
    const exact=Math.fround(value);assert.ok(Object.is(Math.fround(Number(configValueText(exact))),exact));
  }
  assert.equal(configValueText(Math.fround(4.74)),'4.74');
});

test('a matching pending operation also expires locally without a new snapshot',()=>{
  const live=fixture();live.topics.nano_config.json.last_user_operation.phase='sent';
  assert.equal(state(live,request,now+21000).phase,'unknown');
});
test('an explicitly correlated ESP busy rejection is visible even if Nano is offline',()=>{
  const live=fixture();live.topics.esp_nano_status.json.online=false;
  live.topics.cmd_ack={retain:false,timestamp:now/1000,connection_generation:1,json:{client_request_id:'cfg-1',gateway_boot_id:'g1',channel:'config',stage:'rejected',accepted:false,message:'nano command busy'}};
  assert.equal(state(live).phase,'rejected');
});

test('a correlated Nano rejection is identified as a Nano result',()=>{
  const live=fixture();live.topics.cmd_ack={retain:false,timestamp:now/1000,connection_generation:1,json:{client_request_id:'cfg-1',gateway_boot_id:'g1',channel:'config',stage:'rejected',accepted:false,request_protocol:3,message:'EEPROM_VERIFY_FAILED'}};
  assert.match(state(live).label,/Nano/);
});
