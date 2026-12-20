import { useState } from "react";
import { usePolledContext } from "../../apiClient";

const NAMES = { all: "Minden eszköz", router: "Archer BE550", living: "Living_room", green: "Green room", p1: "HC P1", monitor: "Megfigyelés" };
const VALUES = { true: "igen", false: "nem", null: "nincs adat", unknown: "ismeretlen", not_listed: "nem szerepel a mesh-listában", authenticated: "kiolvasható", unreachable: "TCP nem elérhető", auth_error: "belépési hiba", read_error: "kiolvasási hiba", login_required: "hozzáférés szükséges", connected: "kapcsolódva", disconnected: "szétkapcsolva", wire: "vezetékes", wireless: "rádiós", fresh: "friss adat", stale: "30 másodpercnél régebbi adat", mqtt_offline: "MQTT-kapcsolat megszakadt", awaiting_live: "élő adatra vár", invalid_payload: "hibás adat", no_data: "nincs adat" };
const KINDS = { diagnostic_errors: "Diagnosztikai hibaszámlálók növekedése", reachable: "TCP-elérhetőség", failed_queries: "Sikertelen részlekérdezések", read_state: "Helyi kiolvasás", mesh_state: "Mesh-állapot", mesh_parent: "Mesh-szülő", mesh_connection: "Háttérkapcsolat típusa", ap: "P1 hozzáférési pont", client_visible: "P1 jelenléte a klienslistán", telemetry: "P1-adatküldés", restart: "P1 üzemideje visszaesett", started: "Megfigyelés elindult", gap: "Megfigyelési szünet" };
const time = v => v ? new Date(v).toLocaleString("hu-HU") : "–";
const val = v => v && typeof v === "object" && !Array.isArray(v) ? Object.entries(v).map(([k, n]) => `${k}: +${n}`).join(", ") : Array.isArray(v) ? v.length ? v.join(", ") : "nincs" : Object.hasOwn(VALUES, String(v)) ? VALUES[String(v)] : NAMES[v] || String(v ?? "–");
const numeric = (v, unit = "") => typeof v === "number" ? `${v}${unit}` : "Nem közölt";

function Trend({ title, samples, select, unit, color, gapSeconds }) {
  const points = samples.map(s => ({ at: Date.parse(s.at), value: select(s) }));
  const known = points.filter(p => typeof p.value === "number");
  if (!known.length) return <div className="network-trend"><h4>{title}</h4><p className="network-muted">Még nincs ábrázolható minta.</p></div>;
  const min = Math.min(...known.map(p => p.value)), max = Math.max(...known.map(p => p.value));
  const first = points[0].at, last = points.at(-1).at;
  const x = at => 14 + (at - first) / Math.max(60000, last - first) * 392;
  const y = value => 84 - (value - (min - 2)) / Math.max(4, max - min + 4) * 66;
  const paths = []; let path = [], previous = null;
  for (const p of points) {
    if (typeof p.value !== "number" || (previous && p.at - previous.at > gapSeconds * 1000)) {
      if (path.length) paths.push(path); path = [];
    }
    if (typeof p.value === "number") path.push([x(p.at), y(p.value)]);
    previous = p;
  }
  if (path.length) paths.push(path);
  return <div className="network-trend"><h4>{title} <span>{numeric(known.at(-1).value, unit)}</span></h4>
    <svg viewBox="0 0 420 104" role="img" aria-label={`${title}, minimum ${min}${unit}, maximum ${max}${unit}`}>
      <path d="M14 87H406" stroke="var(--line)" />
      {paths.map((part, i) => part.length > 1 ? <polyline key={i} points={part.map(p => p.join(",")).join(" ")} fill="none" stroke={color} strokeWidth="2" /> : <circle key={i} cx={part[0][0]} cy={part[0][1]} r="3" fill={color} />)}
    </svg><div className="network-trend-caption"><span>{time(first)}</span><span>{min}…{max}{unit}</span><span>{time(last)}</span></div>
  </div>;
}

export default function NetworkHistory() {
  const [hours, setHours] = useState(24), [target, setTarget] = useState("all"), [before, setBefore] = useState(null);
  const url = `/api/debug/network/history?hours=${hours}&target=${target}${before ? `&before=${before}` : ""}`;
  const { data, error, loading } = usePolledContext(url, { intervalMs: 10000 });
  const latest = data?.latest, p1 = latest?.p1, samples = data?.samples || [];
  const mesh = id => latest?.mesh?.find(m => m.id === id);
  const greenSignal = s => s.mesh?.find(m => m.id === "green")?.signal_2g;
  const meshCurrent = s => s.mesh_observed_at && Date.parse(s.at) - Date.parse(s.mesh_observed_at) < 90000;
  const outages = (data?.events || []).filter(e => (e.kind === "reachable" && e.new === false) || (e.kind === "telemetry" && ["stale", "mqtt_offline"].includes(e.new))).length;
  return <section className="panel network-history" aria-labelledby="network-history-title">
    <div className="network-heading"><div><h3 id="network-history-title">Hálózati megfigyelés és eseményidővonal</h3>
      <p>{data?.recording ? "Háttérgyűjtés aktív" : "A háttérgyűjtés indul vagy nem elérhető"} · utolsó megfigyelés: {time(latest?.at)}</p></div>
      <div className="network-history-filters"><label>Időszak<select aria-label="Hálózati időszak" value={hours} onChange={e => { setHours(Number(e.target.value)); setBefore(null); }}>
        <option value={1}>1 óra</option><option value={24}>24 óra</option><option value={168}>7 nap</option><option value={336}>14 nap</option><option value={720}>30 nap · események</option>
      </select></label><label>Események eszköze<select aria-label="Hálózati eszköz" value={target} onChange={e => { setTarget(e.target.value); setBefore(null); }}>
        {Object.entries(NAMES).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select></label></div></div>
    {(error || data?.error) && <p role="alert" className="network-error">{error || data.error}</p>}
    <p className="network-muted">Folyamatos megfigyelés a lap bezárása után is. Mesh: 30 mp, HC P1: 5 mp; mentett minta: percenként. Minták: 14 nap, események: 30 nap (legfeljebb 20 000). A rövidebb kimaradások két mérés közé eshetnek. A megfigyelés előtti időszakról nincs előzmény.</p>
    {latest?.mesh_observed_at && Date.now() - Date.parse(latest.mesh_observed_at) > 90000 && <p className="network-error" role="status">A hálózati állapot több mint 90 másodperce nem frissült; a kártyák az utolsó ismert mérést mutatják.</p>}
    <div className="network-overview">
      {['router', 'living', 'green'].map(id => {
        const d = latest?.devices?.find(item => item.id === id), m = mesh(id);
        return <article key={id}><h4>{NAMES[id]}</h4><strong>{d?.reachable === true ? "TCP elérhető" : d?.reachable === false ? "TCP nem elérhető" : "Mérésre vár"}</strong>
          <span>{d ? val(d.read_state) : "–"} · {numeric(d?.latency_ms, " ms")}</span>
          {m && <><span>Szülő: {val(m.parent)} · {val(m.connection)}</span><span>Mesh: {val(m.state)}</span>
            {m.connection === "wireless" && <span>2,4 GHz: {numeric(m.signal_2g, " dBm")} · 5 GHz: {numeric(m.signal_5g, " dBm")}</span>}</>}
          {id === "router" && <span>CPU: {numeric(d?.cpu_percent, "%")} · memória: {numeric(d?.memory_percent, "%")}</span>}
          <span>Kliensek: {numeric(d?.clients)}</span></article>;
      })}
      <article><h4>HC P1</h4><strong>{p1 ? val(p1.state) : "Mérésre vár"}</strong><span>Hozzáférési pont: {p1?.ap || "Nem közölt"}</span>
        <span>Adat kora: {numeric(p1?.age_s, " mp")}</span><span>Saját Wi-Fi-jel: {numeric(p1?.device_signal_dbm, " dBm")}</span>
        <span>AP által mért jel: {numeric(p1?.ap_signal_dbm, " dBm")}</span></article>
    </div>
    {latest?.mesh_observed_at && <p className="network-muted">A hálózati állapotmérés ideje: {time(latest.mesh_observed_at)}. A P1 állapotát ettől függetlenül figyeljük; a saját diagnosztikáját 120 mp után elavultnak tekintjük.</p>}
    <div className="network-trends">
      <Trend gapSeconds={Math.max(150, (data?.trend_step_seconds || 60) * 2.5)} title="HC P1 · saját Wi-Fi-jel" samples={samples} select={s => s.p1?.device_signal_dbm} unit=" dBm" color="#e9ad4f" />
      <Trend gapSeconds={Math.max(150, (data?.trend_step_seconds || 60) * 2.5)} title="Green room · háttérkapcsolat 2,4 GHz" samples={samples} select={s => meshCurrent(s) ? greenSignal(s) : null} unit=" dBm" color="#54c7ae" />
      <Trend gapSeconds={Math.max(150, (data?.trend_step_seconds || 60) * 2.5)} title="Living_room · TCP-válaszidő" samples={samples} select={s => meshCurrent(s) ? s.devices?.find(d => d.id === "living")?.latency_ms : null} unit=" ms" color="#8ca9ee" />
    </div>
    <p className="network-muted">A grafikonok a rendelkezésre álló időszakot mutatják, hosszabb időszaknál ritkítva. A minták közötti hosszabb szüneteket megszakítással jelöljük. A különböző eszközök kiolvasása néhány másodperccel eltérhet. TCP-hiba, belépési hiba és mesh-szakadás külön esemény.</p>
    <div className="network-event-heading"><h4>Események · {data?.events?.length || 0} ezen az oldalon</h4><span className="network-muted">Ebből TCP- vagy P1-adatkimaradás kezdete: {outages}</span></div>
    <ol className="network-events">{(data?.events || []).map(e => <li key={e.id} className={e.kind === "telemetry" && e.new === "stale" || e.kind === "reachable" && e.new === false ? "is-warning" : ""}>
      <time dateTime={e.at}>{time(e.at)}</time><div><strong>{NAMES[e.target]} · {KINDS[e.kind] || e.kind}</strong>
        <span>{e.kind === "started" ? "Új megfigyelési szakasz; az előző leállás alatti állapot ismeretlen." : e.kind === "gap" ? `${e.new} mp megfigyelési szünet; az ezalatti állapot ismeretlen.` : e.kind === "diagnostic_errors" ? `${val(e.new)}; a növekedés észlelésének ideje.` : e.kind === "restart" ? `${e.old} → ${e.new} mp; újraindulásra utal.` : `${val(e.old)} → ${val(e.new)}`}</span></div>
    </li>)}</ol>
    {!data?.events?.length && <p className="network-muted">{loading ? "Események betöltése…" : "Ebben az időszakban és szűrésben nincs rögzített esemény."}</p>}
    <div className="network-buttons">{before && <button type="button" className="secondary" onClick={() => setBefore(null)}>Legfrissebb események</button>}
      {data?.next_before && <button type="button" className="secondary" disabled={loading} onClick={() => setBefore(data.next_before)}>Régebbi események</button>}</div>
  </section>;
}
