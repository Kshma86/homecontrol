import { readNanoObservations } from "./nanoObservation.mjs";

const resetLabels = ["ismeretlen", "bekapcsolás", "külső reset", "alulfeszültség", "watchdog", "kért újraindítás"];
export function nanoWatchdogText(live, nowMs = Date.now()) {
  const status = readNanoObservations(live, nowMs).status.json;
  const info = status?.watchdog;
  const item = live?.topics?.esp_nano_status;
  const receiptAge = nowMs / 1000 - item?.timestamp;
  if (!info || info.known !== true || info.enabled !== true ||
      info.timeout_ms !== 8000 || info.reset_max_ms !== 16000 ||
      !Number.isInteger(info.reset_code) || info.reset_code < 0 || info.reset_code > 5 ||
      !Number.isFinite(info.age_sec) || info.age_sec < 0 ||
      receiptAge + info.age_sec > 70) return null;
  return `WDT: 8 s | Nano boot: ${status.nano_boot_id} | Reset: ${resetLabels[info.reset_code]}`;
}
