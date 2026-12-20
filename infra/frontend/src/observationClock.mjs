// MQTT timestamps and live_built_at share the server clock. Browser wall time
// does not: keep each response's original timing outside the wire payload.
const receipts = new WeakMap();
const transportReceipts = new WeakMap();

export function markObservationReceived(payload, requestStarted, receivedAt) {
  if (!payload || typeof payload !== "object" || !Number.isFinite(requestStarted)
      || !Number.isFinite(receivedAt) || receivedAt < requestStarted) return;
  if (!transportReceipts.has(payload)) transportReceipts.set(payload, { requestStarted, receivedAt });
  const section = payload._context?.section === "irrigation" ? payload : payload.irrigation;
  if (!section || typeof section !== "object" || receipts.has(section)) return;
  const serverMs = Date.parse(section._context?.live_built_at);
  if (!Number.isFinite(serverMs)) return;
  receipts.set(section, { serverMs, requestStarted, receivedAt });
}

// Age relative to the original HTTP request, independent of the browser clock.
export function responseElapsedMs(payload, monotonicNow) {
  const receipt = payload && transportReceipts.get(payload);
  return receipt && Number.isFinite(monotonicNow) && monotonicNow >= receipt.receivedAt
    ? monotonicNow - receipt.requestStarted : NaN;
}

export function observationTime(section, monotonicNow) {
  const receipt = section && receipts.get(section);
  if (!receipt || !Number.isFinite(monotonicNow) || monotonicNow < receipt.receivedAt) return NaN;
  // Count the WHOLE request duration as possible transport age. This is a
  // conservative upper bound; delayed responses cannot rejuvenate old samples.
  return receipt.serverMs + monotonicNow - receipt.requestStarted;
}
