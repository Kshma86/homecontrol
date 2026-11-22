import React, { useEffect, useMemo, useRef, useState } from "react";
import { Activity, BatteryCharging, CalendarDays, Clock, Droplets, Gauge, Play, Plus, RefreshCw, Save, Settings, Square, Trash2, Wrench } from "lucide-react";
import { api } from "../../apiClient";
import { ageText, dateText, numberText, shortValue, textValue, unitValue, valueText } from "../../formatters";
import { Card, IconButton, Table } from "../../uiPrimitives";
import { dayLabels } from "../scheduler/schedulerOptions";
import IrrigationSolarPolicy from "./IrrigationSolarPolicy.jsx";
import IrrigationRain from "./IrrigationRain.jsx";
import { readNanoProtection, protectionValveLabels } from "./nanoProtection.mjs";
import { readSolar, solarStateLabels } from "./irrigationSolar.mjs";
import { readNanoValveGuard, valveCloseLabels } from "./nanoValve.mjs";
import { readNanoObservations } from "./nanoObservation.mjs";
import { nanoWatchdogText } from "./nanoWatchdog.mjs";
import { readNanoControl, controlLabels, blockLabels } from "./nanoControl.mjs";
import { readNanoSeason } from "./nanoSeason.mjs";
import { nanoConfigFields, nanoValveConfigFields, nanoProtectionConfigFields, readNanoConfiguration, nanoConfigRequestState, configValueText, configOriginLabels } from "./nanoConfiguration.mjs";
import PilotDashboard, { PilotSummaryCards } from "./PilotDashboard";

const EMPTY_NANO_CONFIG = Object.freeze({});

const commandGroups = [
  {
    title: "Valve",
    commands: [
      ["valve_open", "Open", Play],
      ["valve_close", "Close", Square],
      ["valve_stop", "Stop", Square],
      ["valve_home", "Home", Wrench],
      ["valve_status", "Status", Activity],
      ["fault_reset", "Fault reset", RefreshCw],
      ["diag_now", "Diag now", Activity],
      ["nano_status_now", "Nano status", Activity],
    ],
  },
  {
    title: "Tank Fill / Mode",
    commands: [
      ["pump_on", "Pump ON", Play],
      ["pump_off", "Pump OFF", Square],
      ["ping", "Ping", Activity],
      ["valve_cal_zero", "Current zero", Gauge],
    ],
  },
  {
    title: "Nano Configuration",
    commands: [
      ["nano_get", "GET all", RefreshCw],
      ["nano_save", "SAVE EEPROM", Save],
      ["nano_load", "LOAD EEPROM", RefreshCw],
      ["nano_defaults", "DEFAULTS", Wrench],
    ],
  },
];

function firstValue(source, keys) {
  if (!source) return undefined;
  for (const key of keys) {
    if (source[key] !== undefined && source[key] !== null && source[key] !== "") return source[key];
  }
  return undefined;
}

function nanoSerialText(value) {
  if (value === true) return "ok";
  if (value === false) return "fault";
  return textValue(value);
}

function nanoFaultText(value) {
  const text = textValue(value).trim();
  if (text === "-") return "";
  const normalized = text.toUpperCase();
  return ["0", "OK", "NONE", "NO_ERROR", "CLEAR", "CLEARED"].includes(normalized) ? "" : text;
}

function minutesFromTime(value) {
  const match = String(value || "").match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return null;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59) return null;
  return hours * 60 + minutes;
}

function timeFromMinutes(value) {
  const minutes = ((Number(value) % 1440) + 1440) % 1440;
  const hours = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return `${String(hours).padStart(2, "0")}:${String(mins).padStart(2, "0")}`;
}

function nextWindowDefaults(schedule) {
  const start = minutesFromTime(schedule?.start_time);
  const fallbackStart = start !== null && start < 12 * 60 ? 18 * 60 : 5 * 60;
  return {
    start_time: timeFromMinutes(fallbackStart),
    stop_time: timeFromMinutes(fallbackStart + 45),
  };
}

function SchedulerPanel({ schedules = [], schedulerGuard = {}, reload, setToast }) {
  const [drafts, setDrafts] = useState({});
  const [busy, setBusy] = useState("");
  const schedulesByDay = useMemo(() => dayLabels.map((label, dayIndex) => ({
    label,
    dayIndex,
    rows: schedules
      .filter((row) => Number(row.day_of_week) === dayIndex)
      .sort((a, b) => String(a.start_time || "").localeCompare(String(b.start_time || "")) || Number(a.id || 0) - Number(b.id || 0)),
  })), [schedules]);

  useEffect(() => {
    setDrafts((current) => {
      const next = { ...current };
      for (const schedule of schedules) {
        if (!next[schedule.id]) {
          next[schedule.id] = {
            start_time: schedule.start_time || "06:00",
            stop_time: schedule.stop_time || "06:20",
            is_active: Boolean(schedule.is_active),
          };
        }
      }
      return next;
    });
  }, [schedules]);

  function updateDraft(id, key, value) {
    setDrafts((current) => ({
      ...current,
      [id]: {
        ...(current[id] || {}),
        [key]: value,
      },
    }));
  }

  async function saveSchedule(schedule) {
    const draft = drafts[schedule.id] || schedule;
    setBusy(String(schedule.id));
    try {
      await api(`/api/irrigation/schedules/${schedule.id}`, {
        method: "PUT",
        body: JSON.stringify({
          start_time: draft.start_time,
          stop_time: draft.stop_time,
          is_active: Boolean(draft.is_active),
        }),
      });
      setToast("Schedule saved");
      await reload();
    } catch (err) {
      setToast(err.message);
    } finally {
      setBusy("");
    }
  }

  async function addSchedule(dayIndex, rows = []) {
    const source = rows[rows.length - 1] || { day_of_week: dayIndex };
    const defaults = nextWindowDefaults(source);
    const dayLabel = dayLabels[dayIndex] || source.label || "Schedule";
    setBusy(`add-${dayIndex}`);
    try {
      await api("/api/irrigation/schedules", {
        method: "POST",
        body: JSON.stringify({
          day_of_week: dayIndex,
          label: dayLabel,
          start_time: defaults.start_time,
          stop_time: defaults.stop_time,
          is_active: false,
        }),
      });
      setToast("Schedule window added");
      await reload();
    } catch (err) {
      setToast(err.message);
    } finally {
      setBusy("");
    }
  }

  async function deleteSchedule(schedule) {
    setBusy(`delete-${schedule.id}`);
    try {
      await api(`/api/irrigation/schedules/${schedule.id}`, { method: "DELETE" });
      setToast("Schedule window deleted");
      await reload();
    } catch (err) {
      setToast(err.message);
    } finally {
      setBusy("");
    }
  }

  return (
    <article className="panel scheduler-panel">
      <div className="panel-head">
        <h2 className="panel-title"><CalendarDays size={17} aria-hidden="true" /> Scheduler</h2>
        <span>{schedulerGuard.blocked ? `Blocked: manual valve ${schedulerGuard.state || "OPEN"}` : `${schedules.length} windows | Weekly DB config`}</span>
      </div>
      {schedulerGuard.blocked && (
        <div className="scheduler-blocked">
          Az ütemezett indításhoz friss, igazoltan zárt kézicsap-állapot kell. Jelenlegi jelzés: {schedulerGuard.state || "UNKNOWN"}.
        </div>
      )}
      <div className="schedule-list">
        {schedulesByDay.map((day) => (
          <div className={`schedule-day ${day.rows.some((row) => row.is_today) ? "today" : ""}`} key={day.dayIndex}>
            <div className="schedule-day-head">
              <div>
                <strong>{day.label}</strong>
                <span>{day.rows.length} windows</span>
              </div>
              <IconButton icon={Plus} disabled={busy === `add-${day.dayIndex}`} onClick={() => addSchedule(day.dayIndex, day.rows)}>
                {busy === `add-${day.dayIndex}` ? "Adding" : "Add window"}
              </IconButton>
            </div>
            <div className="schedule-day-rows">
              {day.rows.map((schedule, index) => {
                const draft = drafts[schedule.id] || schedule;
                const active = Boolean(draft.is_active);
                const unsaved =
                  active !== Boolean(schedule.is_active) ||
                  draft.start_time !== schedule.start_time ||
                  draft.stop_time !== schedule.stop_time;
                const rowClass = [
                  "schedule-row",
                  active ? "active" : "",
                  schedule.is_today ? "today" : "",
                  schedule.should_run_now ? "due-now" : "",
                  schedulerGuard.blocked && schedule.should_run_now ? "blocked" : "",
                  unsaved ? "unsaved" : "",
                ].filter(Boolean).join(" ");
                return (
                  <div className={rowClass} key={schedule.id}>
                    <label className="schedule-active">
                      <input
                        type="checkbox"
                        checked={active}
                        onChange={(event) => updateDraft(schedule.id, "is_active", event.target.checked)}
                      />
                      <span>Window #{schedule.window_index || index + 1}</span>
                    </label>
                    <label>
                      <span>Start</span>
                      <input
                        className="time24-input"
                        type="text"
                        inputMode="numeric"
                        pattern="[0-2][0-9]:[0-5][0-9]"
                        placeholder="06:00"
                        maxLength="5"
                        value={draft.start_time || "06:00"}
                        onChange={(event) => updateDraft(schedule.id, "start_time", event.target.value)}
                      />
                    </label>
                    <label>
                      <span>Stop</span>
                      <input
                        className="time24-input"
                        type="text"
                        inputMode="numeric"
                        pattern="[0-2][0-9]:[0-5][0-9]"
                        placeholder="06:20"
                        maxLength="5"
                        value={draft.stop_time || "06:20"}
                        onChange={(event) => updateDraft(schedule.id, "stop_time", event.target.value)}
                      />
                    </label>
                    <div className="schedule-meta">
                      <Clock size={14} aria-hidden="true" />
                      <span>{schedule.duration_minutes || "-"} min</span>
                    </div>
                    <div className="schedule-status">
                      {schedulerGuard.blocked && schedule.should_run_now ? "BLOCKED" : schedule.should_run_now ? "RUN WINDOW" : (schedule.schedule_status || (schedule.is_today ? "today" : "disabled")).replaceAll("_", " ").toUpperCase()}
                      {unsaved ? " | UNSAVED" : ""}
                    </div>
                    <div className="schedule-actions">
                      <IconButton icon={Save} disabled={busy === String(schedule.id)} onClick={() => saveSchedule(schedule)}>
                        {busy === String(schedule.id) ? "Saving" : "Save"}
                      </IconButton>
                      {schedule.can_delete && (
                        <IconButton icon={Trash2} disabled={busy === `delete-${schedule.id}`} onClick={() => deleteSchedule(schedule)}>
                          {busy === `delete-${schedule.id}` ? "Deleting" : "Delete"}
                        </IconButton>
                      )}
                    </div>
                  </div>
                );
              })}
              {!day.rows.length && (
                <IconButton icon={Plus} disabled={busy === `add-${day.dayIndex}`} onClick={() => addSchedule(day.dayIndex, [])}>
                  {busy === `add-${day.dayIndex}` ? "Adding" : "Add first window"}
                </IconButton>
              )}
            </div>
          </div>
        ))}
      </div>
    </article>
  );
}

function irrigationSessionType(row = {}) {
  if (row.started_by === "physical_manual" || row.source === "physical_manual_valve") return "Manual tap";
  if (row.started_by === "scheduler") return "Auto schedule";
  if (row.started_by === "pilot") return "Pilot";
  if (String(row.started_by || "").includes("dashboard") || String(row.started_by || "").includes("admin")) return "App manual";
  return row.started_by || row.source || "-";
}

function SolarPanel({ live, nowMs }) {
  const solar = readSolar(live, nowMs);
  const nano = readNanoObservations(live, nowMs);
  return (
    <article className="panel">
      <div className="panel-head"><h2>Solar – töltésvezérlő</h2><span>{solarStateLabels[solar.state]}</span></div>
      <div className="decision-grid">
        <div><span>Akkufeszültség (solar)</span><strong>{unitValue(solar.battery_voltage, "V", 2)}</strong></div>
        <div><span>Töltőáram</span><strong>{unitValue(solar.charge_current, "A", 2)}</strong></div>
        <div><span>Napelem</span><strong>{unitValue(solar.pv_voltage, "V", 1)} / {unitValue(solar.pv_current, "A", 2)}</strong></div>
        <div><span>Töltésvezérlő hőmérséklete</span><strong>{unitValue(solar.controller_temp, "°C", 1)}</strong></div>
        <div><span>Mérés kora</span><strong>{unitValue(solar.ageSec, "s", 0)}</strong></div>
        <div><span>Lekérdezési időköz</span><strong>{unitValue(solar.poll_interval_ms == null ? null : solar.poll_interval_ms / 1000, "s", 0)}</strong></div>
      </div>
      <div className="pilot-result">
        <span>Az akkukímélő Auto-engedély és a hozzá tartozó beállítások az alábbi panelen láthatók.</span>
        <span>A solar kiesése nem vált Auto/Manual módot és nem jelent Nano-fallbackot. A Nano saját akkufeszültsége, szintérzékelői és védelmei továbbra is érvényesek.</span>
        <span>Pumpa Nano-visszajelzés: {nano.physical?.pump === 1 || nano.physical?.pump === true ? "BE" : nano.physical?.pump === 0 || nano.physical?.pump === false ? "KI" : "ismeretlen"} | Nano akkufeszültség: {unitValue(nano.physical?.voltage_12v, "V", 2)}</span>
        {solar.known && <span>Minta: {solar.sample_id} | Próbálkozás: {solar.attempt_id} | Sikertelen mérések egymás után: {solar.consecutive_failures}{solar.last_error_code ? ` | Modbus hiba: ${solar.last_error_code}, regiszter: 0x${Number(solar.last_error_register).toString(16).toUpperCase()}` : ""}</span>}
      </div>
    </article>
  );
}

export default function Irrigation({ snapshot, reload, setToast }) {
  const [duration, setDuration] = useState(20);
  const [busy, setBusy] = useState("");
  const [configDraft, setConfigDraft] = useState({});
  const [configRequest, setConfigRequest] = useState(null);
  const acknowledgedConfigRequest = useRef(null);
  const [observationNow, setObservationNow] = useState(Date.now);
  useEffect(() => { const timer = setInterval(() => setObservationNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const irrigation = snapshot.irrigation;
  const live = irrigation.live || {};
  const liveTopic = (name) => live.topics?.[name] || null;
  const liveJson = (name) => {
    const item = liveTopic(name);
    return item && typeof item.json === "object" && !Array.isArray(item.json) ? item.json : null;
  };
  const firstLatest = (entityName, key) =>
    irrigation.latest?.find((row) => row.entity_name === entityName && row.key === key) || null;
  const latestByKey = (key) => irrigation.latest?.find((row) => row.key === key) || null;

  const observed = useMemo(() => readNanoObservations(live, observationNow), [live, observationNow]);
  const nano = observed.status.json;
  const metrics = observed.metrics.json;
  const physical = observed.physical;
  const tankLive = liveJson("tank_level");
  const configObservation = useMemo(() => readNanoConfiguration(live, observationNow), [live, observationNow]);
  const cfg = configObservation.values || EMPTY_NANO_CONFIG;
  const nanoControl = useMemo(() => readNanoControl(live, observationNow), [live, observationNow]);
  const nanoProtection = useMemo(() => readNanoProtection(live, observationNow), [live, observationNow]);
  const nanoSeason = useMemo(() => readNanoSeason(live, observationNow), [live, observationNow]);
  const configResult = nanoConfigRequestState(configObservation, configRequest, observationNow);
  const valveGuard = readNanoValveGuard(live, observationNow);
  const diag = liveJson("esp_diag");
  const solar = liveJson("solar");

  useEffect(() => {
    if (configResult?.phase !== "confirmed" || !configRequest?.key || acknowledgedConfigRequest.current === configRequest.id) return;
    acknowledgedConfigRequest.current = configRequest.id;
    setConfigDraft(current => {
      if (current[configRequest.key] !== configRequest.value) return current;
      const next = { ...current }; delete next[configRequest.key]; return next;
    });
  }, [configResult?.phase, configRequest]);

  const summary = useMemo(() => {
    const running = irrigation.sessions.find((item) => item.status === "running");
    const valveLive = textValue(physical?.valve);
    const manualValveLive = textValue(physical?.manual_valve);
    const valveText = valveLive !== "-" ? valveLive : "UNKNOWN";
    const manualValveText = manualValveLive;
    const valveLooksOpen = ["OPEN", "OPENING", "MOVING_OPEN", "BETWEEN"].some((part) => valveText.toUpperCase().includes(part));
    const manualValveLooksOpen = ["OPEN", "OPENING", "BETWEEN"].some((part) => manualValveText.toUpperCase().includes(part));
    const wateringSources = [
      valveLooksOpen ? "motorized valve" : "",
      manualValveLooksOpen ? "manual valve" : "",
    ].filter(Boolean);
    const valvesClosed = valveText === "CLOSED" && manualValveLive === "CLOSED";
    const manualState = wateringSources.length ? "Watering" : valvesClosed ? "Deactivated" : "Unknown";
    const manualMeta = wateringSources.length
      ? `${wateringSources.join(" + ")} open | valve=${valveText} | manual=${manualValveText}`
      : running
        ? `Session active; valve=${valveText} | manual=${manualValveText}`
        : `valve=${valveText} | manual=${manualValveText}`;

    const tank = firstLatest("Tank_level", "liquid_level_percent") || latestByKey("liquid_level_percent");
    const tankPercent = firstValue(tankLive, ["liquid_level_percent", "percent", "level_percent"]);
    const tankDepthM = firstValue(tankLive, ["liquid_depth"]);
    const tankDepthCm = tankDepthM !== undefined ? Number(tankDepthM) * 100 : undefined;
    const pumpValue = firstValue(physical, ["pump"]);
    const currentValue = firstValue(metrics || nano, ["current_a", "pump_metrics_current_a"]);
    const voltageValue = firstValue(metrics || nano, ["voltage_12v", "pump_metrics_voltage_12v"]);
    const energy = irrigation.energy_daily[0];
    const nanoSerialHealthy = firstValue(nano, ["serial_healthy"]);
    const healthValue = textValue(nano?.health ?? nano?.nano_health);
    const nanoFault = nanoFaultText(firstValue(nano, [
      "code_text",
      "nano_code_text",
      "fault_text",
      "last_fault",
      "last_error",
      "error_name",
      "pump_error",
      "error",
      "fault",
      "code",
      "nano_code",
    ]));
    const healthParts = [
      healthValue,
      `nano serial=${nanoSerialText(nanoSerialHealthy)}`,
      nanoFault,
    ].filter(Boolean);
    const soilSensors = [
      { label: "Garden", name: "Moisture_02", monitorOnly: false },
      { label: "Flower", name: "Moisture_03", monitorOnly: true },
    ].map((sensor) => {
      const moisture = firstLatest(sensor.name, "soil_moisture");
      const dry = firstLatest(sensor.name, "dry");
      const temperature = firstLatest(sensor.name, "temperature");
      return { ...sensor, moisture, dry, temperature };
    });
    const primarySoil = soilSensors.find((sensor) => sensor.moisture) || soilSensors[0];
    const soilMetaParts = soilSensors
      .filter((sensor) => sensor.moisture && sensor.monitorOnly)
      .map((sensor) => {
        const dryText = sensor.dry?.v_bool === true ? "dry" : sensor.dry?.v_bool === false ? "wet" : "n/a";
        return `${sensor.label} monitor only: ${valueText(sensor.moisture)}% ${dryText}`;
      });
    const soilMeta = primarySoil?.moisture
      ? [...soilMetaParts, dateText(primarySoil.moisture.ts)].filter(Boolean).join(" | ")
      : "Visible only, no automation";

    return {
      running,
      manualState,
      manualMeta,
      tankState: tankPercent !== undefined ? `${numberText(tankPercent, 0)}%${Number.isFinite(tankDepthCm) ? ` | ${numberText(tankDepthCm, 0)} cm` : ""}` : tank ? `${valueText(tank)}%` : "-",
      tankMeta: tankPercent !== undefined ? `L=${textValue(nano?.low)} | H=${textValue(nano?.high)} | MQTT age ${ageText(liveTopic("tank_level"))}` : tank ? `L=${textValue(nano?.low)} | H=${textValue(nano?.high)} | DB ${dateText(tank.ts)}` : "No data yet",
      pumpState: pumpValue !== undefined ? (Number(pumpValue) ? "Filling" : "Idle") : "Unknown",
      pumpMeta: nano || metrics ? `${unitValue(currentValue, "A")} | ${unitValue(voltageValue, "V")}` : "Nincs friss Nano-adat",
      energyState: energy?.amp_hours !== null && energy?.amp_hours !== undefined ? `${numberText(energy.amp_hours, 2)} Ah` : "No data",
      energyMeta: energy?.amp_hours !== null && energy?.amp_hours !== undefined ? `${unitValue(energy.watt_hours, "Wh", 1)} | active ${numberText(energy.active_minutes, 0)} min | max ${unitValue(energy.max_current_a, "A", 1)} | ${energy.current_samples || 0} samples` : "Waiting for pump current samples",
      healthState: nano ? healthParts.join(" | ") : "Unknown",
      healthMeta: nanoFault ? `Nano fault: ${nanoFault} | Age: ${ageText(liveTopic("esp_nano_status"))}` : `Age: ${ageText(liveTopic("esp_nano_status"))}`,
      healthBad: !nano || healthValue.includes("FAULT") || nanoSerialHealthy === false || Boolean(nanoFault),
      modeState: textValue(nano?.mode || nano?.current_mode),
      tempState: `${numberText(physical?.temp_c, 2)} C`,
      espState: `wifi=${textValue(diag?.wifi_rssi)} | nano=${textValue(observed.online)}`,
      espMeta: [
        diag?.firmware_version ? `FW ${diag.firmware_version}` : null,
        nano?.firmware_version ? `Nano FW ${nano.firmware_version}` : null,
        nano?.firmware_version && nano?.protocol_version != null ? `UART v${nano.protocol_version}` : null,
        nano?.request_protocol === 3 ? `CMD v3: ${nano.request_session_ready ? "ready" : "waiting"}` : null,
        diag?.uptime_sec != null ? `Uptime: ${numberText(diag.uptime_sec, 0)} s` : null,
        diag?.ota_state ? `OTA: ${diag.ota_state}` : null,
        nanoWatchdogText(live, observationNow),
        `Age: ${ageText(liveTopic("esp_diag") || liveTopic("esp_nano_status"))}`,
      ].filter(Boolean).join(" | "),
      configState: configObservation.verified
        ? `12/12 | ${cfg.saved_matches_runtime && cfg.eeprom_valid ? "EEPROM-mal egyezett" : "RAM-értékek; nem igazoltan mentve"} | ${configOriginLabels[cfg.change_origin] || cfg.config_source}`
        : configObservation.current ? "Régi firmware: nem azonosított másolat" : "Nincs teljes, friss paramétermásolat",
      solarState: `bat=${textValue(solar?.battery_voltage)} V | chg=${textValue(solar?.charge_current)} A`,
      solarMeta: `pv=${textValue(solar?.pv_voltage)} V / ${textValue(solar?.pv_current)} A | Age: ${ageText(liveTopic("solar"))}`,
      soilState: primarySoil?.moisture ? `${primarySoil.label}: ${valueText(primarySoil.moisture)}%` : "-",
      soilMeta,
    };
  }, [irrigation, live, nano, metrics, physical, tankLive, cfg, configObservation, diag, solar, observed]);

  async function sendCommand(name) {
    setBusy(name);
    try {
      if (name === "valve_open") {
        await api("/api/irrigation/manual/start", {
          method: "POST",
          body: JSON.stringify({ duration_minutes: Number(duration || 20), started_by: "react-admin" }),
        });
        setToast("Valve opened, safety close scheduled");
      } else {
        const response = await api("/api/irrigation/command", {
          method: "POST",
          body: JSON.stringify({ name }),
        });
        if (name === 'mode_auto' || name === 'mode_manual') {
          setToast(`A Nano igazoltan elmentette: ${response.nano_control?.selected_mode === 'manual' ? 'Manual' : 'Auto'}.`);
        } else if (response.request_id) {
          setConfigRequest({ id: response.request_id, name, startedMs: Date.now() });
          setToast("Elküldve; a Nano visszaigazolására vár.");
        } else setToast("Command sent");
      }
      await reload();
    } catch (err) {
      setToast(err.message);
    } finally {
      setBusy("");
    }
  }

  async function stopManual() {
    setBusy("stop_manual");
    try {
      await api("/api/irrigation/manual/stop", { method: "POST", body: "{}" });
      setToast("Valve close command sent");
      await reload();
    } catch (err) {
      setToast(err.message);
    } finally {
      setBusy("");
    }
  }

  async function setNanoConfig(key) {
    setBusy(`cfg-${key}`);
    try {
      const value = configDraft[key] ?? (cfg[key] == null ? "" : configValueText(cfg[key]));
      const response = await api("/api/irrigation/nano-config", {
        method: "POST",
        body: JSON.stringify({ key, value }),
      });
      setConfigRequest({ id: response.request_id, name: "nano_set", key, value, startedMs: Date.now() });
      setToast("Elküldve; a teljes Nano-visszaolvasásra vár.");
      await reload();
    } catch (err) {
      setToast(err.message);
    } finally {
      setBusy("");
    }
  }

  async function setSeason(profile) {
    setBusy(`season-${profile}`);
    try {
      await api('/api/admin/season-profiles/irrigation/activate', {
        method:'POST',body:JSON.stringify({profile}),
      });
      setToast(`A Nano igazoltan elmentette: ${profile==='winter'?'Winter':'Nyár'}.`);
    } catch (err) { setToast(err.message); }
    finally { await reload(); setBusy(''); }
  }

  return (
    <>
      <section className="tile-grid">
        <Card title="Watering" value={summary.manualState} meta={summary.manualMeta} icon={Droplets} />
        <Card title="Tank" value={summary.tankState} meta={summary.tankMeta} icon={Droplets} />
        <Card title="Pump / Fill" value={summary.pumpState} meta={summary.pumpMeta} icon={Activity} />
        <Card title="Pump Use Today" value={summary.energyState} meta={summary.energyMeta} icon={BatteryCharging} />
        <Card title="Health" value={summary.healthState} meta={summary.healthMeta} tone={summary.healthBad ? "bad" : ""} icon={Activity} />
        <Card title="Temperature" value={summary.tempState} meta={`Age: ${ageText(liveTopic("pump_metrics") || liveTopic("esp_diag"))}`} icon={Gauge} />
        <Card title="ESP link" value={summary.espState} meta={summary.espMeta} icon={Activity} />
        <Card title="Solar" value={summary.solarState} meta={summary.solarMeta} icon={BatteryCharging} />
        <Card title="Soil Moisture" value={summary.soilState} meta={summary.soilMeta} icon={Droplets} />
        <PilotSummaryCards
          fallbackMode={nanoControl.verified ? `${nanoControl.selectedMode === 'manual' ? 'Manual' : 'Auto'} · ${controlLabels[nanoControl.owner]}` : 'Nem igazolt'}
          fallbackAge={ageText(liveTopic("esp_nano_status"))}
          seasonProfile={nanoSeason.verified ? (nanoSeason.profile==='winter'?'Winter':'Summer') : 'Nano állapot nem igazolt'}
        />
      </section>

      <article className="panel">
        <div className="panel-head"><h2>Tél / Nyár</h2><span>HC profil: {irrigation.season_profile?.profile==='winter'?'Winter':'Summer'}</span></div>
        <p>Nano: {nanoSeason.known?(nanoSeason.profile==='winter'?'Winter':'Summer'):'Ismeretlen'}{nanoSeason.verified?' · Tartós mentés igazolva':' · Tartós állapot nem igazolt'}</p>
        <p className="muted">Winter: pumpa tiltva, kézi csapvezérlés engedélyezett, időzített locsolás tiltva. Nyárra váltás után a tartálytöltés a Nano szabályai szerint elindulhat.</p>
        <div className="button-grid">
          <IconButton icon={Save} disabled={Boolean(busy)} onClick={()=>setSeason('winter')}>Winter beállítása</IconButton>
          <IconButton icon={Play} disabled={Boolean(busy)||!nanoSeason.known} onClick={()=>setSeason('summer')}>Nyár beállítása</IconButton>
          <IconButton icon={RefreshCw} disabled={Boolean(busy)} onClick={()=>sendCommand('nano_status_now')}>Állapot frissítése</IconButton>
        </div>
      </article>

      <article className="panel">
        <div className="panel-head"><h2>Tartálytöltés módja</h2><span>Nano EEPROM</span></div>
        <p>Választott: {nanoControl.known ? (nanoControl.selectedMode==='manual'?'Manual':'Auto') : 'Ismeretlen'} · {nanoControl.verified?'Tartós mentés igazolva':'Tartós állapot nem igazolt'}</p>
        <p>Vezérlés: {nanoControl.known?controlLabels[nanoControl.owner]:'Nincs friss Nano-visszajelzés; Fallback nem igazolható'}{nanoControl.known?` · ${blockLabels[nanoControl.blockReason] || nanoControl.blockReason}`:''}</p>
        <p className="muted">Auto: a Nano töltési igényét az ESP engedélyezi; 120 s kapcsolatvesztés után a Nano helyben vezérel. Manual: csak kézi pumpaindítás; kapcsolatvesztéskor a futás a helyi védelmekig folytatódik. A mód önállóan nem változik. Winter mindkettőben tiltja a pumpát. A napelemes szabályozás az S10 része.</p>
        <div className="button-grid">
          <IconButton icon={Settings} disabled={Boolean(busy)} onClick={()=>sendCommand('mode_auto')}>Auto</IconButton>
          <IconButton icon={Settings} disabled={Boolean(busy)} onClick={()=>sendCommand('mode_manual')}>Manual</IconButton>
        </div>
      </article>

      <article className="panel">
        <div className="panel-head"><h2>Helyi védelmek</h2><span>{nanoProtection.known ? 'Friss Nano-visszajelzés' : 'Nincs friss védelmi állapot'}</span></div>
        <div className="pilot-result">
          <span>Pumpa FET-hőtiltás: {nanoProtection.known ? nanoProtection.pump_overheat ? 'AKTÍV – pumpa tiltva' : 'nem aktív' : 'ismeretlen'}.</span>
          <span>Hőmérés: {nanoProtection.known ? nanoProtection.temperature_warning === 0 ? 'érvényes' : nanoProtection.temperature_warning === 1 ? 'hibás vagy még nincs érvényes minta' : 'elavult' : 'ismeretlen'} | Minta kora: {unitValue(nanoProtection.temperatureAgeSec, 's', 0)}.</span>
          <span>Hőmérési hiba csak figyelmeztet. Már kialakult hőtiltást csak friss, a visszaengedési határ alatti hőmérés old fel automatikusan.</span>
          <span>Motoros csap: {nanoProtection.known ? protectionValveLabels[nanoProtection.valve_fault_code] : 'ismeretlen'}. A csap hibája önmagában nem tiltja a pumpát.</span>
        </div>
      </article>

      <SolarPanel live={live} nowMs={observationNow} />
      <IrrigationSolarPolicy live={live} nowMs={observationNow} legacyConfig={irrigation.solar_pump_scheduler?.decision?.config} reload={reload} setToast={setToast} />
      <IrrigationRain live={live} history={irrigation.rain?.history} nowMs={observationNow} reload={reload} setToast={setToast} />

      <section className="grid two">
        <article className="panel">
          <div className="panel-head">
            <h2>Manual Watering</h2>
            <span>Valve command and automatic close</span>
          </div>
          <div className="inline-form">
            <label>
              Duration, min
              <input type="number" min="1" max={irrigation.manual_max_minutes} value={duration} onChange={(event) => setDuration(event.target.value)} />
            </label>
            <IconButton icon={Play} disabled={Boolean(busy)} onClick={() => sendCommand("valve_open")}>Open Valve</IconButton>
            <IconButton icon={Square} disabled={Boolean(busy)} className="secondary" onClick={stopManual}>Close Valve</IconButton>
          </div>
          {commandGroups.slice(0, 2).map((group) => (
            <React.Fragment key={group.title}>
              <h3>{group.title}</h3>
              <div className="button-grid">
                {group.commands.map(([name, label, Icon]) => (
                  <IconButton key={name} icon={Icon} disabled={Boolean(busy)||(name==='pump_on'&&(!nanoControl.verified||nanoControl.selectedMode!=='manual'||!nanoSeason.verified||nanoSeason.profile!=='summer'||nanoProtection.pump_overheat===true))} onClick={() => sendCommand(name)}>
                    {busy === name ? "Sending" : label}
                  </IconButton>
                ))}
              </div>
            </React.Fragment>
          ))}
          {liveJson("cmd_ack")?.stage && (
            <p role="status">
              Legutóbbi kérés: {textValue(liveJson("cmd_ack")?.command || liveJson("cmd_ack")?.cmd)} {textValue(liveJson("cmd_ack")?.argument)}
              {" | "}{({ sent: "Elküldve", accepted: "Nano elfogadta", rejected: "Elutasítva", unknown: "Eredmény ismeretlen", superseded: "Leállítás felülírta", gateway_handled: "ESP feldolgozta" })[liveJson("cmd_ack")?.stage] || liveJson("cmd_ack")?.stage}
              {" | "}{textValue(liveJson("cmd_ack")?.message)} | {ageText(liveTopic("cmd_ack"))}
              {" | Csap: "}{textValue(physical?.valve || "UNKNOWN")}
            </p>
          )}
          <p role="status">Nano csapnyitási feltétel: {valveGuard.label}
            {valveGuard.known && <> | Helyi korlát: {numberText(valveGuard.max_open_ms / 3600000, 2)} óra
              {" | Kiolvasáskori eltelt idő: "}{numberText(valveGuard.elapsed_ms / 60000, 1)} perc
              {" | Legutóbbi zárás oka: "}{valveCloseLabels[valveGuard.close_reason]}</>}
          </p>
          {(irrigation.session_recovery?.unresolved || []).map((item) => (
            <p key={`recovery-${item.id}`} role="status">
              Session #{item.id}: {item.status} | Age: {numberText(item.age_sec, 0)} s
              {" | "}Automatic close attempts: {item.attempts ?? "unknown"}/{item.max_attempts}
              {item.requires_attention ? " | Operator action required; automatic attempts exhausted or invalid." : " | Start blocked until the valve state is confirmed."}
              {item.next_attempt_at ? ` | Next attempt: ${dateText(item.next_attempt_at)}` : ""}
              {item.error ? ` | ${item.error}` : ""}
            </p>
          ))}
          <Table
            rows={irrigation.sessions}
            columns={[
              { key: "id", label: "ID" },
              { key: "type", label: "Type", render: (row) => irrigationSessionType(row) },
              { key: "status", label: "Status" },
              { key: "started_at", label: "Start", render: (row) => dateText(row.started_at) },
              { key: "requested_stop_at", label: "Stop target", render: (row) => dateText(row.requested_stop_at) },
              { key: "stopped_at", label: "Stopped", render: (row) => dateText(row.stopped_at) },
              { key: "error", label: "Details" },
            ]}
          />
        </article>

        <SchedulerPanel
          schedules={irrigation.schedules || []}
          schedulerGuard={irrigation.scheduler_guard || {}}
          reload={reload}
          setToast={setToast}
        />
      </section>

      <PilotDashboard setToast={setToast} />

      <section className="panel">
        <div className="panel-head">
          <h2>Nano Configuration</h2>
          <span>{summary.configState} | Kiolvasás kora: {configObservation.ageSec == null ? "—" : `${Math.ceil(configObservation.ageSec)} s`}</span>
        </div>
        {configResult && <p role="status">{configResult.label}{configResult.reason ? ` (${configResult.reason})` : ""}</p>}
        <p>A mezők a szerkesztett értéket mutatják; az átvett érték a legutóbbi teljes kiolvasásból származik.</p>
        {configObservation.verified && <p>Heartbeat: beállított {cfg.heartbeat_timeout_ms} ms, jelenleg érvényesülő {cfg.heartbeat_timeout_effective_ms} ms.
          {" | "}EEPROM: {cfg.eeprom_valid ? "érvényes" : "nincs érvényes mentés"}
          {" | Mentett ellenőrzőösszeg: "}{cfg.eeprom_valid ? cfg.saved_crc : "—"}{" | Futásidejű: "}{cfg.runtime_crc}
          {cfg.change_origin === 3 ? " | Az automatikus nullpontkalibráció futásidejű változás; nem mentjük magától." : ""}</p>}
        {configObservation.valveVerified && <p>Csapkorlát: {numberText(cfg.valve_max_open_ms / 3600000, 2)} óra.
          {" | Kézi csap nyitásakor zárás: "}{cfg.valve_manual_auto_close ? "bekapcsolva" : "kikapcsolva"}
          {" | Külön csapbeállítás-mentés: "}{cfg.valve_policy?.saved_matches_runtime ? "igazolt" : "eltér vagy még nincs mentve"}.
          Új motoros nyitáshoz igazoltan zárt kézi csap kell. Alacsony feszültségnél a futó locsolás folytatódhat; új nyitás tiltott.</p>}
        {configObservation.protectionVerified && <p>Helyi védelmek mentése: {cfg.protection_policy?.saved_matches_runtime ? 'igazolt' : 'eltér vagy még nincs mentve'}.
          Hővédelem: {cfg.pump_temp_protection ? 'bekapcsolva' : 'kikapcsolva'}, leállítás {cfg.pump_temp_limit_c} °C felett, automatikus feloldás {cfg.pump_temp_recovery_c} °C alatt.
          Csapáramvédelem: {cfg.valve_current_protection ? 'bekapcsolva' : 'kikapcsolva'}, {cfg.valve_current_limit_ma} mA; túláram után kézi hibanyugtázás kell.
          A visszaengedési hőhatár legyen kisebb a leállításinál; a hőmérés korhatára legalább az időköz +1000 ms.</p>}
        <div className="config-grid">
          {[...nanoConfigFields,...(configObservation.valveVerified ? nanoValveConfigFields : []),...(configObservation.protectionVerified ? nanoProtectionConfigFields : [])].map(([key, label, minimum, maximum]) => (
            <React.Fragment key={key}>
              <label htmlFor={`cfg-${key}`}>{label}<br /><small>Átvett: {configValueText(cfg[key])} · {minimum}–{maximum}</small></label>
              <input id={`cfg-${key}`} value={configDraft[key] ?? (cfg[key] == null ? "" : configValueText(cfg[key]))} onChange={(event) => setConfigDraft({ ...configDraft, [key]: event.target.value })} />
              <IconButton icon={Save} disabled={Boolean(busy)} onClick={() => setNanoConfig(key)}>SET</IconButton>
            </React.Fragment>
          ))}
        </div>
        <div className="button-row">
          <IconButton icon={RefreshCw} disabled={Boolean(busy) || !Object.keys(configDraft).length} onClick={() => setConfigDraft({})}>Szerkesztések elvetése</IconButton>
          {commandGroups[2].commands.map(([name, label, Icon]) => (
            <IconButton key={name} icon={Icon} disabled={Boolean(busy)||(name==='pump_on'&&(!nanoControl.verified||nanoControl.selectedMode!=='manual'||!nanoSeason.verified||nanoSeason.profile!=='summer'||nanoProtection.pump_overheat===true))} onClick={() => sendCommand(name)}>{label}</IconButton>
          ))}
        </div>
      </section>

    </>
  );
}
