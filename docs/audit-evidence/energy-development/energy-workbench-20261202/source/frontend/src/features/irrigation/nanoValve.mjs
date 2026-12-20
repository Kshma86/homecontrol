import { readNanoObservations } from './nanoObservation.mjs';

export const valveBlockLabels = {
  none: 'Engedélyezett',
  manual_valve_not_closed: 'A kézi csap nincs igazoltan zárva',
  supply_low: 'Alacsony akkufeszültség',
  open_limit: 'Lejárt a helyi nyitvatartási korlát',
  valve_fault: 'Motoroscsap-hiba',
};
export const valveCloseLabels = ['Kézi vagy HC-kérés', 'Helyi nyitvatartási korlát', 'Kézi csap kinyitása', 'Induláskori / kért helyzetellenőrzés'];
export function readNanoValveGuard(live, nowMs = Date.now()) {
  const status=readNanoObservations(live,nowMs).status.json;
  const guard=status?.valve_guard;
  const receipt=live?.topics?.esp_nano_status?.timestamp;
  const age=Number.isFinite(receipt)&&Number.isFinite(guard?.age_sec)?nowMs/1000-receipt+guard.age_sec:NaN;
  if(guard?.supported!==true || guard.known!==true || !Number.isFinite(age) || guard.age_sec<0 || age<0 || age>70 ||
      !Object.hasOwn(valveBlockLabels,guard.block_reason) ||
      !Number.isInteger(guard.elapsed_ms) || guard.elapsed_ms<0 || guard.elapsed_ms>0xffffffff ||
      !Number.isInteger(guard.max_open_ms) || guard.max_open_ms<1000 || guard.max_open_ms>86400000 ||
      !Number.isInteger(guard.close_reason) || guard.close_reason<0 || guard.close_reason>3)
    return {known:false,label:'Nincs friss Nano-csapállapot'};
  return {...guard,known:true,label:valveBlockLabels[guard.block_reason],ageSec:age};
}
