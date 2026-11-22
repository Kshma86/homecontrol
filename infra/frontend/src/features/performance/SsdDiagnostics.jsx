import { Database, HardDrive, ShieldCheck, Thermometer } from "lucide-react";
import { StatBarChart, TimeLineChart } from "../../chartPrimitives";
import { Card, Table } from "../../uiPrimitives";
import { byteText, dateText, numberText, unitValue } from "../../formatters";
import { ssdView } from "./ssdState";

export default function SsdDiagnostics({ data }) {
  const view = ssdView(data);
  return <section aria-label="SSD diagnosztika">
    <div className="panel-head">
      <h2 className="panel-title"><HardDrive size={18} /> SSD diagnosztika</h2>
      <span>{data?.device?.model || "SSD"} · {byteText(data?.device?.capacity_bytes)} · {data?.generated_at ? `Mérés: ${dateText(data.generated_at)}` : "A mérési előzmények az indulástól épülnek"}</span>
    </div>
    <section className="tile-grid performance-tiles">
      <Card title="SSD hőmérséklet" value={unitValue(view.temperature, "°C", 1)} icon={Thermometer}
        meta={view.fresh ? "Ötpercenkénti mérés" : "Nincs friss mérés"} tone={view.temperature >= 60 ? "warn" : ""} />
      <Card title="SMART állapot" value={view.health} icon={ShieldCheck} tone={view.tone}
        meta={view.fresh && data?.smart?.query_error ? "A SMART-lekérdezés nem teljes" : "Az elérhető egészség- és hibajelzők alapján"} />
      <Card title="HC tárhely" value={unitValue(view.hcUsage, "%", 1)} icon={Database}
        meta="A HC adatpartíciója" tone={view.hcUsage >= 90 ? "bad" : view.hcUsage >= 80 ? "warn" : ""} />
      <Card title="Mai SSD-írás" value={byteText(view.todayBytes)} icon={HardDrive}
        meta={view.todayBytes === null ? "Még nincs mérési különbség" : data?.writes_today?.partial ? "Résznap: csak a megfigyelt időszak" : "Teljes SSD · Europe/Budapest"} />
    </section>
    <section className="grid two">
      <article className="panel chart-panel">
        <div className="panel-head"><h3>SSD hőmérséklet · 24 óra</h3><span>°C</span></div>
        <TimeLineChart rows={view.history} valueKey="temperature_c" unit="°C" digits={1} color="red" />
      </article>
      <article className="panel chart-panel">
        <div className="panel-head"><h3>Napi SSD-írás · 30 nap</h3><span>A hiányzó napok nem nulla írást jelentenek</span></div>
        <StatBarChart rows={view.daily.slice().reverse()} valueKey="written_gib" unit="GiB" digits={2} color="blue" preserveMissing
          renderTooltip={(row) => <span>{row.title}</span>} />
        <p className="muted">A teljes SSD-re küldött írás, nem a belső NAND-írás. Az újraindulás körüli ismeretlen szakasz kimarad; a résznapokat és éjfél körüli becsléseket a részletek jelzik.</p>
      </article>
      <article className="panel chart-panel">
        <div className="panel-head"><h3>HC tárhelyhasználat · 24 óra</h3><span>/srv/docker/homecontrol</span></div>
        <TimeLineChart rows={view.history} valueKey="hc_used_percent" unit="%" digits={1} color="blue" yMin={0} yMax={100} />
      </article>
      <article className="panel chart-panel">
        <div className="panel-head"><h3>Rendszerpartíció · 24 óra</h3><span>/</span></div>
        <TimeLineChart rows={view.history} valueKey="root_used_percent" unit="%" digits={1} color="green" yMin={0} yMax={100} />
      </article>
      <article className="panel chart-panel">
        <div className="panel-head"><h3>SMART hibanapló · 24 óra</h3><span>ATA-bejegyzések száma</span></div>
        <TimeLineChart rows={view.history} valueKey="ata_error_log_entries" unit="db" digits={0} color="red" yMin={0} />
      </article>
      <article className="panel">
        <div className="panel-head"><h3>SMART-hibák és tárhely</h3><span>{view.fresh ? "Friss minta" : "Nincs friss mérés"}</span></div>
        <Table rows={view.errors} columns={[
          { key: "label", label: "Hibajelző" },
          { key: "value", label: "Számláló", render: (row) => numberText(row.value, 0) },
        ]} />
        <Table rows={view.filesystems} columns={[
          { key: "path", label: "Partíció" },
          { key: "total_bytes", label: "Méret", render: (row) => byteText(row.total_bytes) },
          { key: "available_bytes", label: "Elérhető", render: (row) => byteText(row.available_bytes) },
          { key: "used_percent", label: "Foglalt", render: (row) => unitValue(row.used_percent, "%", 1) },
        ]} />
      </article>
    </section>
  </section>;
}
