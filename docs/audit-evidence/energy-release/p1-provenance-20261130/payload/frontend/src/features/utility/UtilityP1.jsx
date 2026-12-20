import { useEffect, useRef, useState } from "react";
import { ChevronDown, RefreshCw, Zap } from "lucide-react";
import { api } from "../../apiClient";
import { Card, IconButton, Table } from "../../uiPrimitives";
import P1Recording from "./P1Recording";
import P1Source from "./P1Source";
import P1LiveChart from "./P1LiveChart";
import P1PhaseStats from "./P1PhaseStats";
import ElectricitySaldo from "./ElectricitySaldo";
import { appendLiveSample, mergeLiveHistory, readLiveHistory } from "./p1LiveModel.mjs";

export function p1Value(row) {
  if (!row || row.status === "missing") return "Nincs adat";
  if (row.status !== "received") return "Hibás érték";
  if (row.value == null) return "Nincs adat";
  if (row.value_type === "boolean") return row.value === "true" ? "Igen" : row.value === "false" ? "Nem" : "Hibás érték";
  // Phase current has the same display for Reader and ADA, without rounding
  // genuine fractions. Other fields retain their original reported precision.
  let text = String(row.value);
  if (/^[+-]?\d+(?:\.\d+)?$/.test(text)) {
    if (/^current_phase_l[123]$/.test(row.key || "")) {
      text = text.replace(/^([+-]?)0+(?=\d)/, "$1")
        .replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "").replace(/^\+/, "");
      if (text === "-0") text = "0";
    }
    text = text.replace(".", ",");
  }
  return `${text}${row.unit ? ` ${row.unit}` : ""}`;
}

function localTime(value) {
  const date = value ? new Date(value) : null;
  return date && Number.isFinite(date.getTime())
    ? date.toLocaleString("hu-HU", { timeZone: "Europe/Budapest" }) : "Még nem érkezett adat";
}

export function UtilityP1Content({ data, error = "", loading = false, onRefresh, now = Date.now(), children, meterTiles, liveChart, saldoPanel, sourceControl }) {
  const rows = data?.rows || [];
  const received = rows.filter((row) => row.status !== "missing");
  const stamp = Date.parse(data?.received_at || "");
  const old = rows.length > 0 && (Boolean(error) || ["unavailable", "stale", "retained"].includes(data?.status) ||
    !Number.isFinite(stamp) || now - stamp > 40000);
  const status = error || data?.error || (data?.status === "unconfigured" ? "A P1 mérő csatlakoztatására várunk."
    : data?.status === "invalid_config" ? "A P1 mérő kapcsolati beállítását ellenőrizni kell."
    : data?.status === "retained" ? "Tárolt MQTT-üzenet · élő mérési adatra várunk."
    : data?.status === "waiting" ? "MQTT csatlakoztatva · P1-adatra várunk."
    : data?.status === "unavailable" && !rows.length ? "A P1 MQTT-kapcsolat létrejöttére várunk."
    : old ? "Legutóbb kapott értékek · az adatkapcsolat nem friss."
    : rows.length ? "Kapott mérési értékek" : loading ? "P1-adatok betöltése…" : "Még nem érkezett P1-mérés.");
  const groups = [...new Set(received.map((row) => row.group))];
  return <>
    {sourceControl}
    <section className="tile-grid stats-tiles utility-meter-grid" aria-label="Óraállások és fázisadatok">
      <Card title="Fázisok" icon={Zap} className={`utility-phases ${old ? "utility-p1-old" : ""}`}
        tone={old ? "warn" : ""} aria-label="Fázisok"
        aria-describedby={old ? "utility-phase-status" : undefined} hideMeta={!old}
        meta={old ? <span id="utility-phase-status" role="status">Nem friss</span> : null}>
        <dl className="utility-phase-values" aria-label="Fázisfeszültségek és fázisáramok">
          {[1, 2, 3].map((phase) => <div key={phase}>
            <dt>L{phase}</dt>
            {[["Feszültség", "voltage"], ["Áram", "current"]].map(([label, key]) => <dd key={key} aria-label={`L${phase} ${label.toLocaleLowerCase("hu")}`}>
              <strong data-phase={phase} data-metric={key}>{p1Value(rows.find((item) => item.key === `${key}_phase_l${phase}`))}</strong>
            </dd>)}
          </div>)}
        </dl>
      </Card>
      {meterTiles}
    </section>
    {saldoPanel}
    {liveChart}
    {children}
    <details className={`panel utility-p1 ${old ? "utility-p1-old" : ""}`} aria-labelledby="utility-p1-title">
    <summary className="panel-head utility-p1-summary"><div><h2 id="utility-p1-title">Villanyóra · P1-adatok</h2><p className="utility-help">Sanxing SX631/S34U18 · {data?.source_label || "P1 olvasó"}</p></div>
      <ChevronDown className="utility-p1-chevron" size={20} aria-hidden="true" /></summary>
    <div className="utility-p1-details">
    <div className="utility-actions utility-p1-actions"><IconButton type="button" icon={RefreshCw} disabled={loading} onClick={onRefresh}>P1 frissítése</IconButton></div>
    <p className="utility-p1-status" role="status">{status}</p>
    {data?.provenance?.origin === "simulated" && <p className="utility-help" role="status">Szimulált P1-adatok láthatók; a mentett energia- és terhelési összesítésekből kimaradnak.</p>}
    {data?.provenance && data.provenance.origin === "unknown" && <p className="utility-help" role="status">A P1-adatok eredete ismeretlen; nem tekinthetők igazolt eredetű mérésnek.</p>}
    {data?.provenance && data.provenance.authentication !== "authenticated" && <p className="utility-help" role="status">A P1-adatküldő azonossága nem igazolt.</p>}
    <p className="utility-help">Utolsó {data?.transport === "mqtt" ? "MQTT-üzenet" : "adatfogadás"}: {localTime(data?.received_at)}.
      {rows.length > 0 && " A mérő saját ideje az alábbi adatok között látható; az üzenet fogadási ideje önmagában nem igazolja az új mérést."}</p>
    <P1Recording />
    {groups.map((group) => <section key={group} className="utility-p1-group"><h3>{group}</h3>
      {group === "ADA negyedórás adatok" && <p className="utility-help">Az ADA által számított értékek az aktuális negyedórából; az előrevetítés becslés.
        {rows.some((row) => row.key === "quarter_hour.valid" && row.value === "false" && row.status === "received") &&
          " A gateway ezt a negyedórát érvénytelennek jelöli."}</p>}
      {group === "Kiolvasott korlátok" && <p className="utility-help">A mérő által közölt beállítások; a szerződött csatlakozási teljesítménnyel még nem vetettük össze.</p>}
      <Table rows={received.filter((row) => row.group === group)} columns={[
        { key: "label", label: "Adat", render: (row) => <>{row.label}<small className="utility-cell-note">{row.key}</small></> },
        { key: "value", label: "Kapott érték", render: p1Value },
        { key: "obis", label: "OBIS", render: (row) => row.obis || "—" },
      ]} />
    </section>)}
    </div>
  </details>
  </>;
}

export default function UtilityP1({ children, meterTiles }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [now, setNow] = useState(Date.now);
  const [samples, setSamples] = useState([]);
  const cursor = useRef(null);
  useEffect(() => {
    let timer, request = null, disposed = false;
    function suspend() {
      clearTimeout(timer);
      const previous = request;
      request = null;
      previous?.abort();
    }
    async function refresh() {
      if (disposed || request || document.visibilityState !== "visible") return;
      clearTimeout(timer);
      const controller = new AbortController();
      request = controller;
      const current = () => !disposed && request === controller && !controller.signal.aborted;
      setLoading(true);
      try {
        const query = cursor.current ? `?after=${cursor.current.after}&epoch=${encodeURIComponent(cursor.current.epoch)}` : "";
        const payload = await api(`/api/utility/p1${query}`, { signal: controller.signal });
        if (current()) {
          const receivedNow = Date.now();
          if (payload.live_history != null) {
            const update = readLiveHistory(payload.live_history, receivedNow);
            setSamples(previous => mergeLiveHistory(previous, update, receivedNow));
            cursor.current = { after: update.after, epoch: update.epoch };
          } else {
            // Compatibility while the frontend/backend release is being switched.
            cursor.current = null;
            setSamples(previous => appendLiveSample(previous, payload, receivedNow));
          }
          setData(payload); setError("");
        }
      } catch (err) {
        if (current()) setError("A P1-adatok most nem érhetők el.");
      } finally {
        if (current()) {
          request = null;
          setLoading(false);
          setNow(Date.now());
          timer = setTimeout(refresh, 10000);
        }
      }
    }
    refresh();
    const resume = () => { if (document.visibilityState === "visible") refresh(); };
    const visibility = () => document.visibilityState === "visible" ? resume() : suspend();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("focus", resume);
    window.addEventListener("pageshow", resume);
    window.addEventListener("pagehide", suspend);
    return () => {
      disposed = true;
      suspend();
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("focus", resume);
      window.removeEventListener("pageshow", resume);
      window.removeEventListener("pagehide", suspend);
    };
  }, [revision]);
  const refresh = () => setRevision(value => value + 1);
  const sourceChanged = () => {
    cursor.current = null;
    setSamples([]); setData(null); setError("");
    refresh();
  };
  return <UtilityP1Content data={data} error={error} loading={loading} now={now} meterTiles={meterTiles} onRefresh={refresh} saldoPanel={<ElectricitySaldo />}
    sourceControl={<P1Source onChanged={sourceChanged} />}
    liveChart={<><P1LiveChart samples={samples} data={data} error={error} loading={loading} now={now} onRefresh={refresh} /><P1PhaseStats /></>}>{children}</UtilityP1Content>;
}
