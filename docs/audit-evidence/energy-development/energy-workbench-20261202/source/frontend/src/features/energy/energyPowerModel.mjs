import { responseElapsedMs } from "../../observationClock.mjs";

const POWER_ROLES = ["production", "grid_import", "grid_export"];
const STORAGE_ROLES = ["battery_charge","battery_discharge"];
const POWER_DIRECTIONS = {production:"generation", grid_import:"import", grid_export:"export",battery_charge:"charge",battery_discharge:"discharge"};
const POWER_IDENTITY = ["source_id", "device_id", "adapter_id", "measurement_point", "metric", "direction"];
export function powerBalance(data, elapsedSeconds = 0) {
  const result = {schema:"hc.energy.power.balance.v1",production_w:null,grid_import_w:null,grid_export_w:null,
    house_w:null,grid_balance_w:null,measured_at:null,grid_measured_at:null,
    house_reason:"invalid_contract",grid_reason:"invalid_contract",channel_reasons:{},complete:false};
  const storage=data?.schema === "hc.energy.power.input.v2";
  const roles=storage ? [...POWER_ROLES,...STORAGE_ROLES] : POWER_ROLES;
  if (storage) Object.assign(result,{schema:"hc.energy.power.balance.v2",storage_model:"ac_separate_converter",
    battery_charge_w:null,battery_discharge_w:null,storage_net_w:null,storage_measured_at:null,
    storage_reason:"invalid_contract",storage_state:null});
  const object = v => v !== null && typeof v === "object" && !Array.isArray(v);
  const keys = (v, expected) => object(v) && Object.keys(v).length === expected.length && expected.every(k=>Object.hasOwn(v,k));
  const finite = (v,max=1e30) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= max;
  const timestamp = v => finite(v,1e11) && v > 0;
  const identifier = v => typeof v === "string" && v.trim().length > 0 && v.trim().length <= 160 && !["unknown","unconfigured"].includes(v);
  if (!object(data) || data.schema !== (storage ? "hc.energy.power.input.v2" : "hc.energy.power.input.v1") || data.unit !== "W"
      || !timestamp(data.generated_at) || !timestamp(data.effective_from) || data.effective_from > data.generated_at
      || !finite(elapsedSeconds,1e11) || !["boundary_id","configuration_version"].every(k=>identifier(data[k]))
      || !["grid_pv_no_storage","storage","unknown"].includes(data.topology)
      || !keys(data.bindings,roles) || !keys(data.channels,roles)) return result;
  if (storage && (data.topology !== "storage" || data.storage_model !== "ac_separate_converter")) return result;
  const bindings = data.bindings;
  for (const role of roles) {
    const binding = bindings[role];
    if (!keys(binding,POWER_IDENTITY) || !POWER_IDENTITY.every(k=>identifier(binding[k]))
        || binding.direction !== POWER_DIRECTIONS[role]) return result;
  }
  if (["source_id","device_id","adapter_id","measurement_point"].some(k=>bindings.grid_import[k] !== bindings.grid_export[k])
      || bindings.production.source_id === bindings.grid_import.source_id
      || bindings.production.measurement_point === bindings.grid_import.measurement_point) return result;
  if (storage && (["source_id","device_id","adapter_id","measurement_point"].some(k=>bindings.battery_charge[k] !== bindings.battery_discharge[k])
      || ["production","grid_import"].some(role=>["source_id","device_id","measurement_point"].some(k=>bindings.battery_charge[k] === bindings[role][k])))) return result;
  const current = data.generated_at + elapsedSeconds;
  function channelReason(role) {
    const channel = data.channels[role];
    if (!object(channel)) return "missing_input";
    if (POWER_IDENTITY.some(k=>channel[k] !== bindings[role][k])
        || ["boundary_id","configuration_version","topology"].some(k=>channel[k] !== data[k])) return "context_mismatch";
    const required=["value","unit","origin","retained","replayed","invalid","crc_validated","meter_id","measured_at","received_at","observed_at","upstream_updated_at"];
    if (!required.every(k=>Object.hasOwn(channel,k)) || channel.meter_id !== null && !identifier(channel.meter_id)) return "invalid_measurement";
    if (channel.unit !== "W" || !finite(channel.value)) return "invalid_measurement";
    if (["retained","replayed","invalid"].some(k=>channel[k] !== false)
        || ![true,false,null].includes(channel.crc_validated) || channel.crc_validated === false
        || channel.meter_id === "SIMULATED-METER") return "invalid_measurement";
    if (channel.origin !== "measured") return "unverified_origin";
    const measured=channel.measured_at,received=channel.received_at;
    if (measured === null) return "physical_time_unverified";
    if (!timestamp(measured) || !timestamp(received)
        || !(data.effective_from <= measured && measured <= received && received <= data.generated_at)) return "invalid_time";
    for (const key of ["observed_at","upstream_updated_at"]) {
      const value=channel[key];
      if (value !== null && value !== undefined && (!timestamp(value) || value > received)) return "invalid_time";
    }
    if (channel.observed_at != null && channel.upstream_updated_at != null && channel.upstream_updated_at > channel.observed_at) return "invalid_time";
    return current-measured > 40 ? "stale_input" : null;
  }
  result.channel_reasons=Object.fromEntries(roles.map(role=>[role,channelReason(role)]));
  for (const role of roles) if (result.channel_reasons[role] === null) result[`${role}_w`]=data.channels[role].value;
  function commonReason(roles) {
    for (const role of roles) if (result.channel_reasons[role] !== null) return result.channel_reasons[role];
    if (new Set(roles.map(role=>data.channels[role].measured_at)).size !== 1) return "physical_time_mismatch";
    for (const pair of [["grid_import","grid_export"],["battery_charge","battery_discharge"]]) {
      if (pair.every(role=>roles.includes(role)) && data.channels[pair[0]].meter_id !== data.channels[pair[1]].meter_id) return "context_mismatch";
    }
    return null;
  }
  result.grid_reason=commonReason(["grid_import","grid_export"]);
  if (result.grid_reason === null) {
    result.grid_balance_w=result.grid_export_w-result.grid_import_w;
    result.grid_measured_at=data.channels.grid_import.measured_at;
  }
  if (storage) {
    result.storage_reason=commonReason(STORAGE_ROLES);
    if (result.storage_reason === null) {
      const charge=result.battery_charge_w,discharge=result.battery_discharge_w;
      if (charge > 0 && discharge > 0) result.storage_reason="storage_direction_conflict";
      else Object.assign(result,{storage_net_w:discharge-charge,
        storage_measured_at:data.channels.battery_charge.measured_at,
        storage_state:charge > 0 ? "charging" : discharge > 0 ? "discharging" : "idle"});
    }
  }
  result.house_reason=commonReason(roles);
  if (result.house_reason === null && storage) result.house_reason=result.storage_reason;
  if (result.house_reason === null) {
    if (data.topology !== "grid_pv_no_storage" && !storage) result.house_reason=data.topology === "storage" ? "storage_unsupported" : "unknown_topology";
    else {
      const house=result.production_w+result.grid_import_w-result.grid_export_w+(storage ? result.storage_net_w : 0);
      if (house < 0) result.house_reason="contradictory_balance";
      else Object.assign(result,{house_w:house,measured_at:data.channels.production.measured_at,complete:true});
    }
  }
  return result;
}

export function energyPowerModel(payload, monotonicNow) {
  const elapsed=responseElapsedMs(payload,monotonicNow);
  if (payload?.schema !== "hc.energy.site.power.v1" || payload.ok !== true
      || !["available","insufficient_evidence"].includes(payload.state)
      || !payload.input || Date.parse(payload.generated_at)/1000 !== payload.input.generated_at
      || !Number.isFinite(elapsed)) return powerBalance(null);
  // Recompute; never display a wire result without rechecking physical age locally.
  return powerBalance(payload.input,elapsed/1000);
}
