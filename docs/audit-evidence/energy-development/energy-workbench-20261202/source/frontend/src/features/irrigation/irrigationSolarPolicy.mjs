export const limits={max_charge_current_ma:[0,50000],min_pv_voltage_mv:[0,60000],start_battery_voltage_mv:[5000,30000],stop_battery_voltage_mv:[5000,29999],max_solar_age_s:[5,3600],run_limit_s:[1,21600],cooldown_s:[1,21600],start_confirm_s:[0,300]};
export const defaults={enabled:false,cycle_enabled:true,max_charge_current_ma:1000,min_pv_voltage_mv:15000,start_battery_voltage_mv:12200,stop_battery_voltage_mv:11800,max_solar_age_s:180,run_limit_s:1800,cooldown_s:600,start_confirm_s:20};
export const policyLabels={unknown:'Nincs friss ESP-szabályadat',disabled:'Kikapcsolva',waiting_nano:'Friss Nano-állapotra vár',winter:'Winter – pumpa tiltva',manual_bypass:'Manual – kézi vezérlés',run_limit:'Auto futáskorlát elérve',startup_cooldown:'Újraindítás utáni szünet',cooldown:'Pihenőidő',solar_unavailable_nano_protections:'Solar nem elérhető – Nano-védelmek érvényesek',battery_low:'Alacsony solar akkufeszültség',pv_low:'Kevés napelemfeszültség',charge_high:'Indításhoz túl nagy töltőáram',qualifying:'Indítási feltételek ellenőrzése',running:'Auto futás engedélyezett',ready:'Auto töltés engedélyezett'};
export function validateSettings(data){
 if(!data||typeof data.enabled!=='boolean'||typeof data.cycle_enabled!=='boolean')throw new Error('Hibás engedélyezési beállítás.');
 for(const [key,[min,max]] of Object.entries(limits))if(!Number.isInteger(data[key])||data[key]<min||data[key]>max)throw new Error('Érvénytelen érték: '+key);
 if(data.stop_battery_voltage_mv>=data.start_battery_voltage_mv)throw new Error('A leállítási feszültség legyen kisebb az indításinál.');
 return Object.fromEntries(['enabled','cycle_enabled',...Object.keys(limits)].map(key=>[key,data[key]]));
}
export function settingsCrc(data){
 let hash=2166136261;
 for(const word of [0x53313042,Number(data.enabled),...Object.keys(limits).map(key=>data[key]),Number(data.cycle_enabled)])for(let i=0;i<4;i++)hash=Math.imul(hash^((word>>>(8*i))&255),16777619)>>>0;
 return hash;
}
export function readSolarPolicy(live,nowMs=Date.now()){
 const empty={known:false,settings:null,permission:null,reason:'unknown'};
 const trusted=name=>{
  const item=live?.topics?.[name],age=nowMs/1000-item?.timestamp;
  return live?.mqtt_connected&&live.connection_generation&&item?.connection_generation===live.connection_generation&&item.retain===false&&Number.isFinite(age)&&age>=0&&age<=40?{raw:item.json,age}:null;
 };
 const item=trusted('solar'),diag=trusted('esp_diag'),raw=item?.raw,p=raw?.policy;
 if(!p||p.policy_protocol!==1||!raw.gateway_boot_id||raw.gateway_boot_id!==diag?.raw?.boot_id)return empty;
 try{
  const settings=validateSettings(p.settings);
  if(!Number.isInteger(p.settings_crc)||p.settings_crc!==settingsCrc(settings))return empty;
  if(['permission','nano_state_known','settings_persisted'].some(key=>typeof p[key]!=='boolean'))return empty;
  for(const [key,max] of [['run_elapsed_s',9007199254740],['cooldown_remaining_s',21600],['qualify_remaining_s',300],['decision_age_ms',40000],['effective_max_solar_age_ms',3600000]])if(!Number.isInteger(p[key])||p[key]<0||p[key]>max)return empty;
  if(item.age+p.decision_age_ms/1000>40||!Object.hasOwn(policyLabels,p.reason)||p.reason==='unknown'||typeof p.last_request_id!=='string'||!/^[-\w]{0,39}$/.test(p.last_request_id))return empty;
  if(typeof raw.automatic_pump_permit!=='boolean'||p.permission!==raw.automatic_pump_permit||p.reason!==raw.permission_reason)return empty;
  return {...p,settings,known:true,gateway_boot_id:raw.gateway_boot_id,ageSec:item.age+p.decision_age_ms/1000};
 }catch{return empty;}
}
export function legacySettings(config){
 return validateSettings({...defaults,enabled:config?.enabled===true,
  max_charge_current_ma:Math.round((config?.max_charge_current_a??1)*1000),min_pv_voltage_mv:Math.round((config?.min_pv_voltage_v??15)*1000),
  start_battery_voltage_mv:Math.round((config?.min_battery_voltage_v??12.2)*1000),stop_battery_voltage_mv:Math.round((config?.stop_battery_voltage_v??11.8)*1000),
  max_solar_age_s:config?.max_telemetry_age_seconds??180,run_limit_s:Math.round((config?.batch_minutes??30)*60),cooldown_s:Math.round((config?.cooldown_minutes??10)*60)});
}
export function requestConfirmed(policy,request){
 return !!(request&&policy.known&&policy.gateway_boot_id===request.boot&&policy.last_request_id===request.id&&
  (request.name==='solar_policy_get'||policy.settings_persisted&&Object.keys(defaults).every(key=>policy.settings[key]===request.settings[key])));
}
