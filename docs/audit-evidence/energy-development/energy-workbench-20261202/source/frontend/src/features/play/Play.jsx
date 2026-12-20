import React, { useEffect, useState } from "react";
import { CalendarDays, Plug, Power, Save, Sparkles } from "lucide-react";
import { api, usePolledContext } from "../../apiClient";
import { IconButton } from "../../uiPrimitives";
import { powerWallValue, switchOn } from "../powerWall/powerWallCommon";
import "./play.css";
import BoilerConsumption from "./BoilerConsumption";

const DAYS = ["Hétfő", "Kedd", "Szerda", "Csütörtök", "Péntek", "Szombat", "Vasárnap"];
function draftOf(channel) {
  return { entity_id: channel.entity_id, enabled: channel.enabled,
    weekly_schedule: channel.weekly_schedule ?? DAYS.map((_, day) => ({ day,
      enabled: (channel.weekdays ?? [0, 1, 2, 3, 4, 5, 6]).includes(day), start: channel.window_start, end: channel.window_end })) };
}
function LightSchedule({ channel, devices, onSaved, setToast }) {
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { if (draft === null) setDraft(draftOf(channel)); }, [channel, draft]);
  function change(key, value) {
    setDraft(current => ({ ...current, [key]: value, ...(key === "entity_id" && value === null ? { enabled: false } : {}) }));
    setMessage(""); setError("");
  }
  function changeDay(day, key, value) {
    change("weekly_schedule", draft.weekly_schedule.map(row => row.day === day ? { ...row, [key]: value } : row));
  }
  async function save(event) {
    event.preventDefault();
    if (!draft || busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api(`/api/play/${channel.slot}`, { method: "PUT", body: JSON.stringify(draft) });
      onSaved(result);
      setDraft(draftOf(result.channels.find(item => item.slot === channel.slot)));
      setMessage("Beállítások elmentve."); setToast(`${channel.name} elmentve.`);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  async function manual(value) {
    if (busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api(`/api/play/${channel.slot}/command`, { method: "POST", body: JSON.stringify({ value }) });
      onSaved(result);
      setMessage("Parancs elküldve. Visszajelzésre vár.");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  if (!draft) return null;
  const device = devices.find(item => item.entity_id === channel.entity_id);
  const on = device ? switchOn(powerWallValue(device, ["switch_state", "state"])) : null;
  const online = device?.status === "online";
  const unsavedSocket = draft.entity_id !== channel.entity_id;
  const invalidTime = draft.weekly_schedule.some(row => !row.start || !row.end || row.start === row.end);
  const noDays = draft.enabled && !draft.weekly_schedule.some(row => row.enabled);
  const manualUntil = channel.manual_until ? new Intl.DateTimeFormat("hu-HU", { timeZone: "Europe/Budapest", weekday: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(channel.manual_until)) : null;
  return <section className="play-channel" aria-label={channel.name}>
    <div className="play-channel-heading"><h3>{channel.name}</h3>
      <span className={`play-power-status ${online && on === true ? "is-on" : ""}`}><Power size={14} />
        {!channel.entity_id ? "Nincs konnektor" : !online ? "Nincs friss adat" : on === true ? "Bekapcsolva" : on === false ? "Kikapcsolva" : "Állapot ismeretlen"}</span></div>
    <form onSubmit={save} className="play-schedule" aria-label={`${channel.name} időzítő`}>
      <label className="play-socket"><span><Plug size={16} /> Vezérlő konnektor</span>
        <select aria-label="Vezérlő konnektor" value={draft.entity_id ?? ""} disabled={busy} onChange={e => change("entity_id", e.target.value ? Number(e.target.value) : null)}>
          <option value="">Később választok</option>
          {devices.map(item => {
            const other = item.assigned_slot && item.assigned_slot !== channel.slot;
            const reason = other ? "A másik füzér használja" : item.unavailable_reason;
            return <option key={item.entity_id} value={item.entity_id} disabled={Boolean(reason)}>
              {item.display_name || item.entity_name}{reason ? ` · ${reason}` : ""}
            </option>;
          })}
        </select>
      </label>
      <div className="play-manual" role="group" aria-label="Kézi kapcsolás">
        <span>Kézi kapcsolás</span>
        <div>{[true, false].map(value => <button key={String(value)} type="button" disabled={busy || !channel.entity_id || !online || unsavedSocket} onClick={() => manual(value)}>
          <Power size={14} />{value ? "Bekapcsolás" : "Kikapcsolás"}</button>)}</div>
        <p className="play-help">{unsavedSocket ? "Előbb mentsd el a konnektorválasztást." : channel.manual_active ?
          `Kézi ${channel.manual_value ? "bekapcsolás" : "kikapcsolás"}${manualUntil ? ` · ${manualUntil}-ig, a következő ütemezett váltásig.` : "."}` :
          "Aktív időzítésnél a következő ütemezett váltásig érvényes."}</p>
      </div>
      <div className="play-schedule-heading"><CalendarDays size={18} /><strong>Heti időzítés</strong></div>
      <div className="play-week-table" role="table" aria-label="Napi időpontok">
        <div className="play-week-row play-week-head" role="row"><span role="columnheader">Nap</span><span role="columnheader">Bekapcsolás</span><span role="columnheader">Kikapcsolás</span></div>
        {draft.weekly_schedule.map(row => <div className={`play-week-row ${row.enabled ? "" : "is-disabled"}`} role="row" key={row.day}>
          <label role="cell" className="play-day-name"><input type="checkbox" aria-label={`${DAYS[row.day]} engedélyezése`} checked={row.enabled} disabled={busy} onChange={e => changeDay(row.day, "enabled", e.target.checked)} /><span>{DAYS[row.day]}</span></label>
          <div role="cell"><input type="time" required aria-label={`${DAYS[row.day]} bekapcsolás`} value={row.start} disabled={busy} onChange={e => changeDay(row.day, "start", e.target.value)} /></div>
          <div role="cell"><input type="time" required aria-label={`${DAYS[row.day]} kikapcsolás`} value={row.end} disabled={busy} onChange={e => changeDay(row.day, "end", e.target.value)} /></div>
        </div>)}
      </div>
      <label className="play-enable"><input type="checkbox" checked={draft.enabled} disabled={busy || !draft.entity_id} onChange={e => change("enabled", e.target.checked)} /><span>Időzítés engedélyezése</span></label>
      <p className="play-help">Budapesti helyi idő. Ha a kikapcsolás korábbi időpont, a következő napra esik. Az időzítés mentése megszünteti a kézi felülbírálást.</p>
      {unsavedSocket && channel.entity_id && <p className="play-help">Mentéskor a régi konnektor időzítése megszűnik.</p>}
      {noDays && <p className="play-error" role="alert">Engedélyezz legalább egy napot.</p>}
      {invalidTime && <p className="play-error" role="alert">Minden sorban adj meg különböző be- és kikapcsolási időt.</p>}
      {error && <p className="play-error" role="alert">{error}</p>}
      <div className="play-save"><IconButton icon={Save} type="submit" disabled={busy || invalidTime || noDays}>{busy ? "Küldés…" : "Beállítások mentése"}</IconButton><span role="status">{message}</span></div>
    </form>
    <footer className="play-footer"><span className={`play-saved-state ${channel.enabled ? "is-enabled" : ""}`}>{channel.enabled ? "A heti időzítés aktív" : "Az időzítés ki van kapcsolva"}</span></footer>
  </section>;
}

export default function Play({ setToast = () => {} }) {
  const { data, setData, loading, error } = usePolledContext("/api/play", { intervalMs: 10000 });
  return <section className="play-page" aria-labelledby="play-title">
    <header className="play-heading"><span className="play-mark"><Sparkles size={26} /></span>
      <div><h1 id="play-title">Play</h1><p>Fogyasztás és időzített fények.</p></div></header>
    <article className="panel play-lights" aria-labelledby="christmas-title">
      <div className="play-light-string" aria-hidden="true">{[0, 1, 2, 3, 4, 5, 6].map(i => <i key={i} />)}</div>
      <div className="play-card-heading"><div><h2 id="christmas-title">Karácsony</h2><p>Két fényfüzér, külön időzítéssel.</p></div></div>
      {error && <p className="play-error" role="alert">{error}</p>}
      {!data ? <p role="status">{loading ? "Időzítők betöltése…" : "Az időzítők jelenleg nem érhetők el."}</p> :
        <div className="play-channel-grid">{data.channels.map(channel => <LightSchedule key={channel.slot} channel={channel} devices={data.devices} onSaved={setData} setToast={setToast} />)}</div>}
      <p className="play-group-help">Az időzítések a böngésző bezárása után is működnek.</p>
    </article>
    <BoilerConsumption />
  </section>;
}
