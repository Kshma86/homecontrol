import React, { useRef, useState } from "react";
import { api } from "../../apiClient";
import { commandStatus, createCommandSender } from "./radiatorManualModel.mjs";
import { radiatorTime, radiatorValue } from "./radiatorMonitorModel.mjs";

export default function RadiatorManualControl({ state, available, refresh }) {
  const [mode, setMode] = useState("heat");
  const [target, setTarget] = useState("20");
  const [busy, setBusy] = useState(false);
  const [requestId, setRequestId] = useState("");
  const [receipt, setReceipt] = useState(null);
  const [error, setError] = useState("");
  const sender = useRef(null);
  const sending = useRef(false);
  if (!sender.current) sender.current = createCommandSender(body => api("/api/admin/radiator-monitor/command", {
    method: "POST", body: JSON.stringify(body), timeoutMs: 15000,
  }));
  const rows = state?.commands || [];
  const current = (requestId ? rows.find(row => row.id === requestId) || receipt : rows[0]);
  const disabled = busy || !available || !state?.available;
  async function send(settings) {
    if (disabled || sending.current) return;
    sending.current = true;
    setError("");
    try {
      const result = await sender.current(settings, id => {
        setBusy(true); setRequestId(id); setReceipt(null);
      });
      if (result) setReceipt(result.command);
    } catch (failure) {
      setError(`A kérés eredményét ellenőrizni kell: ${failure.message}. A HC nem küldi újra automatikusan.`);
    } finally {
      sending.current = false;
      setBusy(false);
      refresh();
    }
  }
  return <fieldset className="safety-settings-group"><legend>Kézi tesztvezérlés</legend>
    <p>Ezek a gombok ténylegesen vezérlik a termosztátot. A HC ablakfigyelése egyelőre csak javaslatot ad, ezért nyitott ablaknál sem állítja le a kézzel indított fűtést.</p>
    <p>Minden kézi parancs kikapcsolja az aktív Boost / időzített felülbírálást. A készülék beépített ablakfelismerése és más saját szabályai továbbra is befolyásolhatják a fűtést.</p>
    <form onSubmit={event => {
      event.preventDefault();
      send({ system_mode: mode, ...(mode === "heat" ? { occupied_heating_setpoint: Number(target) } : {}) });
    }}>
      <div className="form-grid">
        <label>Üzemmód<select value={mode} disabled={disabled} onChange={event => setMode(event.target.value)}>
          <option value="heat">Állandó hőmérséklet</option><option value="auto">Auto / készülék heti programja</option><option value="off">OFF / fagyvédelem</option>
        </select></label>
        <label>Célhőmérséklet (°C)<input type="number" min="5" max="30" step="0.5" required value={target}
          disabled={disabled || mode !== "heat"} onChange={event => setTarget(event.target.value)} /></label>
      </div>
      <button type="submit" disabled={disabled}>{busy ? "Küldés…" : "Beállítás küldése"}</button>{" "}
      <button type="button" disabled={disabled} onClick={() => send({ system_mode: "heat", occupied_heating_setpoint: 20 })}>20 °C tartása</button>{" "}
      <button type="button" disabled={disabled} onClick={() => send({ system_mode: "off" })}>OFF – fagyvédelem</button>
    </form>
    {!available || !state?.available ? <p>Friss HC-ellenőrzésre várunk; a kézi küldés jelenleg nem elérhető.</p> : null}
    {error && <p role="alert">{error}</p>}
    <div aria-live="polite">
      {requestId && !current && <p>Parancs: <code>{requestId}</code> · A küldés eredménye még nem igazolt.</p>}
      {current && <p>Parancs: <code>{current.id}</code><br />
        {commandStatus[current.status] || "Ismeretlen eredmény"} · {radiatorTime(current.created_at)}<br />
        Kért mód: {radiatorValue(current.payload?.system_mode)}{current.payload?.occupied_heating_setpoint != null ? ` · ${radiatorValue(current.payload.occupied_heating_setpoint)} °C` : ""}
        {current.observed_at && <> · Egyezés: {radiatorTime(current.observed_at)}</>}
      </p>}
    </div>
    <small>Az egyező eszközadat nem mért szelepmozgás vagy radiátorhőmérséklet. A ténylegesen közölt értékek a fenti állapotpanelen látszanak. Újabb parancs csak újabb gombnyomásra indul.</small>
    {rows.length > 1 && <details><summary>Korábbi kézi parancsok</summary>
      <ul>{rows.slice(0, 20).map(row => <li key={row.id}>{radiatorTime(row.created_at)} · {radiatorValue(row.payload?.system_mode)}
        {row.payload?.occupied_heating_setpoint != null ? ` · ${radiatorValue(row.payload.occupied_heating_setpoint)} °C` : ""} · {commandStatus[row.status]}</li>)}</ul>
    </details>}
  </fieldset>;
}
