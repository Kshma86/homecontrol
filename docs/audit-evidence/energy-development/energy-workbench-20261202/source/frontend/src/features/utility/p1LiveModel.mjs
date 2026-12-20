export const LIVE_WINDOW_MS = 15 * 60 * 1000;
export const LIVE_GAP_MS = 40000;
export const LIVE_MAX_SAMPLES = 2048;
export const DEFAULT_HIDDEN_SERIES = ["current_l1", "current_l2", "current_l3"];

const liveFields = {
  instantaneous_power_import: "kW", instantaneous_power_export: "kW",
  ...Object.fromEntries([1, 2, 3].flatMap(phase => [
    [`voltage_phase_l${phase}`, "V"], [`current_phase_l${phase}`, "A"], [`power_factor_l${phase}`, ""],
  ])),
};

function measurement(rows, key, unit, minimum = 0, maximum = Infinity) {
  const row = rows?.find(item => item.key === key);
  if (row?.status !== "received" || row.unit !== unit ||
      !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(String(row.value ?? ""))) return null;
  const value = Number(row.value);
  return Number.isFinite(value) && value >= minimum && value <= maximum ? value : null;
}

export function estimatedPhasePower(rows, phase) {
  // Use the meter's phase current, never ADA's separately calculated B-current.
  // This is a magnitude estimate: the power factor's sign does not identify import/export.
  const voltage = measurement(rows, `voltage_phase_l${phase}`, "V");
  const current = measurement(rows, `current_phase_l${phase}`, "A");
  const factor = measurement(rows, `power_factor_l${phase}`, "", -1, 1);
  if (voltage === null || current === null || factor === null) return null;
  const value = voltage * current * Math.abs(factor) / 1000;
  return Number.isFinite(value) ? value : null;
}

export function appendLiveSample(previous, data, now) {
  const points = previous.filter(point => point.ts >= now - LIVE_WINDOW_MS);
  const ts = Date.parse(data?.received_at || "");
  if (data?.status !== "received" || data.retained || data.error || !Number.isFinite(ts) ||
      ts < now - LIVE_GAP_MS || ts > now + 5000 || (points.length && ts <= points.at(-1).ts)) return points;
  return [...points, livePoint(data.rows, ts, data.provenance)].slice(-300);
}

function liveEvidence(provenance) {
  const origin = ["measured", "estimated", "simulated", "unknown"].includes(provenance?.origin) ? provenance.origin : "unknown";
  const authentication = ["authenticated", "unauthenticated", "unknown"].includes(provenance?.authentication) ? provenance.authentication : "unknown";
  const reference = key => typeof provenance?.[key] === "string" && provenance[key].length <= 160 ? provenance[key] : null;
  return { origin, authentication, source_id: reference("source_id"), configuration_version: reference("configuration_version"),
    channel_id: reference("channel_id"), principal_id: reference("principal_id"),
    crc_validated: typeof provenance?.crc_validated === "boolean" ? provenance.crc_validated : null,
    retained: provenance?.retained === true, replayed: provenance?.replayed === true };
}

function evidenceContext(point) {
  return JSON.stringify(liveEvidence(point.provenance));
}

function livePoint(rows, ts, provenance) {
  return { ts, provenance: liveEvidence(provenance), import: measurement(rows, "instantaneous_power_import", "kW"),
    export: measurement(rows, "instantaneous_power_export", "kW"),
    ...Object.fromEntries([1, 2, 3].flatMap(phase => [
      [`l${phase}`, estimatedPhasePower(rows, phase)],
      [`current_l${phase}`, measurement(rows, `current_phase_l${phase}`, "A")],
    ])) };
}

export function readLiveHistory(history, now) {
  if (history?.version !== 1 || !/^[a-f0-9]{32}$/.test(history.epoch || "") ||
      !Number.isSafeInteger(history.after) || history.after < 0 || typeof history.reset !== "boolean" ||
      history.window_seconds !== 900 || !Array.isArray(history.samples) || history.samples.length > LIVE_MAX_SAMPLES)
    throw new Error("Hibás élőgrafikon-előzmény érkezett.");
  let sequence = 0;
  const points = [];
  for (const sample of history.samples) {
    const ts = Date.parse(sample?.received_at || "");
    if (!Number.isSafeInteger(sample?.sequence) || sample.sequence <= sequence || sample.sequence > history.after ||
        !Number.isFinite(ts) || ts > now + 5000 || !sample.values || typeof sample.values !== "object" || Array.isArray(sample.values))
      throw new Error("Hibás élőgrafikon-pont érkezett.");
    sequence = sample.sequence;
    if (ts < now - LIVE_WINDOW_MS) continue;
    const rows = Object.entries(liveFields).map(([key, unit]) => ({ key, unit,
      value: sample.values[key], status: sample.values[key] == null ? "missing" : "received" }));
    points.push({ ...livePoint(rows, ts, sample.provenance), epoch: history.epoch, sequence,
      id: `${history.epoch}:${sequence}` });
  }
  return { epoch: history.epoch, after: history.after, reset: history.reset, points };
}

export function mergeLiveHistory(previous, update, now) {
  const points = new Map((update.reset ? [] : previous)
    .filter(point => point.epoch === update.epoch && point.ts >= now - LIVE_WINDOW_MS)
    .map(point => [point.id, point]));
  for (const point of update.points) points.set(point.id, point);
  return [...points.values()].sort((a, b) => a.sequence - b.sequence).slice(-LIVE_MAX_SAMPLES);
}

export function liveLinePath(points, key, x, y) {
  let previous = null;
  return points.map(point => {
    if (!Number.isFinite(point[key])) { previous = null; return ""; }
    const command = !previous || evidenceContext(point) !== evidenceContext(previous) || point.ts < previous.ts || point.ts - previous.ts > LIVE_GAP_MS ? "M" : "L";
    previous = point;
    return `${command} ${x(point.ts).toFixed(1)} ${y(point[key]).toFixed(1)}`;
  }).filter(Boolean).join(" ");
}
