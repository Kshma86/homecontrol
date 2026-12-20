import { useState } from "react";
import { usePolledContext } from "../../apiClient";
import { SensorRangeSwitch } from "../../houseSensors";
import { StatNormalizedMultiLineChart } from "../../chartPrimitives";
import { dateText, unitValue } from "../../formatters";

// The commissioned Shelly PM Mini; deliberately independent of boiler controls.
const BOILER_METER_ENTITY_ID = 866;
export default function BoilerConsumption() {
  const [hours, setHours] = useState(24);
  const [customHours, setCustomHours] = useState("");
  const [range, setRange] = useState("24h");
  const { data, loading, error } = usePolledContext(
    `/api/power-wall/history?entity_id=${BOILER_METER_ENTITY_ID}&hours=${hours}`,
    { intervalMs: 30000 },
  );
  // Avoid showing the previous range while the newly selected range loads.
  const history = data?.hours === hours ? data : null;
  const summary = history?.summary;
  function selectRange(value) {
    setRange(value);
    setHours({ "1h": 1, "24h": 24, "7d": 168 }[value]);
  }
  function applyCustom() {
    if (!/^\d+$/.test(customHours)) return;
    const value = Number(customHours);
    if (value < 1 || value > 720) return;
    setHours(value); setRange(`${value}h`);
  }
  return <article className="panel sensor-panel boiler-consumption" aria-labelledby="boiler-consumption-title">
    <div className="panel-head">
      <div><h2 id="boiler-consumption-title">Kazán fogyasztása</h2>
        <span>{summary ? `Mért energia: ${unitValue(summary.energy_kwh, "kWh", 4)} · Csúcs: ${unitValue(summary.max_power_w, "W", 1)} · ${hours} óra` : `${hours} óra`}</span>
      </div>
      <SensorRangeSwitch value={range} onChange={selectRange} label="Kazán grafikon időtartománya"
        customHours={customHours} onCustomHoursChange={setCustomHours} onCustomApply={applyCustom} />
    </div>
    <div className="mini-chart-title">Teljesítmény · W</div>
    {error && <p className="play-error" role="alert">A fogyasztási adatok nem frissültek: {error}</p>}
    {!history ? <p role="status">{loading ? "Fogyasztási adatok betöltése…" : "A fogyasztási adatok jelenleg nem érhetők el."}</p> :
      !history.samples.length ? <p role="status">Ebben az időszakban még nincs fogyasztási mérés.</p> :
      <StatNormalizedMultiLineChart key={hours} rows={history.samples} height={190} timeScale
        maxGapMs={Math.max(history.bucket_seconds * 2000, 180000)}
        series={[{ key: "power_w", label: "Teljesítmény", unit: "W", digits: 1, color: "yellow" }]} />}
    {summary?.first_ts && <p className="play-help">{dateText(summary.first_ts)} – {dateText(summary.last_ts)} · {summary.samples} mérés · {history.bucket_seconds / 60} perces átlagok</p>}
    {summary?.energy_samples >= 2 && <p className="play-help">Az energia a mérő számlálójából, {dateText(summary.energy_first_ts)} és {dateText(summary.energy_last_ts)} között.{summary.energy_resets > 0 ? " A számláló nullázódott; az összeg részleges." : ""}</p>}
  </article>;
}
