export function radiatorValue(value) {
  if (value === null || value === undefined) return "Nincs adat";
  if (typeof value === "number") return Number.isFinite(value) ? value.toLocaleString("hu-HU", { maximumFractionDigits: 1 }) : "Nincs adat";
  if (typeof value === "boolean") return value ? "Igen" : "Nem";
  return String(value);
}

export function radiatorTime(value) {
  if (!value) return "Nincs adat";
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toLocaleString("hu-HU") : "Nincs adat";
}

export function radiatorView(data, error = "") {
  const decision = data?.decision || {};
  const stale = Boolean(error || data?.stale || data?.ok === false);
  const state = stale ? "unknown" : decision.state;
  return {
    label: state === "normal" ? "20 °C tartását engedné" : state === "window_blocked" ? "Ablak miatt szüneteltetné" : "Bizonytalan / várakozás",
    tone: state === "normal" ? "ok" : "warn",
    reason: stale ? "A megjelenített adatok nem frissek; nincs aktuális HC-javaslat." : decision.reason || "Várakozás az igazolt eszköz- és ablakadatokra.",
    windowLabel: stale ? "Ismeretlen" : { open: "Nyitva", closed: "Zárva", unknown: "Ismeretlen" }[decision.window_state] || "Ismeretlen",
    warnings: decision.warnings || [],
  };
}
