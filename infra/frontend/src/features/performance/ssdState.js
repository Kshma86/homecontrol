const finite = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null;

export function ssdView(payload, now = Date.now()) {
  const data = payload || {};
  const stamp = Date.parse(data.generated_at);
  const age = Number.isFinite(stamp) ? (now - stamp) / 1000 : null;
  const fresh = data.available === true && data.fresh === true && age !== null && age >= -30 && age <= 900;
  const smart = data.smart || {};
  const states = { passed: "Rendben", warning: "Figyelmeztetés", failed: "Hibás", unknown: "Nem értékelhető", unavailable: "Nincs SMART-adat" };
  const health = !data.available ? "Nincs mérés" : !fresh ? "Elavult mérés" : states[smart.state] || "Nem értékelhető";
  const errorNames = {
    reallocated_sectors: "Áthelyezett szektorok", pending_sectors: "Függő szektorok",
    uncorrectable_sectors: "Javíthatatlan szektorok", interface_crc_errors: "SATA CRC-hibák",
    ata_error_log_entries: "ATA hibanapló-bejegyzések", nvme_media_errors: "NVMe médiahibák",
    nvme_critical_warning: "NVMe kritikus jelző",
  };
  const errors = Object.entries(errorNames)
    .filter(([key]) => key in (smart.errors || {}))
    .map(([key, label]) => ({ key, label, value: fresh ? finite(smart.errors[key]) : null }));
  const filesystems = Array.isArray(data.filesystems) ? data.filesystems : [];
  const daily = (Array.isArray(data.writes_daily_30d) ? data.writes_daily_30d : []).map((row) => {
    const bytes = finite(row.written_bytes);
    return { ...row, written_gib: bytes === null ? null : bytes / 1024 ** 3,
      title: `${row.day}: ${bytes === null ? "Nincs adat" : `${(bytes / 1024 ** 3).toFixed(2)} GiB`}${row.partial ? " · résznap" : ""}${row.estimated ? " · éjfél körüli becslés" : ""}` };
  });
  return { fresh, health, errors, filesystems, daily,
    history: Array.isArray(data.history_24h) ? data.history_24h : [],
    tone: !fresh || smart.state === "failed" ? "bad" : smart.state === "passed" ? "" : "warn",
    temperature: fresh && typeof data.temperature_c === "number" && Number.isFinite(data.temperature_c) ? data.temperature_c : null,
    todayBytes: fresh ? finite(data.writes_today?.written_bytes) : null,
    hcUsage: fresh ? finite(filesystems.find((row) => row.path === "/srv/docker/homecontrol")?.used_percent) : null };
}
