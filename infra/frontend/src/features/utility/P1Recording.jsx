import { useEffect, useRef, useState } from "react";
import { api } from "../../apiClient";

export function P1RecordingContent({ data, error = "", busy = false, onToggle }) {
  return <section className="utility-p1-recording" aria-labelledby="p1-recording-title">
    <h3 id="p1-recording-title">P1-adatok mentése</h3>
    <label className="utility-recording-switch">
      <input type="checkbox" role="switch" checked={data?.thinning_enabled === true}
        disabled={!data || busy} onChange={(event) => onToggle(event.target.checked)} />
      <span>Ritkított mentés · tesztszabályok</span>
    </label>
    {error && <p className="error-box" role="alert">{error}</p>}
    <p role="status">{!data ? "A mentési mód lekérdezése…" : busy ? "Mentési mód beállítása…"
      : !data.applied ? `Kért mód: ${data.thinning_enabled ? "ritkított" : "teljes"} mentés. Alkalmazás a következő élő P1-mintánál.`
      : data.thinning_enabled ? "Ritkított mentés aktív · tesztküszöbök és kötelező mentési pontok."
      : "Teljes mentés aktív · minden új élő P1-mintát eltárolunk."}</p>
    {data && !data.applied && data.applied_thinning_enabled != null && <p className="utility-help">Az utolsó mentett minta módja: {data.applied_thinning_enabled ? "ritkított" : "teljes"}.</p>}
    <p className="utility-help">Kikapcsolva minden mintát mentünk. Bekapcsolva a változást mezőnként az utoljára eltárolt értékhez hasonlítjuk.
      A negyedóraváltás előtti utolsó és az utána érkező első mintát, valamint a mérőállapot és az adatérvényesség változásait megőrizzük.</p>
    {data && <details className="utility-recording-rules"><summary>Tesztszabályok megtekintése</summary>
      <div className="table-wrap"><table><thead><tr><th>Adat</th><th>Változási küszöb</th><th>Kötelező mentés</th></tr></thead>
        <tbody>{data.rules.map((rule) => <tr key={rule.label}><td>{rule.label}</td>
          <td>{rule.threshold.replace(".", ",")}{rule.unit ? ` ${rule.unit}` : ""}</td>
          <td>{rule.seconds == null ? "Negyedóra végén" : rule.seconds === 300 ? "5 perc" : `${rule.seconds} mp`}</td></tr>)}</tbody></table></div>
      <p className="utility-help">Az időzített mentés az időkorlát után érkező első mintából történik. A további mezőknél minden észlelt változást megőrzünk. A korábbi adatokat nem töröljük.</p>
    </details>}
  </section>;
}

export default function P1Recording() {
  const [data, setData] = useState(null), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const sequence = useRef(0), saving = useRef(false), mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    let timer;
    async function refresh() {
      if (!saving.current) {
        const id = ++sequence.current;
        try {
          const payload = await api("/api/utility/p1/recording", { signal: controller.signal });
          if (!controller.signal.aborted && id === sequence.current) { setData(payload); setError(""); }
        } catch (err) {
          if (!controller.signal.aborted && id === sequence.current) setError("A P1 mentési módját most nem sikerült lekérdezni.");
        }
      }
      if (!controller.signal.aborted) timer = setTimeout(refresh, 10000);
    }
    refresh();
    return () => { mounted.current = false; controller.abort(); clearTimeout(timer); };
  }, []);
  async function toggle(enabled) {
    if (!data || saving.current) return;
    saving.current = true; setBusy(true); setError("");
    const id = ++sequence.current;
    try {
      const payload = await api("/api/utility/p1/recording", { method: "PUT", skipContextRefresh: true,
        body: JSON.stringify({ thinning_enabled: enabled, revision: data.revision }) });
      if (mounted.current && id === sequence.current) setData(payload);
    } catch (err) {
      if (mounted.current) setError(err.message || "A mentési mód beállítása nem sikerült.");
    } finally {
      saving.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  return <P1RecordingContent data={data} error={error} busy={busy} onToggle={toggle} />;
}
