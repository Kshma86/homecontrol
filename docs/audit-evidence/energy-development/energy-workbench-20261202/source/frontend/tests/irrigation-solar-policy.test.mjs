import test from 'node:test';
import assert from 'node:assert/strict';
import {defaults,validateSettings,settingsCrc,readSolarPolicy,requestConfirmed,legacySettings} from '../src/features/irrigation/irrigationSolarPolicy.mjs';
function fixture(){
 const item=json=>({json,timestamp:999,retain:false,connection_generation:3});
 const policy={policy_protocol:1,settings:{...defaults},settings_crc:settingsCrc(defaults),permission:true,settings_persisted:true,nano_state_known:true,reason:'disabled',run_elapsed_s:0,cooldown_remaining_s:0,qualify_remaining_s:0,decision_age_ms:0,effective_max_solar_age_ms:35000,last_request_id:'req1'};
 return {mqtt_connected:true,connection_generation:3,topics:{esp_diag:item({boot_id:'esp1'}),solar:item({gateway_boot_id:'esp1',automatic_pump_permit:true,permission_reason:'disabled',policy})}};
}
test('strict settings; zero entry current is valid; stop below start',()=>{
 assert.equal(validateSettings({...defaults,max_charge_current_ma:0}).max_charge_current_ma,0);
 for(const patch of [{enabled:1},{run_limit_s:0},{start_confirm_s:301},{stop_battery_voltage_mv:12200},{max_charge_current_ma:NaN}])assert.throws(()=>validateSettings({...defaults,...patch}));
});
test('fresh policy is independent from solar measurement availability',()=>assert.equal(readSolarPolicy(fixture(),1000000).known,true));
test('readback requires epoch, boot, age, strict metadata and matching CRC',()=>{
 for(const modify of [x=>x.mqtt_connected=false,x=>x.topics.solar.retain=true,x=>x.topics.solar.connection_generation=2,x=>x.topics.solar.timestamp=950,x=>x.topics.esp_diag.timestamp=950,x=>x.topics.solar.json.gateway_boot_id='old',x=>x.topics.solar.json.policy.settings_crc++,x=>x.topics.solar.json.policy.permission=1,x=>x.topics.solar.json.policy.decision_age_ms=40000,x=>x.topics.solar.json.policy.settings.enabled=true,x=>x.topics.solar.json.permission_reason='ready']){
  const data=fixture();modify(data);assert.equal(readSolarPolicy(data,1000000).known,false);
 }
});
test('saved status needs request, same boot, persistence and all expected settings; ACK alone is insufficient',()=>{
 const policy=readSolarPolicy(fixture(),1000000),request={id:'req1',boot:'esp1',name:'solar_policy_set',settings:{...defaults}};
 assert.equal(requestConfirmed(policy,request),true);
 assert.equal(requestConfirmed({...policy,known:false},request),false);
 assert.equal(requestConfirmed({...policy,settings_persisted:false},request),false);
 assert.equal(requestConfirmed({...policy,gateway_boot_id:'esp2'},request),false);
 assert.equal(requestConfirmed(policy,{...request,id:'old'}),false);
 assert.equal(requestConfirmed(policy,{...request,settings:{...defaults,enabled:true}}),false);
});
test('legacy conversion preserves disabled and original maximum current semantics',()=>{
 const data=legacySettings({enabled:false,max_charge_current_a:1,batch_minutes:30,cooldown_minutes:10,min_pv_voltage_v:15,min_battery_voltage_v:12.2,stop_battery_voltage_v:11.8,max_telemetry_age_seconds:180});
 assert.deepEqual(data,defaults);
});
