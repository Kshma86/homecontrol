import { responseElapsedMs } from "../../observationClock.mjs";

const ownLabel = (labels, code, fallback) => typeof code === "string" && Object.hasOwn(labels,code) ? labels[code] : fallback;

export const readinessRoleText = role => ownLabel({production:"PV-termelés",grid_import:"Hálózati vételezés",grid_export:"Hálózati visszatáplálás"},role,"Ismeretlen csatorna");
export const readinessReasonText = reason => ownLabel({unconfigured_binding:"Nincs beállított mérési csatorna",missing_sample:"Még nincs minta",invalid_sample:"Érvénytelen mintaszerződés",
  context_mismatch:"Eltérő forrás vagy konfiguráció",unverified_origin:"A mérési eredet nincs igazolva",physical_time_unverified:"Nincs fizikai mérésidő",
  before_revision:"A mérés a beállítás hatálya előtti",stale_input:"Elavult fizikai mérés",invalid_time:"Hibás időrendi sorrend",missing_value:"Hiányzó mérési érték",
  invalid_measurement:"Érvénytelen mérés",retained_input:"Megőrzött MQTT-üzenet",replayed_input:"Újrajátszott minta",crc_failed:"Hibás CRC",
  contradictory_balance:"Az adatok ellentmondó házfogyasztást adnának",
  physical_time_mismatch:"Eltérő fizikai mérési időpontok"},reason,"Ismeretlen ellenőrzési eredmény");

export function energyReadinessModel(data,monotonicNow,error="") {
  const empty={state:"unavailable",streams:[],current:false,counterInputs:false,powerInputs:false,commonTime:false,powerBalance:false,powerApiEnabled:false,powerReason:null};
  const elapsed=responseElapsedMs(data,monotonicNow);
  if (error || data?.schema!=="hc.energy.readiness.v1" || data.ok!==true || data.profile!=="grid_pv_no_storage"
      || !Number.isFinite(Date.parse(data.generated_at)) || !Number.isFinite(elapsed)) return empty;
  if (elapsed>30000) return {...empty,state:"stale"};
  if (["disabled","unconfigured","unsupported_profile"].includes(data.state)) return {...empty,state:data.state,current:true};
  const roles=["production","grid_import","grid_export"],kinds=["energy_counter","power"];
  if (data.state!=="inspected" || data.configuration?.topology!=="grid_pv_no_storage" || !Array.isArray(data.streams) || data.streams.length!==6) return empty;
  const ids=new Set();
  const generated=Date.parse(data.generated_at)/1000;
  for (const stream of data.streams) {
    const id=`${stream.kind}:${stream.role}`;
    if (!roles.includes(stream.role) || !kinds.includes(stream.kind) || ids.has(id)
        || typeof stream.input_eligible!=="boolean" || typeof stream.present!=="boolean" || typeof stream.configured!=="boolean"
        || !Array.isArray(stream.blockers) || !stream.blockers.every(v=>typeof v==="string")
        || stream.input_eligible && (!stream.present || !stream.configured || stream.blockers.length!==0 || stream.evidence?.origin!=="measured" || !Number.isFinite(Date.parse(stream.evidence?.measured_at)))) return empty;
    if (stream.input_eligible) {
      const e=stream.evidence,measured=Date.parse(e.measured_at)/1000,received=Date.parse(e.received_at)/1000;
      if (!Number.isFinite(e.physical_age_seconds) || e.physical_age_seconds<0 || !Number.isFinite(e.receipt_age_seconds) || e.receipt_age_seconds<0
          || !(stream.kind==="power" ? e.max_age_seconds===40 : [60,7200].includes(e.max_age_seconds))
          || e.physical_age_seconds>e.max_age_seconds || !(measured<=received && received<=generated)
          || Math.abs(generated-measured-e.physical_age_seconds)>.0011 || Math.abs(generated-received-e.receipt_age_seconds)>.0011
          || ["retained","replayed","invalid"].some(k=>e[k]!==false) || ![true,null].includes(e.crc_validated)) return empty;
    }
    ids.add(id);
  }
  const summary=data.summary;
  if (!summary || !["counter_inputs_eligible","power_inputs_eligible","common_physical_time","power_balance_eligible","power_api_enabled"].every(k=>typeof summary[k]==="boolean")
      || ["historical_coverage_checked","physical_acceptance_verified","release_verified"].some(k=>summary[k]!==false)) return empty;
  const eligible=(streams,kind)=>streams.filter(s=>s.kind===kind).every(s=>s.input_eligible);
  const common=streams=>eligible(streams,"power") && new Set(streams.filter(s=>s.kind==="power").map(s=>s.evidence.measured_at)).size===1;
  if (summary.counter_inputs_eligible!==eligible(data.streams,"energy_counter") || summary.power_inputs_eligible!==eligible(data.streams,"power")
      || summary.common_physical_time!==common(data.streams) || summary.power_balance_eligible && !common(data.streams)
      || summary.power_balance_eligible && summary.power_balance_reason!==null
      || !summary.power_balance_eligible && typeof summary.power_balance_reason!=="string") return empty;
  const streams=data.streams.map(stream=>stream.input_eligible && stream.evidence.physical_age_seconds+elapsed/1000>stream.evidence.max_age_seconds
    ? {...stream,input_eligible:false,blockers:[...stream.blockers,"stale_input"]} : stream);
  const currentCommon=common(streams);
  return {state:"inspected",streams,current:true,counterInputs:eligible(streams,"energy_counter"),powerInputs:eligible(streams,"power"),
    commonTime:currentCommon,powerBalance:summary.power_balance_eligible && currentCommon,powerApiEnabled:summary.power_api_enabled,
    powerReason:eligible(data.streams,"power") && !eligible(streams,"power") ? "stale_input" : summary.power_balance_reason};
}
