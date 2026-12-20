import { useEffect } from "react";
import { ArrowDownUp, RefreshCw } from "lucide-react";
import { usePolledContext } from "../../apiClient";
import { Card, IconButton } from "../../uiPrimitives";
import { quantity } from "./utilityModel.mjs";
import SaldoTrend from "./SaldoTrend";

const stamp = value => new Date(value).toLocaleString("hu-HU", { timeZone: "Europe/Budapest", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
const balance = item => item?.balance_kwh == null ? "Nincs adat" : `${item.estimated ? "≈ " : ""}${new Intl.NumberFormat("hu-HU", { maximumFractionDigits: 3, signDisplay: "always" }).format(item.balance_kwh)} kWh`;

export function ElectricitySaldoContent({ data, loading = false, error = "", onRefresh }) {
  const stale = data?.last_sample_at && Date.now() - Date.parse(data.last_sample_at) > 360000;
  const periods = data?.available ? [
    { key: "annual", title: "Elszámolási éves szaldó", meta: `${data.billing_start} → ${data.billing_end} · ${data.days_to_turnover} nap a fordulóig` },
    { key: "daily", title: data.daily.partial ? "Mai szaldó · mért rész" : "Mai szaldó", meta: data.daily.observed_start ? `${stamp(data.daily.observed_start)} – ${stamp(data.daily.observed_end)}` : "A mai nap P1-méréseiből" },
  ] : [];
  return <section className="panel utility-saldo" aria-labelledby="utility-saldo-title">
    <div className="panel-head"><div><h2 id="utility-saldo-title">Villamosenergia-szaldó</h2>
      <p className="utility-help">Visszatáplálás − vételezés · pozitív: visszatáplálási többlet, negatív: vételezési többlet</p>
    </div><IconButton icon={RefreshCw} disabled={loading} onClick={onRefresh}>Szaldó frissítése</IconButton></div>
    {error && <p className="energy-history-notice" role="status">A szaldó frissítése nem sikerült.{data ? " A legutóbb betöltött adatok láthatók." : ""}</p>}
    {!data ? <p className="chart-empty">{loading ? "Szaldó betöltése…" : "A szaldóadatok most nem érhetők el."}</p> : !data.available ? <p className="utility-help" role="status">{data.reason}</p> : <>
      {data.data_quality?.daily_samples?.unknown_origin_present && <p className="utility-help" role="status">A napi adatok között ismeretlen eredetű minták is vannak. A szaldó ezekre is támaszkodik; eredetük és hitelesítésük nem igazolt.</p>}
      {data.data_quality?.daily_samples?.unknown_measurement_time_samples > 0 && <p className="utility-help" role="status">Egyes napi minták fizikai mérésideje ismeretlen; az időzítés a fogadási időn alapul.</p>}
      {data.data_quality?.daily_samples?.excluded_samples > 0 && <p className="utility-help" role="status">Szimulált, becsült, visszajátszott vagy érvénytelen minták kimaradtak a szaldóból.</p>}
      {data.data_quality?.latest && data.data_quality.latest.authentication !== "authenticated" && <p className="utility-help" role="status">A P1-adatküldő személyazonossága nem igazolt. Az éves egyenleg forrásjelzése a lekérdezett mintákra és határértékekre vonatkozik.</p>}
      {data.data_quality?.daily_samples?.receipt_time_estimated_samples > 0 && <p className="utility-help" role="status">A mérő és a szerver órája eltér. A P1-részösszegek a fogadási idő alapján becsültek; ebből közös fizikai energiamérleg nem igazolható.</p>}
      <div className="tile-grid stats-tiles utility-saldo-grid">
        {periods.map(period => {
          const item = data[period.key];
          return <Card key={period.key} title={period.title} icon={ArrowDownUp} hideMeta className="utility-saldo-card">
            <strong data-saldo-balance={period.key} className={item.balance_kwh > 0 ? "utility-saldo-positive" : item.balance_kwh < 0 ? "utility-saldo-negative" : ""}>{balance(item)}</strong>
            <span>{period.meta}</span>
            {item.balance_kwh != null && <dl>
              <div><dt>Visszatáplálás · 2.8.0</dt><dd>{item.estimated ? "≈ " : ""}{quantity(item.export_kwh, "kWh")}</dd></div>
              <div><dt>Vételezés · 1.8.0</dt><dd>{item.estimated ? "≈ " : ""}{quantity(item.import_kwh, "kWh")}</dd></div>
            </dl>}
            {item.reason && <p className="utility-help" role="status">{item.reason}</p>}
            {item.partial && <p className="utility-help" role="status">Hiányzik a mai éjféli nyitóállás. Ez csak a {stamp(item.observed_start)} óta mért rész egyenlege.</p>}
            {item.opening_source === "manual_interpolated" && <p className="utility-help" role="status">Becsült éves szaldó: a fordulónapi nyitóállást a {item.opening_bracket.join(" és ")} közötti kézi leolvasásokból, időarányosan számoljuk.
              A pontosításhoz a fordulónapi 1.8.0 és 2.8.0 óraállást rögzítsd a kézi villanyóra-részben.</p>}
            {item.opening_source === "p1_boundary" && <p className="utility-help">Az éjféli nyitóállás két közeli P1-mintából becsült.</p>}
            {item.balance_kwh != null && <details className="utility-saldo-registers"><summary>Számítás alapjául szolgáló óraállások</summary>
              <dl>
                <div><dt>Nyitó · 1.8.0</dt><dd>{item.estimated ? "≈ " : ""}{quantity(item.opening_import_kwh, "kWh")}</dd></div>
                <div><dt>Nyitó · 2.8.0</dt><dd>{item.estimated ? "≈ " : ""}{quantity(item.opening_export_kwh, "kWh")}</dd></div>
                <div><dt>Aktuális · 1.8.0</dt><dd>{quantity(item.current_import_kwh, "kWh")}</dd></div>
                <div><dt>Aktuális · 2.8.0</dt><dd>{quantity(item.current_export_kwh, "kWh")}</dd></div>
              </dl>
            </details>}
            <SaldoTrend period={period.key} points={data.trends?.[period.key]} />
          </Card>;
        })}
      </div>
      <p className="utility-help">{data.meter_name} · éves forduló: {data.billing_month}. hó {data.billing_day}. nap.
        {data.last_sample_at && <> Utolsó P1-számlálópár: {stamp(data.last_sample_at)}.{stale && " Nem friss."}</>} Frissítés 30 másodpercenként.
        A szaldó a hálózati energiacserét követi; a Growatt termelését nem adjuk hozzá külön.</p>
    </>}
  </section>;
}

export default function ElectricitySaldo() {
  const { data, loading, error, refresh } = usePolledContext("/api/utility/saldo?refresh=1", { intervalMs: 30000 });
  useEffect(() => {
    const changed = () => refresh();
    window.addEventListener("hc-utility-change", changed);
    return () => window.removeEventListener("hc-utility-change", changed);
  }, [refresh]);
  return <ElectricitySaldoContent data={data} loading={loading} error={error} onRefresh={() => refresh()} />;
}
