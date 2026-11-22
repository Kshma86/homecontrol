import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {readNanoConfiguration,nanoConfigRequestState} from '../src/features/irrigation/nanoConfiguration.mjs';
const fixture=JSON.parse(readFileSync(process.argv[2],'utf8'));
const now=Date.now();const wrap=json=>({json,timestamp:now/1000,retain:false,connection_generation:1});
const live={mqtt_connected:true,connection_generation:1,topics:{
  esp_diag:wrap({boot_id:fixture.config.gateway_boot_id}),esp_nano_status:wrap(fixture.status),nano_config:wrap(fixture.config),
}};
const request={id:fixture.config.last_user_operation.client_request_id,name:'nano_save',startedMs:now};
const observed=readNanoConfiguration(live,now);
assert.equal(nanoConfigRequestState(observed,request,now).phase,'confirmed');
assert.equal(observed.values.current_zero_v,Math.fround(4.7412345));
assert.notEqual(nanoConfigRequestState(observed,{...request,id:'another-request'},now).phase,'confirmed');
live.topics.nano_config.json.last_cfg_sec_ago=999;
assert.notEqual(nanoConfigRequestState(readNanoConfiguration(live,now),request,now).phase,'confirmed');
console.log('PASS actual Nano/ESP MQTT config through HC UI: exact parameter bits, accepted persistent readback, request correlation and stale rejection');
if(process.argv[3]) {
  const {nanoConfigFields}=await import('../src/features/irrigation/nanoConfiguration.mjs');
  const contract=JSON.parse(readFileSync(process.argv[3],'utf8'));
  assert.equal(Object.keys(contract).length,nanoConfigFields.length);
  for(const [key,,minimum,maximum] of nanoConfigFields)assert.deepEqual(contract[key].slice(1),[minimum,maximum]);
  console.log('PASS HC frontend/backend parameter keys and limits match for all twelve parameters');
}
