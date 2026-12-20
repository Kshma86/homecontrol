import test from 'node:test';
import assert from 'node:assert/strict';
import { nanoWatchdogText } from '../src/features/irrigation/nanoWatchdog.mjs';
const now=1000000;
function live() {
  const item=json=>({timestamp:now/1000,retain:false,connection_generation:1,json});
  return {mqtt_connected:true,connection_generation:1,topics:{
    esp_diag:item({boot_id:'g'}),
    esp_nano_status:item({online:true,state_valid:true,last_status_sec_ago:0,gateway_boot_id:'g',
      request_protocol:3,request_session_ready:true,nano_boot_id:7,request_session:2,sample_request_session:2,
      watchdog:{known:true,enabled:true,timeout_ms:8000,reset_max_ms:16000,reset_code:4,age_sec:0}}),
  }};
}
test('fresh reset evidence displays watchdog and Nano boot',()=>assert.equal(nanoWatchdogText(live(),now),'WDT: 8 s | Nano boot: 7 | Reset: watchdog'));
test('unknown cause remains unknown',()=>{const x=live();x.topics.esp_nano_status.json.watchdog.reset_code=0;assert.match(nanoWatchdogText(x,now),/ismeretlen/);});
test('request reset has its own reason',()=>{const x=live();x.topics.esp_nano_status.json.watchdog.reset_code=5;assert.match(nanoWatchdogText(x,now),/kért újraindítás/);});
test('no watchdog metadata on older Nano remains absent',()=>{const x=live();delete x.topics.esp_nano_status.json.watchdog;assert.equal(nanoWatchdogText(x,now),null);});
test('stale, retained, invalid epoch or MQTT offline never display active watchdog',()=>{
  for(const mutate of [x=>x.mqtt_connected=false,x=>x.topics.esp_nano_status.retain=true,
    x=>x.topics.esp_nano_status.json.gateway_boot_id='old',x=>x.topics.esp_nano_status.json.request_session_ready=false,
    x=>x.topics.esp_nano_status.json.watchdog.age_sec=71]){
    const x=live();mutate(x);assert.equal(nanoWatchdogText(x,now),null);
  }
  assert.equal(nanoWatchdogText(live(),now+41000),null);
});
test('invalid watchdog codes and timings stay unknown',()=>{
  for(const change of [{reset_code:6},{reset_code:-1},{reset_code:NaN},{timeout_ms:0},{reset_max_ms:0},{age_sec:-1},{age_sec:NaN},{enabled:false},{known:false}]){
    const x=live();Object.assign(x.topics.esp_nano_status.json.watchdog,change);assert.equal(nanoWatchdogText(x,now),null);
  }
});
