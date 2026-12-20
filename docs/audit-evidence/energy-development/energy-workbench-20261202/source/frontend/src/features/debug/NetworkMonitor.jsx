import { useState } from "react";
import { Network, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import { api, usePolledContext } from "../../apiClient";
import { IconButton } from "../../uiPrimitives";
import "./networkMonitor.css";
import NetworkHistory from "./NetworkHistory";

const NAMES = { system_log: "Rendszernapló", capabilities: "Nyilvános képességlista", firmware: "Modell és firmware", status: "Állapot és kliensek",
  ipv4: "IPv4 / LAN / WAN / DNS", ipv6: "IPv6", mesh_nodes: "Mesh eszközök és kapcsolatok", mesh_clients: "Kliensek hozzáférési pontonként",
  ports: "Hálózati portok", dhcp_leases: "DHCP bérletek", extender_leases: "Szatellit DHCP bérletek", backhaul: "Szatellit rádiós kapcsolat" };
const STATES = { partial_error: "Részleges adatok", ok: "Kiolvasva", unsupported: "Az olvasó nem támogatja", error: "Sikertelen lekérdezés", login_required: "Belépés szükséges",
  authenticated: "Belépve", auth_error: "Belépési hiba", read_error: "Az állapot nem olvasható", unreachable: "HTTP nem elérhető", configuration_changed: "Hozzáférés megváltozott" };
const display = value => value === null || value === undefined ? "Nem közölt" : typeof value === "boolean" ? value ? "Igen" : "Nem" : String(value);
const date = value => value ? new Date(value).toLocaleString("hu-HU") : "Még nincs mérés";

function DataView({ data }) {
  if (data === null || typeof data !== "object") return <span>{display(data)}</span>;
  const entries = Array.isArray(data) ? data.map((v, i) => [String(i + 1), v]) : Object.entries(data);
  if (!entries.length) return <p className="network-muted">Üres lista vagy objektum.</p>;
  return <div className="network-data">{entries.map(([key, value]) => value !== null && typeof value === "object" ?
    <details key={key}><summary>{key} <small>({Array.isArray(value) ? `${value.length} elem` : `${Object.keys(value).length} mező`})</small></summary><DataView data={value} /></details> :
    <div className="network-field" key={key}><span>{key}</span><strong>{display(value)}</strong></div>)}</div>;
}

function DeviceCard({ target, device, collecting, refresh }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  async function credentials(event, remove = false) {
    event?.preventDefault(); if (busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await api(`/api/debug/network/credentials/${target.id}`, { method: remove ? "DELETE" : "POST",
        ...(remove ? {} : { body: JSON.stringify({ password }) }) });
      setPassword(""); setMessage(remove ? "Helyi hozzáférés törölve." : "Hozzáférés mentve. Az adatlekérés elindul.");
      await refresh();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  async function retry() {
    if (busy) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await api(`/api/debug/network/retry/${target.id}`, { method: "POST", body: "{}" });
      setMessage("Belépés újrapróbálása elindult."); await refresh();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return <article className="panel network-device" aria-label={target.name}>
    <header><div><h3>{target.name}</h3><a href={`http://${target.ip}/`} target="_blank" rel="noreferrer">{target.ip}</a><small>{target.mac}</small></div>
      <span className={`network-state ${device?.state === "authenticated" ? "is-ok" : ""}`}>{device ? STATES[device.state] || device.state : collecting ? "Felderítés…" : "Nincs mérés"}</span></header>
    {device && <><div className="network-probes">{Object.entries(device.tcp).map(([port, probe]) => <span key={port}>TCP {port}: {probe.reachable ? `elérhető · ${probe.latency_ms} ms` : "nem elérhető"}</span>)}</div>
      <p className="network-muted">Mérési idő: {date(device.observed_at)}</p>
      {device.protocol && <details><summary>Azonosított helyi protokoll</summary><DataView data={device.protocol} /></details>}
      {device.error && <p className="network-error">{device.error}</p>}</>}
    {target.credentials_configured && ["auth_error", "read_error"].includes(device?.state) && <div className="network-buttons"><button type="button" className="secondary" disabled={busy || collecting} onClick={retry}>Belépés újrapróbálása</button></div>}
    <details className="network-credentials"><summary><ShieldCheck size={14} /> Helyi hozzáférés · {target.credentials_configured ? "beállítva" : "nincs megadva"}</summary>
      <form onSubmit={credentials} autoComplete="off">
        <label>Helyi adminjelszó<input aria-label="Helyi adminjelszó" type="password" autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)} maxLength={512} required disabled={busy} /></label>
        <p className="network-muted">A készülék helyi belépési jelszava, nem a Wi-Fi jelszó és nem a TP-Link felhőfióké. A HC védett helyi fájlban tárolja; nem jeleníti meg és nem küldi vissza.</p>
        <div className="network-buttons"><button type="submit" disabled={busy || !password}>Mentés és kiolvasás</button>
          {target.credentials_configured && <button type="button" disabled={busy} className="secondary" onClick={() => credentials(null, true)}><Trash2 size={14} /> Hozzáférés törlése</button>}</div>
      </form>
    </details>
    {message && <p role="status" className="network-muted">{message}</p>}
    {error && <p role="alert" className="network-error">{error}</p>}
    <div className="network-queries">{device?.queries.map(query => <details key={query.id} open={query.state === "ok" && query.id === "firmware"}>
      <summary><span>{NAMES[query.id] || query.id}</span><small className={query.state === "ok" ? "network-ok" : ""}>{STATES[query.state] || query.state}</small></summary>
      {query.error && <p className="network-error">{query.error}</p>}
      {Object.hasOwn(query, "data") && <DataView data={query.data} />}
    </details>)}</div>
    {device?.raw_reads.length > 0 && <details><summary>Nyers olvasási válaszok · {device.raw_reads.length}</summary>
      <p className="network-muted">Védett mezők kitakarva. A mezőnevek a gyári API-ból származnak.</p>
      <pre className="network-json">{JSON.stringify(device.raw_reads, null, 2)}</pre></details>}
  </article>;
}

export default function NetworkMonitor() {
  const { data, error, refresh, loading } = usePolledContext("/api/debug/network", { intervalMs: 5000 });
  return <section className="network-monitor" aria-labelledby="network-title">
    <header className="network-heading"><div><h2 id="network-title"><Network size={22} /> Hálózat · TP-Link mesh</h2>
      <p>BE550 + két RE315 · helyi diagnosztikai felderítés</p></div>
      <IconButton icon={RefreshCw} className="secondary" disabled={loading} onClick={() => refresh()}>Állapot frissítése</IconButton></header>
    <p className="network-muted">{data?.collecting ? "Kiolvasás folyamatban. " : ""}Utolsó teljes kör: {date(data?.observed_at)}. Az eszközöket a háttérben 30 másodpercenként kérdezzük le.</p>
    <p className="network-muted">A port elérhetősége, a belépés és a mesh-állapot külön információ. Egy sikertelen lekérdezés önmagában nem jelent mesh-kiesést. A hiányzó mezőket is megmutatjuk; a Wi-Fi- és munkamenetkulcsokat kitakarjuk.</p>
    {error && <p className="network-error" role="alert">{error}</p>}
    {data?.error && <p className="network-error" role="alert">{data.error}</p>}
    <NetworkHistory />
    <div className="network-device-grid">{data?.targets.map(target => <DeviceCard key={target.id} target={target} device={data.devices.find(device => device.id === target.id)} collecting={data.collecting} refresh={refresh} />)}</div>
    {data?.p1 && <details className="panel network-p1" open><summary>P1 olvasó · meglévő MQTT-állapot és diagnosztika</summary><DataView data={data.p1} /></details>}
  </section>;
}
