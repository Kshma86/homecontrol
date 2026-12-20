import { useState } from "react";
import { RefreshCw, Zap } from "lucide-react";
import { usePolledContext } from "../../apiClient";
import { Card, IconButton } from "../../uiPrimitives";

const format = (value, unit) => typeof value === "number" && Number.isFinite(value)
  ? `${value.toLocaleString("hu-HU", { maximumFractionDigits: 2 })} ${unit}` : "Nincs adat";
const stamp = value => new Date(value).toLocaleString("hu-HU", { timeZone: "Europe/Budapest", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
const duration = seconds => `${Math.floor(seconds / 3600)} óra ${Math.floor(seconds % 3600 / 60)} perc`;
const colors = { l1: "#ffc34d", l2: "#5cdb95", l3: "#ff869a" };

export function P1PhaseStatsContent({ data, loading = false, error = "", period = "day", onPeriodChange, onRefresh }) {
  const stale = data?.last_sample_at && Date.now() - Date.parse(data.last_sample_at) > 40000;
  return <section className="panel utility-phase-stats" aria-labelledby="utility-phase-stats-title">
    <div className="panel-head"><div><h2 id="utility-phase-stats-title">Fázisok terhelési statisztikája</h2>
      <p className="utility-help">{data ? `${stamp(data.start)} – ${stamp(data.end)}` : "L1 / L2 / L3 · mentett P1-mérések"}</p>
    </div><div className="energy-history-controls">
      <label>Időszak<select aria-label="Fázisstatisztika időszaka" value={period} onChange={event => onPeriodChange(event.target.value)}>
        <option value="24h">Gördülő 24 óra</option><option value="day">Mai nap · 0–24 óra</option>
      </select></label>
      <IconButton icon={RefreshCw} disabled={loading} onClick={onRefresh}>Fázisstatisztika frissítése</IconButton>
    </div></div>
    {error && <p className="energy-history-notice" role="status">A statisztika frissítése nem sikerült.{data ? " A legutóbb betöltött adatok láthatók." : ""}</p>}
    {!data ? <p className="chart-empty">{loading ? "Fázisstatisztika betöltése…" : "A fázisstatisztika most nem érhető el."}</p> : <>
      {data.data_quality?.receipt_time_estimated_samples > 0 && <p className="utility-help" role="status">A mérő és a szerver órája eltér. A P1-részösszegek a fogadási idő alapján becsültek; ebből közös fizikai energiamérleg nem igazolható.</p>}
      <p className="utility-help utility-phase-coverage" role="status">Mért lefedettség: <strong>{format(data.coverage_percent, "%")}</strong> · {duration(data.covered_seconds)} közös, érvényes mérés.
        {data.last_sample_at && <> Utolsó mentett minta: {stamp(data.last_sample_at)}.{stale && " Nem friss."}</>}</p>
      {data.data_quality?.unknown_origin_present && <p className="utility-help" role="status">Ismeretlen eredetű korábbi minták is szerepelnek; eredetük és hitelesítésük nem igazolt.</p>}
      {data.data_quality?.unknown_measurement_time_samples > 0 && <p className="utility-help" role="status">Egyes minták fizikai mérésideje ismeretlen; a statisztika a fogadási időből számol.</p>}
      {data.data_quality?.excluded_samples > 0 && <p className="utility-help" role="status">Szimulált, becsült, visszajátszott vagy érvénytelen minták kimaradtak.</p>}
      {!data.covered_seconds && <p className="utility-help" role="status">Ehhez az időszakhoz még nincs összehasonlítható mérési idő.</p>}
      {data.no_measurable_load && <p className="utility-help" role="status">A lefedett időben mindhárom fázis mért árama nulla volt; terhelési arány nem számítható.</p>}
      <div className="tile-grid stats-tiles utility-phase-stats-grid">
        {data.phases.map(item => <Card key={item.phase} title={item.phase.toUpperCase()} icon={Zap} className="utility-phase-stat" hideMeta>
          <strong style={{ color: colors[item.phase] }} data-phase-share={item.phase}>{format(item.share_percent, "%")}</strong>
          <span>Részesedés az összes fázisterhelésből</span>
          <dl>
            <div><dt>Átlagáram</dt><dd>{format(item.average_current_a, "A")}</dd></div>
            <div><dt>Legnagyobb mért áram</dt><dd>{format(item.peak_current_a, "A")}</dd></div>
            <div><dt>Rendelkezésre áll</dt><dd>{format(item.limit_a, "A")}</dd></div>
            <div><dt>Átlagos kihasználtság</dt><dd data-phase-utilization={item.phase}>{format(item.average_utilization_percent, "%")}</dd></div>
            <div><dt>Csúcskihasználtság</dt><dd>{format(item.peak_utilization_percent, "%")}</dd></div>
          </dl>
          {item.average_utilization_percent != null && <meter min="0" max="100" value={Math.min(100, item.average_utilization_percent)}
            aria-label={`${item.phase.toUpperCase()} átlagos kapacitáskihasználtság`} style={{ accentColor: colors[item.phase] }} />}
        </Card>)}
      </div>
      <p className="utility-help">A terhelési arány az áram idővel súlyozott összegéből készül, mindhárom fázis közös mérési idejére.
        A kihasználtság a fenti, fázisonkénti áramkerethez viszonyít. A mérő egész amperes áramadatai kis terhelésnél durva becslést adnak.
        A villanyórán átfolyó áramot mutatja, vételezés és visszatáplálás irányának megkülönböztetése nélkül; ez nem fázisonkénti fogyasztási kWh.
        Adatkimaradásra nem számolunk terhelést. Frissítés 30 másodpercenként.</p>
    </>}
  </section>;
}

export default function P1PhaseStats() {
  const [period, setPeriod] = useState("day");
  const path = `/api/utility/p1/phases?period=${period}&refresh=1`;
  const { data, loading, error, refresh } = usePolledContext(path, { intervalMs: 30000 });
  const matchingData = data?.period === period ? data : null;
  return <P1PhaseStatsContent data={matchingData} loading={loading} error={error} period={period} onPeriodChange={setPeriod}
    onRefresh={() => refresh()} />;
}
