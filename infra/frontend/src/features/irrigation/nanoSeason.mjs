import { readNanoObservations } from './nanoObservation.mjs';

export function readNanoSeason(live, nowMs=Date.now()) {
  const status=readNanoObservations(live,nowMs).status.json;
  const season=status?.season;
  const item=live?.topics?.esp_nano_status;
  const receipt=Number.isFinite(item?.timestamp)?nowMs/1000-item.timestamp:NaN;
  const age=Number.isFinite(season?.age_sec)?season.age_sec+receipt:NaN;
  const known=Boolean(status && status.request_protocol===3 && season?.known===true &&
    ['winter','summer'].includes(season.profile) && Number.isFinite(age) && receipt>=0 &&
    season.age_sec>=0 && age<=70);
  return {known,verified:known && season.persistence_verified===true && season.stored_profile===season.profile,
    profile:known?season.profile:'unknown',ageSec:known?age:null,operation:known?season.operation:null};
}
