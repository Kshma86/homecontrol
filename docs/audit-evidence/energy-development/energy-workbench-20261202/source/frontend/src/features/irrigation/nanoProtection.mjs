import { readNanoObservations } from './nanoObservation.mjs';
export function readNanoProtection(live, nowMs = Date.now()) {
  const status=readNanoObservations(live,nowMs).status.json, p=status?.protection;
  const timestamp=live?.topics?.esp_nano_status?.timestamp;
  const age=Number.isFinite(timestamp)&&Number.isFinite(p?.age_sec)?nowMs/1000-timestamp+p.age_sec:NaN;
  if(!p || p.supported!==true || p.known!==true || !Number.isFinite(age) || p.age_sec<0 || age<0 || age>70 ||
    typeof p.pump_overheat!=='boolean' || !Number.isInteger(p.temperature_warning) || ![0,1,2].includes(p.temperature_warning) ||
    !Number.isInteger(p.valve_fault_code) || ![0,201,202,203,204,205,206].includes(p.valve_fault_code) ||
    !Number.isInteger(p.valve_drive) || p.valve_drive<0 || p.valve_drive>3)
    return {known:false,pump_overheat:null,temperature_warning:null,valve_fault_code:null};
  return {...p,known:true,ageSec:age,temperatureAgeSec:Number.isFinite(p.temperature_age_ms)&&p.temperature_age_ms>=0?p.temperature_age_ms/1000+age:null};
}
export const protectionValveLabels={0:'Nincs csaphiba',201:'Nyitási időtúllépés',202:'Zárási időtúllépés',203:'Ellentmondó végállás',204:'Köztes csapállás',205:'Csapmotor túláram – relék leállítva',206:'Hibás csapárammérés – relék leállítva'};
