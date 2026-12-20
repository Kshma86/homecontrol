const targets = new Set(["main_brush", "side_brush", "filter", "sensors"]);

function newRequestId() {
  const crypto = globalThis.crypto;
  if (crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `hc-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export async function acknowledgeX10Consumable(api, consumable, {
  requestId,
  timeoutMs = 120000,
  clock = Date.now,
  sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms)),
} = {}) {
  if (!targets.has(consumable)) throw new Error("Érvénytelen karbantartási elem.");
  const id = requestId || newRequestId();
  // Submit once. An uncertain result is resolved only with reads, never replay.
  await api("/api/xiaomi-x10/command", {
    method: "POST",
    skipContextRefresh: true,
    body: JSON.stringify({ command: "reset_consumable", payload: { consumable, request_id: id } }),
  });
  const deadline = clock() + timeoutMs;
  while (clock() < deadline) {
    const current = await api("/api/context/robot", { skipContextRefresh: true, allowOkFalse: true });
    const result = current?.consumable_reset_results?.[id];
    if (result?.request_id === id && result?.consumable === consumable
      && ["verified", "rejected", "unconfirmed"].includes(result.status)) return { current, result };
    await sleep(500);
  }
  throw new Error("Nem érkezett nyugtázási visszaigazolás. Ellenőrizd az appban az aktuális értéket.");
}
