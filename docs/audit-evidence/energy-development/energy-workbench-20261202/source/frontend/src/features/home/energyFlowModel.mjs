import { responseElapsedMs } from "../../observationClock.mjs";

import { energyPowerModel } from "../energy/energyPowerModel.mjs";

import { historyEnergyBalance } from "../energy/energyBalance.mjs";
import { energyMonitorModel } from "../energy/energyMonitorModel.mjs";

export const ENERGY_BATTERY_KEY = "homecontrol.energyFlow.battery.v1";
const localDate = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Budapest", year: "numeric", month: "2-digit", day: "2-digit" });
export function energyNumber(value) {
  if (!(typeof value === "number" || typeof value === "string" && /^[+]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(value))) return null;
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : null;
}
function ageBetween(now, then) {
  const age = Date.parse(now) - Date.parse(then);
  return Number.isFinite(age) && age >= -5000 ? Math.max(0, age) : NaN;
}
function sameDay(left, right) {
  const a = typeof left === "number" ? left : Date.parse(left), b = typeof right === "number" ? right : Date.parse(right);
  return Number.isFinite(a) && Number.isFinite(b) && localDate.format(a) === localDate.format(b);
}
function rowPower(p1, key) {
  const row = p1?.rows?.find(item => item.key === key);
  const value = row?.status === "received" && row.unit === "kW" ? energyNumber(row.value) : null;
  return value === null ? null : value * 1000;
}
function solarReading(solar, keys, elapsed, daily = false) {
  const builtAt = solar?._context?.built_at;
  const meta = solar?.state?.meta?.value;
  for (const key of keys) {
    const row = solar?.state?.[key];
    const value = energyNumber(row?.value);
    // Unchanged power is stored every 5 min, energy/meta every 15 min. Presence alone
    // cannot prove that a particular sensor still exists in the HA snapshot.
    if (value === null || row?.meta?.retained !== false || !meta?.[key]) continue;
    const storedAge = ageBetween(builtAt, row.ts);
    const snapshotAge = ageBetween(builtAt, meta[key].observed_at);
    if (!Number.isFinite(storedAge) || !Number.isFinite(snapshotAge) || storedAge + elapsed > (daily ? 1200000 : 420000) || snapshotAge + elapsed > 1200000) continue;
    const now = new Date(Date.parse(builtAt) + elapsed).toISOString();
    if (daily && (!sameDay(now, meta[key].last_updated) || !sameDay(now, row.ts))) continue;
    if (meta[key].unit !== (daily ? "kWh" : "W")) continue;
    return value;
  }
  return null;
}

export function energyFlowModel({ p1, solar, saldo, history, historyError = "", power, powerError = "", monitor, monitorError = "", p1Error = "", solarError = "", saldoError = "", now }) {
  const p1Elapsed = responseElapsedMs(p1, now);
  const receiptAge = energyNumber(p1?.receipt_age_sec);
  const gridFresh = !p1Error && p1?.status === "received" && p1?.retained === false && !p1?.error
    && receiptAge !== null && Number.isFinite(p1Elapsed) && receiptAge * 1000 + p1Elapsed <= 40000;
  let imported = gridFresh ? rowPower(p1, "instantaneous_power_import") : null;
  let exported = gridFresh ? rowPower(p1, "instantaneous_power_export") : null;
  const phaseCurrents = [1, 2, 3].map(phase => {
    const row = p1?.rows?.find(item => item.key === `current_phase_l${phase}`);
    return gridFresh && row?.status === "received" && row.unit === "A" ? energyNumber(row.value) : null;
  });
  const solarElapsed = responseElapsedMs(solar, now);
  const presenceAge = ageBetween(solar?._context?.built_at, solar?.entity?.last_seen_ts);
  const solarFresh = !solarError && solar?.entity?.status === "online" && Number.isFinite(solarElapsed)
    && Number.isFinite(presenceAge) && presenceAge + solarElapsed <= 180000;
  let production = solarFresh ? solarReading(solar, ["plant_output_power_w", "output_power_w"], solarElapsed) : null;
  const todayProduction = solarFresh ? solarReading(solar, ["plant_energy_today_kwh", "energy_today_kwh"], solarElapsed, true) : null;
  const monthProduction = solarFresh ? energyNumber(solar?.summary?.production_month_kwh) : null;
  const instant = energyPowerModel(powerError ? null : power, now);
  let home = instant.house_w;
  // Keep the known storage topology as an exclusion/display hint on refresh
  // failure; this never authorizes a numeric result from the failed response.
  const storageConfigured = power?.storage_configured === true || power?.schema === "hc.energy.site.power.v1"
    && power?.input?.schema === "hc.energy.power.input.v2" && power?.input?.topology === "storage";
  const batteryCharge = storageConfigured && instant.storage_reason === null ? instant.battery_charge_w : null;
  const batteryDischarge = storageConfigured && instant.storage_reason === null ? instant.battery_discharge_w : null;
  let homeReason = instant.house_reason === "invalid_contract" ? "physical_time_unverified" : instant.house_reason;
  // All displayed instantaneous values come from the same validated contract
  // whenever the site power path is active. Display preferences cannot set topology.
  if (instant.house_reason !== "invalid_contract") {
    production = instant.production_w;
    imported = instant.grid_import_w;
    exported = instant.grid_export_w;
  }
  // Only the explicit observation configuration authorizes a cloud estimate.
  // Never substitute it for a failed or rejected active physical power path.
  const powerElapsed = responseElapsedMs(power, now);
  const monitorElapsed = responseElapsedMs(monitor, now);
  const monitorNow = Date.parse(monitor?.generated_at) + monitorElapsed;
  const observationConfigured = !monitorError && Number.isFinite(monitorElapsed) && monitorElapsed <= 120000
    && Number.isFinite(monitorNow) && sameDay(monitorNow, monitor?.requested_start)
    && monitor?.schema === "hc.energy.monitor.balance.v1" && monitor.window === "day"
    && monitor.estimated === true && monitor.partial === true && monitor.physical_balance_verified === false
    && monitor.time_basis === "common_receipt_observation_intervals"
    && ["available", "insufficient_evidence", "inconsistent_counters"].includes(monitor.state)
    && monitor.configuration?.topology === "grid_pv_no_storage"
    && typeof monitor.configuration.revision === "string" && !!monitor.configuration.revision.trim()
    && typeof monitor.configuration.boundary_id === "string" && !!monitor.configuration.boundary_id.trim();
  const observationMode = observationConfigured && !storageConfigured && !powerError
    && Number.isFinite(powerElapsed) && powerElapsed <= 40000
    && power?.schema === "hc.energy.site.power.v1" && power.ok === true && power.state === "disabled" && power.input === null;
  const estimate = observationMode && production !== null && imported !== null && exported !== null
    ? production + imported - exported : null;
  const homeEstimated = estimate !== null && estimate >= 0;
  if (observationMode) {
    home = homeEstimated ? estimate : null;
    homeReason = homeEstimated ? null : estimate !== null ? "contradictory_balance" : "missing_input";
  }
  const observedDaily = observationMode ? energyMonitorModel(monitor, monitorNow) : null;
  const saldoElapsed = responseElapsedMs(saldo, now);
  const saldoNow = Date.parse(saldo?.generated_at) + saldoElapsed;
  const currentDay = Number.isFinite(saldoNow) && sameDay(saldoNow, saldo?.daily?.start);
  const daily = !saldoError && saldo?.available && Number.isFinite(saldoElapsed) && saldoElapsed <= 120000 && currentDay ? saldo.daily : null;
  const historyElapsed = responseElapsedMs(history, now);
  const historyNow = Date.parse(history?.generated_at) + historyElapsed;
  const dailyBalance = historyEnergyBalance(history);
  const historyFresh = !historyError && history?.window === "day" && Number.isFinite(historyElapsed)
    && historyElapsed <= 120000 && Number.isFinite(historyNow) && sameDay(historyNow, history.start);
  const todayHome = observedDaily ? observedDaily.house : !storageConfigured && historyFresh ? dailyBalance.house_kwh : null;
  const todayHomeReason = storageConfigured ? "storage_history_unsupported"
    : historyFresh ? dailyBalance.house_reason : "missing_input";
  const todayGrid = observedDaily ? observedDaily.grid : historyFresh ? dailyBalance.grid_balance_kwh : null;
  const todayGridReason = historyFresh ? dailyBalance.grid_reason : "missing_input";
  const annual = !saldoError && saldo?.available && Number.isFinite(saldoElapsed) && saldoElapsed <= 120000 && Number.isFinite(saldoNow)
    && saldo.billing_start <= localDate.format(saldoNow) && localDate.format(saldoNow) < saldo.billing_end ? saldo.annual : null;
  return {
    production, imported, exported, home, todayProduction, todayHome, monthProduction, daily, annual, phaseCurrents,
    gridFresh: imported !== null && exported !== null, solarFresh: production !== null,
    homeReason, homeEstimated, observationMode, observedPeriod: observedDaily?.period ?? null, storageConfigured, batteryCharge, batteryDischarge,
    storageReason: storageConfigured ? instant.storage_reason ?? "missing_input" : "storage_unconfigured",
    storageState: storageConfigured ? instant.storage_state : null,
    todayHomeReason, todayGrid, todayGridReason,
    contradictory: dailyBalance.house_reason === "contradictory_balance",
    // A bus diagram does not assert which individual phase supplies a load.
    flows: { solar: production, import: imported, export: exported, home },
  };
}

export function powerText(watts) {
  if (watts === null) return "—";
  return watts >= 1000 ? `${(watts / 1000).toLocaleString("hu-HU", { maximumFractionDigits: 2 })} kW`
    : `${watts.toLocaleString("hu-HU", { maximumFractionDigits: 0 })} W`;
}
export function energyText(kwh, signed = false) {
  if (typeof kwh !== "number" || !Number.isFinite(kwh)) return "—";
  return `${signed && kwh > 0 ? "+" : ""}${kwh.toLocaleString("hu-HU", { maximumFractionDigits: 2 })} kWh`;
}
