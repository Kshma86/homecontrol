export function budapestToday(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Budapest", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(now);
  const get = (type) => parts.find((part) => part.type === type).value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}

export function quantity(value, unit = "") {
  if (value == null || value === "") return "Nincs adat";
  return `${new Intl.NumberFormat("hu-HU", { maximumFractionDigits: 3 }).format(Number(value))}${unit ? ` ${unit}` : ""}`;
}

export function readingDraft(today) {
  return { read_on: today, value: "", export_value: "", note: "", is_replacement: false, previous_final_value: "", previous_final_export_value: "" };
}

export function meterDraft() {
  return { name: "", kind: "electricity", dual_register: true, register: "Vételezés", serial: "", billing_month: 1,
    billing_day: 1, reminder_enabled: true, reminder_day: 1 };
}

export function historyRows(meters, visibleKinds) {
  return meters.filter((meter) => visibleKinds[meter.kind]).flatMap((meter) => {
    const intervals = new Map((meter.intervals || []).map((interval) => [interval.end, interval]));
    return meter.readings.map((reading) => ({ id: `${meter.id}:${reading.id}`, meter, reading,
      interval: intervals.get(reading.read_on) }));
  }).sort((left, right) => right.reading.read_on.localeCompare(left.reading.read_on)
    || left.meter.id - right.meter.id || right.reading.id - left.reading.id);
}

export function announceUtilityChange() {
  window.dispatchEvent(new Event("hc-utility-change"));
}
