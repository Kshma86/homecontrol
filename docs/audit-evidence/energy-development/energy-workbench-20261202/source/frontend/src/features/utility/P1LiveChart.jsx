import { useEffect, useId, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { IconButton } from "../../uiPrimitives";
import { DEFAULT_HIDDEN_SERIES, LIVE_GAP_MS, LIVE_WINDOW_MS, liveLinePath } from "./p1LiveModel.mjs";

const series = [
  { key: "import", label: "Hálózati vételezés", color: "#35d2ec" },
  { key: "export", label: "Hálózati visszatáplálás", color: "#c498ff" },
  { key: "l1", label: "L1 · becsült", color: "#ffc34d", estimated: true },
  { key: "l2", label: "L2 · becsült", color: "#5cdb95", estimated: true },
  { key: "l3", label: "L3 · becsült", color: "#ff869a", estimated: true },
  { key: "current_l1", label: "L1 · áram", color: "#ffc34d", unit: "A" },
  { key: "current_l2", label: "L2 · áram", color: "#5cdb95", unit: "A" },
  { key: "current_l3", label: "L3 · áram", color: "#ff869a", unit: "A" },
];
const format = (value, unit = "kW") => value == null ? "Nincs adat" : `${value.toLocaleString("hu-HU", { maximumFractionDigits: 3 })} ${unit}`;
const clock = ts => new Date(ts).toLocaleTimeString("hu-HU", { timeZone: "Europe/Budapest" });
const pointId = point => point.id ?? point.ts;

export default function P1LiveChart({ samples = [], data, now, error, loading, onRefresh }) {
  const id = useId();
  const [selected, setSelected] = useState(null);
  const [hidden, setHidden] = useState(() => new Set(DEFAULT_HIDDEN_SERIES));
  const container = useRef(null);
  const [width, setWidth] = useState(1000);
  useEffect(() => {
    const element = container.current;
    if (!element) return;
    const resize = () => setWidth(Math.max(280, Math.min(1000, element.clientWidth)));
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const points = samples.filter(point => point.ts >= now - LIVE_WINDOW_MS);
  const last = points.at(-1);
  const received = Date.parse(data?.received_at || "");
  const fresh = !error && !data?.error && data?.status === "received" && !data?.retained &&
    Number.isFinite(received) && now - received <= LIVE_GAP_MS;
  const current = fresh && last?.ts === received ? last : null;
  const active = points.find(point => pointId(point) === selected);
  const visibleSeries = series.filter(item => !hidden.has(item.key));
  const powerSeries = visibleSeries.filter(item => item.unit !== "A");
  const currentSeries = visibleSeries.filter(item => item.unit === "A");
  const height = 230, pad = { left: powerSeries.length ? 54 : 24, right: currentSeries.length ? 54 : 24, top: 22, bottom: 34 };
  const end = Math.max(now, last?.ts ?? now), start = end - LIVE_WINDOW_MS;
  const maximum = Math.max(.1, ...points.flatMap(point => powerSeries.map(item => point[item.key] ?? 0)));
  const max = Math.ceil(maximum * 10) / 10;
  const maxCurrent = Math.ceil(Math.max(1, ...points.flatMap(point => currentSeries.map(item => point[item.key] ?? 0))));
  const x = ts => pad.left + (ts - start) / LIVE_WINDOW_MS * (width - pad.left - pad.right);
  const y = (value, unit) => height - pad.bottom - value / (unit === "A" ? maxCurrent : max) * (height - pad.top - pad.bottom);
  function toggle(key) {
    setHidden(previous => { const next = new Set(previous); next.has(key) ? next.delete(key) : next.add(key); return next; });
  }
  function selectAt(event) {
    const box = event.currentTarget.getBoundingClientRect();
    const ts = start + (((event.clientX - box.left) / box.width * width - pad.left) /
      (width - pad.left - pad.right)) * LIVE_WINDOW_MS;
    const nearest = points.reduce((best, point) => !best || Math.abs(point.ts - ts) < Math.abs(best.ts - ts) ? point : best, null);
    setSelected(nearest ? pointId(nearest) : null);
  }
  function keyboard(event) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End", "Escape"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Escape") { setSelected(null); return; }
    const index = points.findIndex(point => pointId(point) === selected);
    const next = event.key === "Home" ? 0 : event.key === "End" ? points.length - 1 :
      Math.max(0, Math.min(points.length - 1, (index < 0 ? points.length - 1 : index) + (event.key === "ArrowLeft" ? -1 : 1)));
    setSelected(points[next] ? pointId(points[next]) : null);
  }
  return <section className="panel utility-p1-live" aria-labelledby={`${id}-title`}>
    <div className="panel-head"><div><h2 id={`${id}-title`}>Élő hálózati teljesítmény és áram · P1</h2>
      <p className="energy-history-subtitle">Legutóbbi 15 perc · {powerSeries.length && currentSeries.length ? "kW és A" : currentSeries.length ? "A" : "kW"} · frissítés 10 másodpercenként</p></div>
      <IconButton icon={RefreshCw} disabled={loading} onClick={onRefresh}>Élő grafikon frissítése</IconButton></div>
    <div className="energy-history-summary">
      {series.map(item => <span key={item.key}><label className="utility-p1-live-toggle">
        <input type="checkbox" checked={!hidden.has(item.key)} onChange={() => toggle(item.key)} />{item.label}
      </label><strong data-live-value={item.key} style={{ color: item.color }}>{format(current?.[item.key], item.unit)}</strong></span>)}
    </div>
    <p className={`utility-help ${!fresh ? "energy-history-notice" : ""}`} role="status">
      {fresh ? `Utolsó MQTT-adat: ${clock(received)}` : points.length ? "Nem friss adatkapcsolat · a korábbi mérési pontok láthatók." : loading ? "Élő P1-adatok betöltése…" : "Élő P1-mérésre várunk."}
    </p>
    {points.some(point=>point.provenance?.origin === "simulated") && <p className="utility-help" role="status">Szimulált pontok is láthatók; az eredetváltásnál a görbe külön szakaszra válik.</p>}
    {points.some(point=>point.provenance?.origin === "unknown") && <p className="utility-help" role="status">A grafikon ismeretlen eredetű korábbi pontokat is tartalmaz.</p>}
    {visibleSeries.length === 0 && <p className="utility-help" role="status">Minden görbe ki van kapcsolva.</p>}
    <div className="energy-history-scroll" ref={container}>
      <svg className="energy-history-svg utility-p1-live-svg" viewBox={`0 0 ${width} ${height}`} role="img" tabIndex={0}
        aria-label={`${powerSeries.length ? "Élő hálózati teljesítmény a bal oldali kW-skálán. " : ""}${currentSeries.length ? "L1/L2/L3 mért áram a jobb oldali A-skálán, pontozott vonallal. " : ""}Fázisszínek: L1 arany, L2 zöld, L3 rózsaszín. A becsült fázisteljesítmény szaggatott. Bal és jobb nyíllal mérést választhatsz.`}
        onPointerMove={event => { if (event.pointerType !== "touch") selectAt(event); }}
        onPointerLeave={() => setSelected(null)} onPointerDown={selectAt} onKeyDown={keyboard}
        onFocus={() => setSelected(last ? pointId(last) : null)} onBlur={() => setSelected(null)}>
        {[0, .5, 1].map(fraction => <line key={fraction} className="energy-history-grid" x1={pad.left} x2={width - pad.right}
          y1={y(max * fraction)} y2={y(max * fraction)} />)}
        {powerSeries.length > 0 && <g data-live-axis="kW">
          {[0, .5, 1].map(fraction => <text key={fraction} x={pad.left - 9} y={y(max * fraction) + 4}
            textAnchor="end">{(max * fraction).toLocaleString("hu-HU", { maximumFractionDigits: 2 })}</text>)}
          <text x={pad.left} y={13}>kW</text>
        </g>}
        {currentSeries.length > 0 && <g data-live-axis="A">
          {[0, .5, 1].map(fraction => <text key={fraction} x={width - pad.right + 9} y={y(maxCurrent * fraction, "A") + 4}
            textAnchor="start">{(maxCurrent * fraction).toLocaleString("hu-HU", { maximumFractionDigits: 2 })}</text>)}
          <text x={width - pad.right} y={13} textAnchor="end">A</text>
        </g>}
        {(width < 420 ? [0, .5, 1] : [0, .25, .5, .75, 1]).map(fraction => <text key={fraction} x={x(start + LIVE_WINDOW_MS * fraction)} y={height - 9}
          textAnchor={fraction === 0 ? "start" : fraction === 1 ? "end" : "middle"}>{new Date(start + LIVE_WINDOW_MS * fraction).toLocaleTimeString("hu-HU", { timeZone: "Europe/Budapest", hour: "2-digit", minute: "2-digit" })}</text>)}
        {visibleSeries.map(item => <g key={item.key} data-live-series={item.key}>
          <path className="energy-history-line" style={{ stroke: item.color }} strokeDasharray={item.unit === "A" ? "2 4" : item.estimated ? "6 4" : undefined}
            d={liveLinePath(points, item.key, x, value => y(value, item.unit))} />
          {points.filter(point => Number.isFinite(point[item.key])).map(point => <circle key={pointId(point)} cx={x(point.ts)} cy={y(point[item.key], item.unit)} r="2.5"
            fill={item.unit === "A" ? "var(--surface)" : item.color} stroke={item.color}>
            <title>{item.label} · {clock(point.ts)} · {format(point[item.key], item.unit)}</title>
          </circle>)}
        </g>)}
        {active && <line className="energy-history-cursor" x1={x(active.ts)} x2={x(active.ts)} y1={pad.top} y2={height - pad.bottom} />}
      </svg>
    </div>
    {active && <div className="energy-history-detail" role="status"><strong>{clock(active.ts)}</strong>
      {visibleSeries.map(item => <span key={item.key} style={{ color: item.color }}>{item.label}: {format(active[item.key], item.unit)}</span>)}
    </div>}
    <p className="energy-history-footnote">A HC a legutóbbi 15 perc méréseit memóriában gyűjti; tabváltás vagy újratöltés után a pontok visszatöltődnek.
      A puffer a HC backend újraindításakor ürül.
      Csak új MQTT-adatból kerül fel pont, adatkimaradásnál megszakad a vonal. A vételezés a hálózatból felvett teljesítmény; a ház teljes fogyasztásához a napelemes termelés is hozzátartozik.</p>
    {powerSeries.some(item => item.estimated) && <p className="energy-history-footnote utility-p1-phase-note">Az L1/L2/L3 szaggatott görbék becsült fázisteljesítményt mutatnak (U × I × |teljesítménytényező|), irány nélkül.
      A mérő egész amperes áramadata miatt kis terhelésnél pontatlanok lehetnek; összegük eltérhet a mért összteljesítménytől.</p>}
    {currentSeries.length > 0 && <p className="energy-history-footnote utility-p1-current-note">A pontozott áramgörbék a mérő L1/L2/L3 áramadatait mutatják, a jobb oldali A-skálán.</p>}
  </section>;
}
