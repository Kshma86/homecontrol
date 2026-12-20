// Same contract as backend energy_balance.py; shared JSON references pin parity.
export const ENERGY_BALANCE_SCHEMA = "hc.energy.balance.v1";
export function energyBalance(input) {
  const data = input && typeof input === "object" ? input : {};
  const result = {schema:ENERGY_BALANCE_SCHEMA, house_kwh:null, self_consumption_kwh:null,
    self_consumption_ratio:null, self_sufficiency_ratio:null, grid_balance_kwh:null,
    house_reason:null, ratio_reason:null, grid_reason:null, complete:false};
  const number = v => typeof v === "number" && Number.isFinite(v);
  const {start,end} = data;
  const contractError = data.schema !== ENERGY_BALANCE_SCHEMA ? "invalid_contract"
    : data.unit !== "kWh" ? "incompatible_unit"
    : !number(start) || !number(end) || end <= start ? "invalid_period" : null;
  const channels = data.channels || {};
  function error(roles) {
    if (contractError) return contractError;
    for (const role of roles) {
      const row = channels[role];
      if (!row || !number(row.value) || row.value < 0) return "missing_input";
      if (row.unit !== "kWh") return "incompatible_unit";
      if (row.start !== start || row.end !== end) return "unaligned_period";
      if (!number(row.covered_seconds) || Math.abs(row.covered_seconds-(end-start)) > .000001) return "incomplete_coverage";
      if (row.origin !== "measured") return "unverified_origin";
      if (row.time_basis !== "physical") return "unverified_time";
      for (const key of ["boundary_id","configuration_version"]) {
        if (typeof data[key] !== "string" || !data[key].trim() || ["unknown","unconfigured"].includes(data[key])) return "unconfigured_boundary";
        if (row[key] !== data[key]) return "context_mismatch";
      }
    }
    return null;
  }
  result.grid_reason = error(["grid_import","grid_export"]);
  if (result.grid_reason === null) {
    const grid = channels.grid_export.value-channels.grid_import.value;
    if (Number.isFinite(grid)) result.grid_balance_kwh = grid;
    else result.grid_reason = "invalid_result";
  }
  let reason = error(["production","grid_import","grid_export"]);
  if (reason === null && data.topology !== "grid_pv_no_storage") reason = data.topology === "storage" ? "storage_unsupported" : "unknown_topology";
  result.house_reason = reason;
  if (reason !== null) { result.ratio_reason = reason; return result; }
  const pv = channels.production.value, imported = channels.grid_import.value, exported = channels.grid_export.value;
  const house = pv+imported-exported, own = pv-exported;
  if (!Number.isFinite(house) || house < 0) {
    result.house_reason = result.ratio_reason = "contradictory_balance"; return result;
  }
  result.house_kwh = house; result.complete = true;
  if (!Number.isFinite(own) || own < 0 || own > house) { result.ratio_reason = "contradictory_self_consumption"; return result; }
  result.self_consumption_kwh = own;
  result.self_consumption_ratio = pv > 0 ? own/pv : null;
  result.self_sufficiency_ratio = house > 0 ? own/house : null;
  if (pv === 0 || house === 0) result.ratio_reason = "zero_denominator";
  return result;
}

export function balanceReasonText(reason) {
  return ({unknown_topology:"A ház fogyasztásához a mérési topológiát be kell állítani.",
    storage_history_unsupported:"Az akkumulátoros napi energiamérleghez külön töltés- és kisütésszámlálók szükségesek.",
    storage_direction_conflict:"Egy akkumulátorág egyidejű töltést és kisütést jelez; ebből nem számolható házfogyasztás.",
    storage_unsupported:"Akkumulátor mellett külön töltés- és kisütésmérés szükséges.",
    unverified_origin:"A közös mérleghez az adatok mérési eredete még nincs igazolva.",
    unverified_time:"A közös mérleghez fizikai mérési időpontok szükségesek.",
    physical_time_mismatch:"A pillanatnyi minták fizikai mérési időpontjai eltérnek.",
    stale_input:"A fizikai mérés már nem elég friss a pillanatnyi mérleghez.",
    invalid_time:"A mérési időpontok sorrendje nem érvényes.",
    physical_time_unverified:"A pillanatnyi házfogyasztáshoz közös fizikai mérési idő szükséges.",
    unconfigured_boundary:"A mérési határ még nincs beállítva.",
    contradictory_balance:"Az adatok ellentmondó házfogyasztást adnának.",
    contradictory_self_consumption:"Az adatokból nem számolható helyben felhasznált termelés.",
    zero_denominator:"Nulla termelés vagy fogyasztás mellett az érintett arány nem számolható.",
  })[reason] || "Nincs elegendő, azonos időszakot és mérési határt lefedő adat.";
}

export function historyEnergyBalance(data) {
  const input = data?.balance_input;
  // Bind the contract to the displayed payload, including the partial last hour.
  if (!input || input.start !== Date.parse(data.start)/1000
      || input.end !== Date.parse(data.observed_until)/1000
      || !(Date.parse(data.end) >= Date.parse(data.observed_until))) return energyBalance(null);
  return energyBalance(input);
}
