export const commandStatus = {
  pending: "Rögzítve; a küldés eredménye még nem ismert",
  published: "Az MQTT szerver átvette; készülék-visszajelzésre vár",
  unconfirmed: "A készülék visszajelzése nem igazolt; nincs automatikus újraküldés",
  observed: "Későbbi eszközadat egyezik a kért beállítással",
  superseded: "Újabb kézi parancs váltotta fel",
};

export function newCommandId() {
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const h = [...bytes].map(b => b.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// One POST per explicit click; HTTP uncertainty never triggers a resend.
export function createCommandSender(post, makeId = newCommandId) {
  let busy = false;
  return async (settings, onStart = () => {}) => {
    if (busy) return null;
    busy = true;
    try {
      const request = { ...settings, request_id: makeId() };
      onStart(request.request_id);
      return await post(request);
    } finally { busy = false; }
  };
}
