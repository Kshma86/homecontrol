// Solar has its own source clock and remains observable without a Nano link.
export function readSolar(live, nowMs = Date.now()) {
  const item = live?.topics?.solar, raw = item?.json;
  const empty = { known: false, valid: false, state: "unknown", ageSec: null };
  const receipt = Number.isFinite(item?.timestamp) ? nowMs / 1000 - item.timestamp : NaN;
  if (!live?.mqtt_connected || !live.connection_generation || item?.connection_generation !== live.connection_generation ||
      item?.retain !== false || !Number.isFinite(receipt) || receipt < 0 || receipt > 40 || !raw ||
      raw.measurement_protocol !== 1 || !raw.gateway_boot_id || raw.gateway_boot_id !== live.topics?.esp_diag?.json?.boot_id ||
      typeof raw.valid !== "boolean" || !Number.isInteger(raw.sample_id) || raw.sample_id < 0 ||
      !["waiting", "reading", "valid", "stale", "read_error"].includes(raw.state) ||
      !Number.isFinite(raw.stale_after_ms) || raw.stale_after_ms < 35000 || raw.stale_after_ms > 7205000) return empty;
  const age = Number.isFinite(raw.sample_age_sec) && raw.sample_age_sec >= 0 ? raw.sample_age_sec + receipt : null;
  const fields = ["battery_voltage", "charge_current", "pv_voltage", "pv_current", "controller_temp"];
  const valid = raw.valid && raw.state === "valid" && raw.sample_id > 0 && age !== null && age <= raw.stale_after_ms / 1000 && fields.every(k => Number.isFinite(raw[k]));
  return { ...raw, known: true, valid, ageSec: age, state: valid || !raw.valid ? raw.state : "stale",
    ...Object.fromEntries(fields.map(k => [k, valid ? raw[k] : null])) };
}
export const solarStateLabels = { unknown: "Nincs friss ESP-adat", waiting: "Mérésre vár", reading: "Lekérdezés folyamatban", valid: "Friss mérés", stale: "Elavult mérés", read_error: "Solar nem elérhető / mérési hiba" };
