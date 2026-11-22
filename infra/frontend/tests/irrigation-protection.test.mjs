import test from 'node:test';
import assert from 'node:assert/strict';
import {readNanoProtection} from '../src/features/irrigation/nanoProtection.mjs';
import {readNanoConfiguration,nanoConfigFields,nanoProtectionConfigFields} from '../src/features/irrigation/nanoConfiguration.mjs';
const now=1000000;
function fixture(){
 const wrap=json=>({json,timestamp:now/1000,retain:false,connection_generation:1});
 return {mqtt_connected:true,connection_generation:1,topics:{esp_diag:wrap({boot_id:'g'}),esp_nano_status:wrap({online:true,state_valid:true,last_status_sec_ago:0,gateway_boot_id:'g',request_protocol:3,request_session_ready:true,nano_boot_id:1,request_session:2,sample_request_session:2,protection:{supported:true,known:true,pump_overheat:true,temperature_warning:0,temperature_age_ms:1500,valve_fault_code:205,valve_drive:0,age_sec:2}})}};
}
test('separate pump and valve protection, original source age including receipt delay',()=>{
 const live=fixture();live.topics.esp_nano_status.timestamp-=3;
 const p=readNanoProtection(live,now);assert.equal(p.known,true);assert.equal(p.pump_overheat,true);assert.equal(p.valve_fault_code,205);assert.equal(p.temperatureAgeSec,6.5);
});
test('cached publication never renews stale guard; wrong connection/epoch and malformed fields remain unknown',()=>{
 const mutations=[x=>x.mqtt_connected=false,x=>x.topics.esp_nano_status.retain=true,x=>x.connection_generation=99,x=>x.topics.esp_nano_status.json.sample_request_session=99,x=>x.topics.esp_nano_status.json.gateway_boot_id='old'];
 for(const [key,value] of [['known',false],['pump_overheat',0],['temperature_warning',true],['temperature_warning',3],['valve_fault_code',77],['valve_drive',4],['age_sec',71],['age_sec',-1]])mutations.push(x=>x.topics.esp_nano_status.json.protection[key]=value);
 for(const mutate of mutations){const live=fixture();mutate(live);assert.equal(readNanoProtection(live,now).known,false);assert.equal(readNanoProtection(live,now).pump_overheat,null);}
});
test('warning-only missing temperature and valid zero fields remain visible',()=>{
 const live=fixture();Object.assign(live.topics.esp_nano_status.json.protection,{pump_overheat:false,temperature_warning:1,temperature_age_ms:null,valve_fault_code:0,valve_drive:0});
 const p=readNanoProtection(live,now);assert.equal(p.known,true);assert.equal(p.pump_overheat,false);assert.equal(p.temperatureAgeSec,null);
});
test('S11 requires all ten bound protection settings and valid relationships; older configuration stays readable',()=>{
 const live=fixture(),cfg={complete:true,verified:true,configuration_protocol:1,cfg_version:3,parameter_count:12,last_cfg_sec_ago:0,gateway_boot_id:'g',nano_boot_id:1,request_session:2,parameter_words:[]};
 const bits=new DataView(new ArrayBuffer(4));nanoConfigFields.forEach(([key,,min],i)=>{cfg[key]=min;bits.setFloat32(0,min,true);cfg.parameter_words.push(i<7?min:bits.getUint32(0,true));});
 live.topics.nano_config={json:cfg,timestamp:now/1000,retain:false,connection_generation:1};assert.equal(readNanoConfiguration(live,now).verified,true);
 cfg.protection_policy_supported=true;assert.equal(readNanoConfiguration(live,now).verified,false);
 cfg.protection_policy={complete:true,verified:true};nanoProtectionConfigFields.forEach(([key],i)=>cfg[key]=[70,60,2000,30000,1000,1,800,300,500,1][i]);
 assert.equal(readNanoConfiguration(live,now).protectionVerified,true);assert.equal(readNanoConfiguration(live,now).verified,true);
 cfg.pump_temp_recovery_c=70;assert.equal(readNanoConfiguration(live,now).verified,false);cfg.pump_temp_recovery_c=60;cfg.pump_temp_max_age_ms=1000;assert.equal(readNanoConfiguration(live,now).verified,false);
});
