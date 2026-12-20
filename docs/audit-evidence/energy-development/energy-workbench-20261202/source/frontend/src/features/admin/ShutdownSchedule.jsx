import React, { useEffect, useState } from "react";
import { Clock, Power, RefreshCw } from "lucide-react";
import { api, usePolledContext } from "../../apiClient";

const endpoint = "/api/admin/shutdown";
const formatTime = value => value ? new Date(value).toLocaleString("hu-HU", { timeZone: "Europe/Budapest" }) : "–";

export default function ShutdownSchedule() {
  const { data, error, loading, refresh } = usePolledContext(endpoint, { intervalMs: 10000 });
  const [localAt, setLocalAt] = useState("");
  const [confirmation, setConfirmation] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [commandError, setCommandError] = useState("");
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => setConfirmation(null), [data?.schedule_id]);
  const available = data?.ok === true && !error && !loading && !busy;
  const remaining = data?.active ? Math.max(0, Math.ceil((new Date(data.scheduled_at).getTime() - now) / 60000)) : 0;

  async function send() {
    if (!available || !confirmation) return;
    setBusy(true); setMessage(""); setCommandError("");
    const cancel = confirmation.action === "cancel";
    try {
      await api(endpoint, { method: cancel ? "DELETE" : "POST", timeoutMs: 30000,
        body: JSON.stringify(cancel
          ? { schedule_id: confirmation.scheduleId, confirm: "CANCEL_HC_SHUTDOWN" }
          : { local_at: confirmation.localAt, confirm: "POWER_OFF_HC" }) });
      setMessage(cancel ? "Az időzített leállítást visszavontuk." : "A gép visszaigazolta az időzített leállítást.");
    } catch (failure) {
      setCommandError(`${failure.message} Ellenőrizd az alábbi friss állapotot; a kérés nem ismétlődik meg automatikusan.`);
    } finally {
      setConfirmation(null);
      await refresh();
      setBusy(false);
    }
  }

  return <section className="panel shutdown-schedule-panel" aria-label="HC időzített leállítás">
    <div className="panel-head">
      <h2><Power size={18} /> HC időzített leállítás</h2>
      <button type="button" onClick={() => refresh()} disabled={loading || busy}><RefreshCw size={15} /> Frissítés</button>
    </div>
    <p className="replace-note">A megadott időpontban a teljes HC gép szabályosan kikapcsol, a szolgáltatások és az adatbázis leállnak. Áramszünet előtt hagyj legalább 5–10 percet a leállásra.</p>
    {error && <p role="alert">A gép időzítése jelenleg nem ellenőrizhető: {error}</p>}
    <div aria-live="polite">
      {data && <p><strong>{error ? "Utoljára ismert állapot: " : ""}{data.active ? "Aktív időzítés" : "Nincs időzített leállítás."}</strong>
        {data.active && <> · {formatTime(data.scheduled_at)} (Europe/Budapest)
          {data.mode === "poweroff" ? " · teljes gép kikapcsolása" : ` · rendszerművelet: ${data.mode}`}</>}</p>}
      {message && <p role="status">{message}</p>}
      {commandError && <p role="alert">{commandError}</p>}
    </div>
    {data?.active ? <>
      <p><Clock size={15} /> {remaining > 0 ? `Hátralévő idő: körülbelül ${remaining} perc.` : "Az időpont elérkezett, a gép leállása folyamatban lehet."}</p>
      {data.can_cancel && !confirmation && <button type="button" disabled={!available}
        onClick={() => { setMessage(""); setCommandError(""); setConfirmation({ action: "cancel", scheduleId: data.schedule_id }); }}>Időzítés visszavonása</button>}
      {!data.can_cancel && <p>A más módon ütemezett rendszerműveletet a gépen lehet kezelni.</p>}
    </> : <form onSubmit={event => {
      event.preventDefault(); setMessage(""); setCommandError("");
      if (available && localAt) setConfirmation({ action: "schedule", localAt });
    }}>
      <div className="form-grid"><label>Leállítás dátuma és ideje (Europe/Budapest)
        <input type="datetime-local" required value={localAt} disabled={!available || Boolean(confirmation)}
          onChange={event => setLocalAt(event.target.value)} />
      </label></div>
      <p>Legalább 2 perccel későbbi, legfeljebb 30 nappal későbbi időpont adható meg.</p>
      {!confirmation && <button type="submit" disabled={!available || !localAt}><Clock size={15} /> Leállítás időzítése</button>}
    </form>}
    {confirmation && <fieldset className="safety-settings-group"><legend>Megerősítés</legend>
      <p>{confirmation.action === "cancel" ? "Visszavonod a megjelenített leállítást? A gép bekapcsolva marad."
        : `A teljes HC gép kikapcsoljon ekkor: ${confirmation.localAt.replace("T", " ")} (Europe/Budapest)?`}</p>
      {confirmation.action === "schedule" && <p>A HC ezután a gép újbóli bekapcsolásáig nem lesz elérhető.</p>}
      <div className="button-grid">
        <button type="button" className="danger" disabled={!available} onClick={send}>
          {busy ? "Küldés…" : confirmation.action === "cancel" ? "Igen, visszavonom" : "Igen, időzítem a gép kikapcsolását"}</button>
        <button type="button" disabled={busy} onClick={() => setConfirmation(null)}>Mégse</button>
      </div>
    </fieldset>}
    <p className="replace-note">Egyszeri időzítés: a böngésző bezárása és a HC szolgáltatás újraindítása után is érvényes. A teljes gép újraindítása törli. Az áram visszatérése utáni automatikus bekapcsolás a gép BIOS/UEFI beállításától függ.</p>
  </section>;
}
