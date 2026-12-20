import React from "react";
import { RefreshCw, Thermometer } from "lucide-react";
import { usePolledContext } from "../../apiClient";
import { TimeLineChart } from "../../chartPrimitives";
import { radiatorView, radiatorValue, radiatorTime } from "./radiatorMonitorModel.mjs";
import RadiatorManualControl from "./RadiatorManualControl";

export default function RadiatorMonitor() {
  const { data, error, loading, refresh } = usePolledContext("/api/admin/radiator-monitor", { intervalMs: 5000 });
  const view = radiatorView(data, error);
  const values = data?.values || {};
  const value = (key) => radiatorValue(values[key]?.value);
  const primary = [
    ["Mért hőmérséklet", `${value("local_temperature")} °C`],
    ["Készülék célhőmérséklete", `${value("occupied_heating_setpoint")} °C`],
    ["Készülék üzemmódja", { auto: "Auto / heti program", heat: "Állandó hőmérséklet", off: "OFF / fagyvédelem" }[values.system_mode?.value] || "Ismeretlen"],
    ["Jelentett működés", { heat: "Fűtési igény", idle: "Nyugalomban" }[values.running_state?.value] || "Ismeretlen"],
    ["Elem", `${value("battery")} %`], ["Rádiójel (LQI)", value("linkquality")],
  ];
  const settings = [
    ["Gyerekzár", "child_lock"], ["Beépített ablakfelismerés", "open_window"],
    ["Észlelt ablaknyitás", "open_window_detected"], ["Ideiglenes mód", "temporary_mode_mode"],
    ["Ideiglenes célhőmérséklet", "temporary_mode_target_temperature"],
    ["Külső célérték követése", "remote_temperature_linkage"], ["Hőmérséklet forrása", "temperature_sensor_select"],
    ["Intelligens szabályozás", "smart_temperature_control"], ["Fagyvédelmi hőmérséklet", "frost_protection_temperature"],
    ["Beállított nyitás fűtéskor (%)", "heating_valve_position"], ["Beállított nyitás nyugalomban (%)", "idle_valve_position"],
    ["Alacsony elemnél szelepállapot", "low_battery_valve_state"], ["Aktív heti program", "schedule_active_group"],
    ["Hibajelzés", "fault_status"], ["Kalibráció", "motor_travel_calibration_status"],
  ];
  return <section className="panel" aria-label="Radiátor monitorozása">
    <div className="panel-head">
      <h2><Thermometer size={18} /> {data?.thermostat?.name || "Radiátormonitor"}</h2>
      <span className="status-pill warn">Automatika: csak monitorozás</span>
      <button type="button" onClick={() => refresh()} disabled={loading} aria-label="Radiátormonitor frissítése"><RefreshCw size={15} /> Frissítés</button>
    </div>
    <p className="replace-note">A HC automatikusan figyeli az eszközt és az ablakot, automatikus vezérlőparancsot nem küld. A tervezett normál célhőmérséklet 20 °C. Kézi tesztparancs az alábbi panelről küldhető.</p>
    {error && <p role="alert">Az adatok frissítése nem sikerült: {error}</p>}
    <div className="form-grid">
      <fieldset className="safety-settings-group"><legend>HC javasolt működés</legend>
        <strong className={`status-pill ${view.tone}`}>{view.label}</strong>
        <p>{view.reason}</p>
        <p>{data?.window?.name || "Kiválasztott ablak"}: <strong>{view.windowLabel}</strong></p>
        <small>Ablakjelzés: {radiatorTime(data?.window?.ts)} · HC ellenőrzés: {radiatorTime(data?.checked_at)}</small>
      </fieldset>
      <fieldset className="safety-settings-group"><legend>Termosztát által közölt állapot</legend>
        <dl>{primary.map(([label, text]) => <div key={label}><dt>{label}</dt><dd>{text}</dd></div>)}</dl>
        <small>{data?.thermostat?.model || "Nincs eszközadat"} · {data?.thermostat?.ext_id || "Nincs eszközazonosító"}</small>
      </fieldset>
    </div>
    {view.warnings.length > 0 && <ul>{view.warnings.map(w => <li key={w.code}>{w.message}</li>)}</ul>}
    {!data?.registered && <p>{data?.message || "A monitor első adatbetöltésére várunk."}</p>}
    <p className="replace-note">A „fűtési igény” nem mért radiátorhőmérséklet. Az OFF mód fagyvédelmet tart fenn; a beépített ablakfelismerés nem azonos a kiválasztott nyitásérzékelővel.</p>
    <RadiatorManualControl state={data?.manual_control} available={!error && data?.ok === true && !data?.stale && data?.registered === true} refresh={refresh} />
    <details><summary>Működést befolyásoló beállítások és adatfrissesség</summary>
      <div className="table-wrap"><table><thead><tr><th>Beállítás</th><th>Közölt érték</th><th>Utoljára eltárolva</th></tr></thead>
        <tbody>{settings.map(([label, key]) => <tr key={key}><td>{label}</td><td>{value(key)}</td><td>{radiatorTime(values[key]?.ts)}{values[key]?.meta?.retained !== false && values[key] ? " · tárolt / nem igazolt élő adat" : ""}</td></tr>)}</tbody>
      </table></div>
      <details><summary>Összes érkezett eszközadat</summary><pre style={{ overflowX: "auto", maxHeight: 360 }}>{JSON.stringify(Object.fromEntries(Object.entries(values).map(([key, row]) => [key, row.value])), null, 2)}</pre></details>
    </details>
    <details><summary>Hőmérsékletek az elmúlt 24 órában</summary>
      <p>Érkezett mérések 5 perces átlaga. Az adatgyűjtés a regisztráció után indul.</p>
      <div className="grid two"><div><h3>Mért hőmérséklet</h3><TimeLineChart rows={data?.history || []} valueKey="temperature" unit="°C" height={190} /></div>
        <div><h3>Készülék célhőmérséklete</h3><TimeLineChart rows={data?.history || []} valueKey="setpoint" unit="°C" height={190} /></div></div>
    </details>
    <details><summary>HC javasolt működésének eseményei</summary>
      <div className="table-wrap"><table><thead><tr><th>Időpont</th><th>Javaslat / ok</th><th>Készülék</th></tr></thead>
        <tbody>{(data?.events || []).map(event => <tr key={event.id}><td>{radiatorTime(event.ts)}</td><td>{event.payload?.reason}</td>
          <td>{radiatorValue(event.payload?.actual_mode)} · {radiatorValue(event.payload?.actual_target)} °C · {radiatorValue(event.payload?.actual_running_state)}</td></tr>)}
          {!data?.events?.length && <tr><td colSpan={3}>Még nincs rögzített állapotváltozás.</td></tr>}</tbody>
      </table></div>
    </details>
  </section>;
}
