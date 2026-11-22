import { readNanoObservations } from './nanoObservation.mjs';
export const controlLabels={connecting:'ESP engedélyre vár',esp:'ESP engedély',fallback:'Helyi Fallback',manual:'Kézi vezérlés'};
export const blockLabels={none:'Helyi védelmek érvényesek',winter:'Winter pumpatiltás',mode_storage:'Módmentés nem igazolt',manual_idle:'Kézi indításra vár',manual_off:'OFF tiltás a következő természetes ciklusig',full:'Felső szint aktív',sensor_conflict:'Szintérzékelő-ellentmondás',local_fault:'Helyi védelem',esp_inhibit:'ESP nem engedélyezi',connecting:'ESP engedélyre vár'};
export function readNanoControl(live,nowMs=Date.now()) {
  const status=readNanoObservations(live,nowMs).status.json;
  const control=status?.control;
  const receipt=nowMs/1000-live?.topics?.esp_nano_status?.timestamp;
  const age=receipt+control?.age_sec;
  const known=Boolean(status?.state_valid===true && status.serial_healthy===true && status.request_protocol===3 && control?.supported===true && control.known===true &&
    ['auto','manual'].includes(control.selected_mode) && Object.hasOwn(controlLabels,control.owner) &&
    (control.selected_mode==='manual')===(control.owner==='manual') && Number.isFinite(age) &&
    Number.isFinite(control.age_sec) && control.age_sec>=0 && age<=70);
  return {known,verified:known && control.persistence_verified===true && control.stored_mode===control.selected_mode && Number.isInteger(control.generation) && control.generation>0,
    selectedMode:known?control.selected_mode:'unknown',owner:known?control.owner:'unknown',
    blockReason:known?control.block_reason:'unknown',ageSec:known?age:null};
}
