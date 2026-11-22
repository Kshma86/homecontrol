import { readNanoObservations } from './nanoObservation.mjs';

export const nanoConfigFields = [
  ['heartbeat_timeout_ms','Heartbeat timeout [ms]',1000,120000],
  ['pump_min_off_ms','Pump min off [ms]',1000,300000],
  ['pump_start_debounce_ms','Pump start debounce [ms]',100,60000],
  ['pump_max_runtime_ms','Pump max runtime [ms]',1000,3600000],
  ['sensor_conflict_warn_ms','Conflict warn [ms]',50,60000],
  ['sensor_conflict_fault_ms','Conflict fault [ms]',100,600000],
  ['sensor_conflict_clear_ms','Conflict clear [ms]',50,60000],
  ['current_zero_v','Current zero [V]',0,5],
  ['current_max_valid_a','Current max [A]',0.1,100],
  ['supply_divider_ratio','12V divider ratio',0.5,20],
  ['supply_offset_v','12V offset [V]',-5,5],
  ['supply_min_voltage_v','12V min fault [V]',0,30],
];
export const nanoValveConfigFields = [
  ['valve_max_open_ms','Csap max. folyamatos nyitvatartás [ms]',1000,86400000],
  ['valve_move_timeout_ms','Csap mozgatási időkorlát [ms]',1000,120000],
  ['valve_manual_auto_close','Kézi csap nyitásakor automatikus zárás [0/1]',0,1],
  ['valve_recovery_mv','Csapnyitás visszaengedési hiszterézis [mV]',0,5000],
];
export const nanoProtectionConfigFields = [
  [
    "pump_temp_limit_c",
    "FET-hőtiltás [°C]",
    10,
    110
  ],
  [
    "pump_temp_recovery_c",
    "FET automatikus visszaengedés [°C alatt]",
    0,
    109
  ],
  [
    "pump_temp_trip_ms",
    "FET túllépési idő [ms]",
    0,
    60000
  ],
  [
    "pump_temp_max_age_ms",
    "Hőmérés frissességi határ [ms]",
    2000,
    60000
  ],
  [
    "pump_temp_interval_ms",
    "Hőmérési időköz [ms]",
    250,
    10000
  ],
  [
    "pump_temp_protection",
    "Pumpa hővédelem [0/1]",
    0,
    1
  ],
  [
    "valve_current_limit_ma",
    "Csapmotor túláramhatár [mA]",
    50,
    5000
  ],
  [
    "valve_current_trip_ms",
    "Csapmotor túláram ideje [ms]",
    0,
    5000
  ],
  [
    "valve_current_start_ms",
    "Csapmotor indulási türelem [ms]",
    0,
    5000
  ],
  [
    "valve_current_protection",
    "Csapmotor áramvédelem [0/1]",
    0,
    1
  ]
];
export const configOriginLabels = ['Indulási alapértékek','Indulás EEPROM-ból','Kézi beállítás','Automatikus nullpontkalibráció','EEPROM betöltése','Alapértékek a RAM-ban','Ellenőrzött mentés','Sikertelen mentés'];
export function configValueText(value) {
  if(typeof value !== 'number' || !Number.isFinite(value))return '—';
  if(Object.is(value,-0))return '-0';
  for(let digits=1;digits<=9;digits++) {
    const candidate=Number(value.toPrecision(digits));
    if(Object.is(Math.fround(candidate),Math.fround(value)))return String(candidate);
  }
  return String(value);
}

export function readNanoConfiguration(live, nowMs = Date.now()) {
  const item=live?.topics?.nano_config;
  const raw=item?.json;
  const status=live?.topics?.esp_nano_status?.json;
  const receiptAge=Number.isFinite(item?.timestamp)?nowMs/1000-item.timestamp:NaN;
  let trusted=live?.mqtt_connected===true && item?.retain===false && Boolean(live.connection_generation) &&
    item?.connection_generation===live.connection_generation && Number.isFinite(receiptAge) && receiptAge>=0 && receiptAge<=120 &&
    raw && typeof raw==='object' && !Array.isArray(raw) && readNanoObservations(live,nowMs).online===true;
  const modern=raw?.configuration_protocol===1;
  if(trusted && modern) trusted=raw.gateway_boot_id===status?.gateway_boot_id && raw.nano_boot_id===status?.nano_boot_id && raw.request_session===status?.request_session;
  const sourceAge=raw?.last_cfg_sec_ago;
  const ageSec=Number.isFinite(sourceAge)&&sourceAge>=0?sourceAge+receiptAge:null;
  const current=Boolean(trusted && raw.complete===true && raw.invalidated!==true && ageSec!==null && ageSec<=120);
  const words=raw?.parameter_words;
  const exactWords=Array.isArray(words) && words.length===12 && words.every(value=>Number.isInteger(value)&&value>=0&&value<=0xffffffff);
  let values=current?raw:null;
  if(current && modern && exactWords) {
    values={...raw};const bits=new DataView(new ArrayBuffer(4));
    nanoConfigFields.forEach(([key],index)=>{bits.setUint32(0,words[index],true);values[key]=index<7?words[index]:bits.getFloat32(0,true);});
  }
  const valvePolicy=raw?.valve_policy;
  const valveVerified=Boolean(current && raw?.valve_policy_supported===true && valvePolicy?.complete===true && valvePolicy.verified===true &&
    nanoValveConfigFields.every(([key,,minimum,maximum])=>Number.isInteger(raw[key])&&raw[key]>=minimum&&raw[key]<=maximum));
  const protectionPolicy=raw?.protection_policy;
  const protectionVerified=Boolean(current && raw?.protection_policy_supported===true && protectionPolicy?.complete===true && protectionPolicy.verified===true &&
    nanoProtectionConfigFields.every(([key,,minimum,maximum])=>Number.isInteger(raw[key])&&raw[key]>=minimum&&raw[key]<=maximum) &&
    raw.pump_temp_recovery_c<raw.pump_temp_limit_c && raw.pump_temp_interval_ms+1000<=raw.pump_temp_max_age_ms);
  const verified=current && (raw?.protection_policy_supported!==true || protectionVerified) && (raw?.valve_policy_supported!==true || valveVerified) && modern && exactWords && raw.verified===true && raw.cfg_version===3 && raw.parameter_count===12 &&
    nanoConfigFields.every(([key,,minimum,maximum])=>typeof values[key]==='number'&&Number.isFinite(values[key])&&values[key]>=minimum&&values[key]<=maximum&&typeof raw[key]==='number'&&Number.isFinite(raw[key]));
  const operation=raw?.last_user_operation?.client_request_id ? raw.last_user_operation : raw?.operation;
  const operationTrusted=Boolean(trusted && operation && operation.gateway_boot_id===raw.gateway_boot_id &&
    operation.nano_boot_id===raw.nano_boot_id && operation.request_session===raw.request_session);
  const ackItem=live?.topics?.cmd_ack;const ack=ackItem?.json;
  const ackAge=Number.isFinite(ackItem?.timestamp)?nowMs/1000-ackItem.timestamp:NaN;
  const ackFresh=live?.mqtt_connected===true && ackItem?.retain===false && Boolean(live.connection_generation) &&
    ackItem?.connection_generation===live.connection_generation && Number.isFinite(ackAge) && ackAge>=0 && ackAge<=40 &&
    ack?.gateway_boot_id===live?.topics?.esp_diag?.json?.boot_id;
  return {current,verified,valveVerified,protectionVerified,values,operation:operationTrusted?operation:null,ack:ackFresh?ack:null,ageSec};
}

export function nanoConfigRequestState(observation, request, nowMs = Date.now()) {
  if(!request)return null;
  const ack=observation.ack;
  if(ack?.client_request_id===request.id && ack.channel==='config' && ack.stage==='rejected' && ack.accepted===false)
    return {phase:'rejected',label:ack.request_protocol===3?'A Nano elutasította a műveletet.':'Az ESP elutasította a kérést.',reason:ack.message};
  const operation=observation.operation;
  if(!operation || operation.client_request_id!==request.id)
    return {phase:nowMs-request.startedMs>20000?'unknown':'sent',label:nowMs-request.startedMs>20000?'Az eredmény ismeretlen; kérj új kiolvasást.':'Elküldve; Nano-visszaigazolásra vár.'};
  const labels={sent:'Elküldve; Nano-visszaigazolásra vár.',accepted_waiting_snapshot:'Nano elfogadta; a teljes visszaolvasásra vár.',
    confirmed:request.name==='nano_save'?'EEPROM-mentés visszaolvasással igazolva.':'A teljes visszaolvasás igazolta a műveletet.',
    rejected:'A Nano elutasította a műveletet.',unknown:'Az eredmény ismeretlen; kérj új kiolvasást.',
    readback_mismatch:'A visszaolvasás nem egyezik a kéréssel.',legacy_unverified:'Régi firmware: nincs azonosított mentési igazolás.',superseded:'A leállítás megszakította a kérést.'};
  let phase=operation.phase;
  if(['sent','accepted_waiting_snapshot'].includes(phase) && nowMs-request.startedMs>20000)phase='unknown';
  const command={nano_get:'CFG_GET',nano_set:'CFG_SET',nano_save:'CFG_SAVE',nano_load:'CFG_LOAD',nano_defaults:'CFG_RESET_DEFAULTS'}[request.name];
  if(phase==='confirmed' && (!observation.verified || operation.accepted!==true || operation.command!==command ||
      !Number.isInteger(operation.request_id) || operation.request_id<1 ||
      (request.key && operation.requested_key!==request.key) ||
      (request.name==='nano_save' && operation.persistence_verified!==true)))phase='unknown';
  return {phase,label:labels[phase]||labels.unknown,reason:operation.reason};
}
