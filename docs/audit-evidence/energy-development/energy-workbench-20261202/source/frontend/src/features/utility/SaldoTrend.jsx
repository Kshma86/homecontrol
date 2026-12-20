import { useState } from "react";
import { quantity } from "./utilityModel.mjs";

const signed = value => new Intl.NumberFormat("hu-HU", { maximumFractionDigits: 3, signDisplay: "always" }).format(value);
const dateLabel = value => new Date(`${value}T12:00:00Z`).toLocaleDateString("hu-HU", { month: "2-digit", day: "2-digit" });

export default function SaldoTrend({ points: samples = [], period }) {
  const [selectedDate, setSelectedDate] = useState(null);
  const annual = period === "annual";
  const title = annual ? "Éves szaldó alakulása · napi bontás" : "Napok szaldója · napi bontás";
  const first = samples.findIndex(p => Number.isFinite(p.balance_kwh));
  const points = first < 0 ? [] : samples.slice(first);
  const valid = points.filter(p => Number.isFinite(p.balance_kwh));
  const selected = valid.find(p => p.date === selectedDate) || valid.at(-1);
  const minimum = Math.min(...valid.map(p => p.balance_kwh));
  const maximum = Math.max(...valid.map(p => p.balance_kwh));
  const padding = Math.max((maximum - minimum) * .1, 1);
  const low = annual ? minimum - padding : Math.min(0, minimum);
  const high = annual ? maximum + padding : Math.max(0, maximum);
  const span = high - low || 1;
  const y = value => 22 + (high - value) / span * 140;
  const x = index => 58 + index / Math.max(1, points.length - 1) * 486;
  const description = p => `${p.date}: ${p.estimated ? "≈ " : ""}${signed(p.balance_kwh)} kWh${p.partial ? " · mért rész" : ""}`;
  return <figure className="utility-saldo-trend" aria-label={title}>
    <figcaption>{title}</figcaption>
    {!valid.length ? <p className="utility-help" role="status">Ehhez a trendhez még nincs elegendő mentett óraállás.</p> : <>
      <svg viewBox="0 0 560 192" role="group" aria-label={`${title}, kWh. A pontokra lépve megjelenik a napi érték.`}>
        {[high, low].filter((v, i, all) => all.indexOf(v) === i).map(value => <g key={value}>
          <line x1="58" x2="544" y1={y(value)} y2={y(value)} className="saldo-trend-grid" />
          <text x="50" y={y(value) + 4} textAnchor="end">{quantity(value, "")}</text>
        </g>)}
        {low <= 0 && high >= 0 && <line x1="58" x2="544" y1={y(0)} y2={y(0)} className="saldo-trend-zero" />}
        <text x="58" y="186">{dateLabel(points[0].date)}</text>
        <text x="544" y="186" textAnchor="end">{dateLabel(points.at(-1).date)}</text>
        {points.map((p, i) => {
          if (!Number.isFinite(p.balance_kwh)) return null;
          const previous = points[i - 1];
          const tone = p.balance_kwh >= 0 ? "positive" : "negative";
          return <g key={p.date}>
            {annual && Number.isFinite(previous?.balance_kwh) && <line x1={x(i - 1)} y1={y(previous.balance_kwh)} x2={x(i)} y2={y(p.balance_kwh)} className="saldo-trend-line" />}
            {!annual && <line x1={x(i)} x2={x(i)} y1={y(0)} y2={y(p.balance_kwh)} className={`saldo-trend-bar ${tone}`} style={{ strokeWidth: Math.min(14, 330 / points.length) }} />}
            <circle cx={x(i)} cy={y(p.balance_kwh)} r={p.date === selected?.date ? 4 : 2.5} tabIndex="0"
              className={`saldo-trend-point ${tone}`} aria-label={description(p)}
              onMouseEnter={() => setSelectedDate(p.date)} onFocus={() => setSelectedDate(p.date)} onClick={() => setSelectedDate(p.date)}>
              <title>{description(p)}</title>
            </circle>
          </g>;
        })}
      </svg>
      <p className="saldo-trend-value" aria-live="polite">{description(selected)}</p>
      <p className="utility-help">{annual ? "Halmozott egyenleg az éves fordulótól, napi utolsó mentett óraállásokkal." : "Visszatáplálás − vételezés az egymást követő napi utolsó mentett óraállások között. A mai oszlop az eddig mért részt mutatja."} Hiányzó napra nincs érték; ≈: becsült érték.</p>
      <details className="utility-saldo-registers"><summary>Napi értékek táblázata</summary>
        <div className="saldo-trend-table"><table><thead><tr><th scope="col">Nap</th><th scope="col">Szaldó</th></tr></thead>
          <tbody>{points.map(p => <tr key={p.date}><th scope="row">{p.date}</th><td>{Number.isFinite(p.balance_kwh) ? `${p.estimated ? "≈ " : ""}${signed(p.balance_kwh)} kWh${p.partial ? " · mért rész" : ""}` : "Nincs adat"}</td></tr>)}</tbody>
        </table></div>
      </details>
    </>}
  </figure>;
}
