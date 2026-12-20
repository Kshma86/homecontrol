// Receipt age and Nano sample age belong to each stream independently.
export function readNanoObservations(live, nowMs = Date.now()) {
  const topics = live?.topics || {};
  const statusItem = topics.esp_nano_status;
  const statusRaw = statusItem?.json;
  const gatewayBoot = topics.esp_diag?.json?.boot_id;
  function read(item, ageKey, maxAge) {
    const value = item?.json;
    const receiptAge = Number.isFinite(item?.timestamp) ? (nowMs / 1000 - item.timestamp) : NaN;
    const sourceAge = value?.[ageKey];
    let reason = null;
    if (!live?.mqtt_connected) reason = "mqtt_offline";
    else if (!item || !value || typeof value !== "object" || Array.isArray(value)) reason = "missing";
    else if (item.retain !== false) reason = "retained";
    else if (!live.connection_generation || item.connection_generation !== live.connection_generation) reason = "old_connection";
    else if (value.state_valid === false) reason = "invalidated";
    else if (!Number.isFinite(receiptAge) || receiptAge < 0 || !Number.isFinite(sourceAge) || sourceAge < 0 || receiptAge + sourceAge > maxAge) reason = "stale";
    else if (gatewayBoot && value.gateway_boot_id && gatewayBoot !== value.gateway_boot_id) reason = "old_gateway_boot";
    else if (statusRaw?.request_protocol === 3 && (statusRaw.request_session_ready !== true || !Number.isInteger(statusRaw.nano_boot_id) || statusRaw.nano_boot_id <= 0 || !Number.isInteger(statusRaw.request_session) || statusRaw.request_session <= 0 || value.nano_boot_id !== statusRaw.nano_boot_id || value.sample_request_session !== statusRaw.request_session)) reason = "old_nano_epoch";
    return { json: reason ? null : value, reason, ageSec: receiptAge + (Number.isFinite(sourceAge) ? sourceAge : 0) };
  }
  const status = read(statusItem, "last_status_sec_ago", 70);
  const metrics = read(topics.pump_metrics, "last_tele_sec_ago", 25);
  const receiptAge = Number.isFinite(statusItem?.timestamp) ? nowMs / 1000 - statusItem.timestamp : NaN;
  const onlineKnown = status.json && Number.isFinite(receiptAge) && receiptAge >= 0 && receiptAge <= 40 && typeof statusRaw?.online === "boolean";
  const online = onlineKnown ? statusRaw.online : null;
  if (online !== true) {
    status.json = null;
    metrics.json = null;
    status.reason ||= "nano_online_unknown";
    metrics.reason ||= "nano_online_unknown";
  }
  const streams = [status, metrics].filter(item => item.json).sort((a, b) => b.ageSec - a.ageSec);
  const physical = streams.length ? Object.assign({}, ...streams.map(item => item.json)) : null;
  return { status, metrics, physical, online };
}
