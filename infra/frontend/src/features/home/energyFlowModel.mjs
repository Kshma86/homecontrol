import { responseElapsedMs } from "../../observationClock.mjs";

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

export function energyFlowModel({ p1, solar, saldo, p1Error = "", solarError = "", saldoError = "", batteryEnabled = false, now }) {
  const p1Elapsed = responseElapsedMs(p1, now);
  const receiptAge = energyNumber(p1?.receipt_age_sec);
  const gridFresh = !p1Error && p1?.status === "received" && p1?.retained === false && !p1?.error
    && receiptAge !== null && Number.isFinite(p1Elapsed) && receiptAge * 1000 + p1Elapsed <= 40000;
  const imported = gridFresh ? rowPower(p1, "instantaneous_power_import") : null;
  const exported = gridFresh ? rowPower(p1, "instantaneous_power_export") : null;
  const phaseCurrents = [1, 2, 3].map(phase => {
    const row = p1?.rows?.find(item => item.key === `current_phase_l${phase}`);
    return gridFresh && row?.status === "received" && row.unit === "A" ? energyNumber(row.value) : null;
  });
  const solarElapsed = responseElapsedMs(solar, now);
  const presenceAge = ageBetween(solar?._context?.built_at, solar?.entity?.last_seen_ts);
  const solarFresh = !solarError && solar?.entity?.status === "online" && Number.isFinite(solarElapsed)
    && Number.isFinite(presenceAge) && presenceAge + solarElapsed <= 180000;
  const production = solarFresh ? solarReading(solar, ["plant_output_power_w", "output_power_w"], solarElapsed) : null;
  const todayProduction = solarFresh ? solarReading(solar, ["plant_energy_today_kwh", "energy_today_kwh"], solarElapsed, true) : null;
  const monthProduction = solarFresh ? energyNumber(solar?.summary?.production_month_kwh) : null;
  const result = production !== null && imported !== null && exported !== null && !batteryEnabled ? production + imported - exported : null;
  // Never turn asynchronous, contradictory readings into an invented zero load.
  const home = result !== null && result >= 0 ? result : null;
  const saldoElapsed = responseElapsedMs(saldo, now);
  const saldoNow = Date.parse(saldo?.generated_at) + saldoElapsed;
  const currentDay = Number.isFinite(saldoNow) && sameDay(saldoNow, saldo?.daily?.start);
  const daily = !saldoError && saldo?.available && Number.isFinite(saldoElapsed) && saldoElapsed <= 120000 && currentDay ? saldo.daily : null;
  const dailyImport = energyNumber(daily?.import_kwh), dailyExport = energyNumber(daily?.export_kwh);
  const openingGap = daily ? ageBetween(daily.observed_start, daily.start) : NaN;
  // A midnight opening may be missing because P1 registers arrive separately.
  // Permit a small opening gap only as an explicitly approximate daily figure;
  // a session beginning later in the day cannot stand in for whole-day usage.
  const dailyHomeResult = !batteryEnabled && todayProduction !== null && dailyImport !== null && dailyExport !== null
    && Number.isFinite(openingGap) && openingGap <= 600000 ? todayProduction + dailyImport - dailyExport : null;
  const todayHome = dailyHomeResult !== null && dailyHomeResult >= 0 ? dailyHomeResult : null;
  const annual = !saldoError && saldo?.available && Number.isFinite(saldoElapsed) && saldoElapsed <= 120000 && Number.isFinite(saldoNow)
    && saldo.billing_start <= localDate.format(saldoNow) && localDate.format(saldoNow) < saldo.billing_end ? saldo.annual : null;
  return {
    production, imported, exported, home, todayProduction, todayHome, monthProduction, daily, annual, phaseCurrents,
    gridFresh: imported !== null && exported !== null, solarFresh: production !== null,
    contradictory: result !== null && result < 0,
    // A bus diagram does not assert which individual phase supplies a load.
    flows: { solar: production || 0, import: imported || 0, export: exported || 0, home: home || 0 },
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
