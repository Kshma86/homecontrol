import { useEffect, useRef, useState } from "react";
import { api } from "../../apiClient";

export function P1SourceContent({ data, error = "", busy = false, onSelect }) {
  return <section className="panel utility-p1-source" aria-labelledby="p1-source-title">
    <h2 id="p1-source-title">P1-adatforrás · átmeneti választó</h2>
    <label htmlFor="p1-source">Villanyóra adatforrása </label>
    <select id="p1-source" value={data?.source_id || ""} disabled={!data || busy}
      onChange={event => onSelect(event.target.value)}>
      {!data && <option value="">Betöltés…</option>}
      {(data?.sources || []).map(source => <option key={source.id} value={source.id}>{source.label}</option>)}
    </select>
    <p role="status">{busy ? "Forrásváltás…" : data
      ? `Kiválasztva: ${data.sources.find(source => source.id === data.source_id)?.label || data.source_id}.`
      : "A P1-forrás lekérdezése…"}</p>
    <p className="utility-help">A kijelzés és az új mérések mentése a kiválasztott forrást használja.
      Ha az új olvasó nem elérhető, itt visszaválthatsz az ADA P1-re. Automatikus visszaváltás nincs.</p>
    {error && <p className="error-box" role="alert">{error}</p>}
  </section>;
}

export default function P1Source({ onChanged }) {
  const [data, setData] = useState(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const saving = useRef(false), sequence = useRef(0), mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    let timer;
    async function refresh() {
      if (!saving.current) {
        const id = ++sequence.current;
        try {
          const payload = await api("/api/utility/p1/source", { signal: controller.signal });
          if (!controller.signal.aborted && id === sequence.current) { setData(payload); setError(""); }
        } catch (err) {
          if (!controller.signal.aborted && id === sequence.current) setError("A P1-forrás nem kérdezhető le.");
        }
      }
      if (!controller.signal.aborted) timer = setTimeout(refresh, 10000);
    }
    refresh();
    return () => { mounted.current = false; controller.abort(); clearTimeout(timer); };
  }, []);
  async function select(source_id) {
    if (!data || saving.current || source_id === data.source_id) return;
    saving.current = true; setBusy(true); setError(""); ++sequence.current;
    try {
      const payload = await api("/api/utility/p1/source", { method: "PUT", skipContextRefresh: true,
        body: JSON.stringify({ source_id, revision: data.revision }) });
      if (mounted.current) { setData(payload); onChanged(); }
    } catch (err) {
      if (mounted.current) setError(err.message || "A forrásváltás nem sikerült. Frissítsd a beállítást.");
    } finally {
      saving.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  return <P1SourceContent data={data} error={error} busy={busy} onSelect={select} />;
}
