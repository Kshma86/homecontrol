import React, { useEffect, useId, useState } from "react";
import { Battery, Gauge, Home, Settings2, Sun, UtilityPole, Zap } from "lucide-react";
import { usePolledContext } from "../../apiClient";
import { ENERGY_BATTERY_KEY, energyFlowModel, energyText, powerText } from "./energyFlowModel.mjs";
import { balanceReasonText } from "../energy/energyBalance.mjs";
import "./energyFlow.css";

function Flow({ id, path, watts, tone, reverse = false }) {
  const active = watts > 0;
  const duration = Math.max(1.4, 4.5 - Math.log10(1 + watts / 100)).toFixed(2);
  return <g className={`energy-flow-link energy-flow-${tone}${active ? " is-active" : ""}`}>
    <path id={id} d={path} className="energy-flow-track" />
    {active && [0, 1].map(index => <circle key={index} r="3.5" className="energy-flow-particle">
      <animateMotion dur={`${duration}s`} begin={`${-index * duration / 2}s`} repeatCount="indefinite"
        keyPoints={reverse ? "1;0" : "0;1"} keyTimes="0;1" calcMode="linear">
        <mpath href={`#${id}`} />
      </animateMotion>
    </circle>)}
  </g>;
}

function Node({ x, y, icon: Icon, title, tone, value, subtitle, daily, detail, unavailable = false, children }) {
  return <g className={`energy-flow-node energy-flow-${tone}${unavailable ? " is-unavailable" : ""}`} transform={`translate(${x} ${y})`}>
    <title>{detail}</title>
    <circle r="60" className="energy-flow-node-ring" />
    <Icon x="-12" y="-44" size={22} aria-hidden="true" />
    {children || <><text y="-7" className="energy-flow-number">{value}</text><text y="17" className="energy-flow-subtitle">{subtitle}</text></>}
    {daily && <text y="37" className="energy-flow-daily">{daily}</text>}
    <text y="82" className="energy-flow-label">{title}</text>
  </g>;
}

export function HomeEnergyFlowContent({ model, batteryEnabled = false, onBatteryChange = () => {}, settingsInitiallyOpen = false }) {
  const showBattery = batteryEnabled || model.storageConfigured;
  const id = useId().replace(/:/g, "");
  const [settingsOpen, setSettingsOpen] = useState(settingsInitiallyOpen);
  const phaseCurrents = model.phaseCurrents || [null, null, null];
  const currentText = value => value === null ? "—" : `${value.toLocaleString("hu-HU", { maximumFractionDigits: 3 })} A`;
  const meterDetail = phaseCurrents.map((value, index) => `L${index + 1}: ${currentText(value)}`).join(". ");
  const balanceValue = model.todayGrid;
  const dailyApproximate = Number.isFinite(balanceValue);
  const status = model.gridFresh && model.solarFresh ? "P1 + Growatt" : model.gridFresh || model.solarFresh ? "Részleges adat" : "Adatra vár";
  const dailyGrid = `${dailyApproximate && Number.isFinite(balanceValue) ? "≈" : ""}${energyText(balanceValue, true)}`;
  const dailyHome = `${model.todayHome === null ? "" : "≈"}${energyText(model.todayHome)}`;
  const periodText = model.observedPeriod ? ` Közös megfigyelt részidőszak: ${[model.observedPeriod.start, model.observedPeriod.end].map(value => new Date(value * 1000).toLocaleString("hu-HU", { timeZone: "Europe/Budapest", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" })).join(" – ")}. Becsült / részleges, nem teljes napi fogyasztás.` : "";
  const gridDetail = `Mai hálózati egyenleg a közös, eddig megfigyelt időszakra: ${energyText(balanceValue, true)}. Pozitív: több visszatáplálás; negatív: több vételezés. ${Number.isFinite(balanceValue) ? "Becsült időbeli felosztás." : balanceReasonText(model.todayGridReason)}${periodText}`;
  const homeDetail = `${model.homeEstimated ? "Becsült pillanatnyi házfogyasztás: termelés + vételezés − visszatáplálás. A Growatt felhőadata késleltetett; ez nem igazolt fizikai mérleg." : model.homeReason === null ? "Közös fizikai időpontra számolt pillanatnyi házfogyasztás." : balanceReasonText(model.homeReason)} ${model.todayHome === null
    ? `Ház mai fogyasztása: ${balanceReasonText(model.todayHomeReason)}`
    : `Ház mai fogyasztása a közös, eddig megfigyelt időszakban: ${energyText(model.todayHome)}. Az időbeli felosztás becsült.`}${periodText}`;
  return <article className="home-side-card home-energy-card" aria-label="Villamosenergia áttekintés">
    <a className="energy-flow-overview" href="#utility" aria-label="Energiaáramlás részletei a Utility lapon">
      <div className="energy-flow-heading">
        <div className="energy-flow-title"><span className="home-panel-icon"><Zap size={20} aria-hidden="true" /></span>
          <div><h2>Energiaáramlás</h2><span className={`energy-flow-status${model.gridFresh && model.solarFresh ? " is-ready" : ""}`}>{status}</span></div>
        </div>
      </div>
      <svg className="energy-flow-diagram" viewBox={`0 0 480 ${showBattery ? 575 : 375}`} role="img" aria-labelledby={`${id}-title ${id}-desc`}>
        <title id={`${id}-title`}>Napelem, hálózat és ház energiaáramlása</title>
        <desc id={`${id}-desc`}>Napelem: {powerText(model.production)}. Mai termelés: {energyText(model.todayProduction)}. Havi termelés: {energyText(model.monthProduction)}. Vételezés: {powerText(model.imported)}. Visszatáplálás: {powerText(model.exported)}. {gridDetail} Fázisáramok: {meterDetail}. Ház számított pillanatnyi fogyasztása: {powerText(model.home)}. {homeDetail}</desc>
        <Flow id={`${id}-solar`} path="M240 174 V208" watts={model.flows.solar} tone="solar" />
        <Flow id={`${id}-import`} path="M130 258 H183" watts={model.flows.import} tone="import" />
        <Flow id={`${id}-export`} path="M130 273 H183" watts={model.flows.export} tone="export" reverse />
        <Flow id={`${id}-home`} path="M297 265 H350" watts={model.flows.home} tone="home" />
        {showBattery && <>
          <Flow id={`${id}-charge`} path="M233 357 V405" watts={model.batteryCharge ?? null} tone="battery" />
          <Flow id={`${id}-discharge`} path="M247 357 V405" watts={model.batteryDischarge ?? null} tone="battery" reverse />
        </>}
        <g className={`energy-flow-node energy-flow-meter${phaseCurrents.every(value => value === null) ? " is-unavailable" : ""}`} transform="translate(240 265)">
          <title>Villanyóra · {meterDetail}</title>
          <circle r="57" className="energy-flow-node-ring" />
          <Gauge x="-10" y="-43" size={20} aria-hidden="true" />
          {phaseCurrents.map((value, index) => <text key={index} y={-7 + index * 21} className="energy-flow-current">
            <tspan className="energy-flow-phase">L{index + 1}</tspan><tspan dx="7">{currentText(value)}</tspan>
          </text>)}
          <text y="82" className="energy-flow-label">Villanyóra</text>
        </g>
        <Node x={240} y={75} icon={Sun} title="Napelem" tone="solar" value={powerText(model.production)} subtitle={energyText(model.todayProduction)}
          daily={energyText(model.monthProduction)} detail={`Mai termelés: ${energyText(model.todayProduction)}. Havi termelés: ${energyText(model.monthProduction)}`} unavailable={!model.solarFresh} />
        <Node x={70} y={265} icon={UtilityPole} title="Hálózat" tone="import" daily={dailyGrid} detail={gridDetail} unavailable={!model.gridFresh}>
          <text y="-7" className="energy-flow-grid-import">→ {powerText(model.imported)}</text>
          <text y="17" className="energy-flow-grid-export">← {powerText(model.exported)}</text>
        </Node>
        <Node x={410} y={265} icon={Home} title="Ház" tone="home" value={`${model.homeEstimated ? "≈ " : ""}${powerText(model.home)}`}
          subtitle={model.home === null ? "Nincs becslés" : model.homeEstimated ? "Becsült fogyasztás" : "Fogyasztás"} daily={dailyHome} detail={homeDetail} unavailable={model.home === null} />
        {showBattery && <Node x={240} y={465} icon={Battery} title="Akkumulátor" tone="battery"
          detail={model.storageConfigured ? `AC-oldali töltés: ${powerText(model.batteryCharge)}. AC-oldali kisütés: ${powerText(model.batteryDischarge)}. ${model.storageReason ? balanceReasonText(model.storageReason) : "Külön mért, közös fizikai időpontú akkumulátorág."}` : "Akkumulátor: nincs bekötött mérés."}
          unavailable={model.batteryCharge == null || model.batteryDischarge == null}>
          <text y="-7" className="energy-flow-grid-import">↓ {powerText(model.batteryCharge ?? null)}</text>
          <text y="17" className="energy-flow-grid-export">↑ {powerText(model.batteryDischarge ?? null)}</text>
        </Node>}
      </svg>
    </a>
    <button type="button" className="energy-flow-settings-button" aria-label="Energiaábra beállításai" aria-expanded={settingsOpen}
      aria-controls={`${id}-settings`} onClick={() => setSettingsOpen(value => !value)}><Settings2 size={18} /></button>
    {settingsOpen && <div className="energy-flow-settings" id={`${id}-settings`}>
      <label><input type="checkbox" checked={batteryEnabled} onChange={event => onBatteryChange(event.target.checked)} /> Akkumulátor megjelenítése mérés nélkül is</label>
      <small>Az ábra megjelenítési beállítása. A beállított akkumulátoros mérés mindig látható. A fizikai topológiát és az akkumulátormérést külön kell beállítani; a kapcsoló kikapcsolása nem igazol akkumulátor nélküli mérleget.</small>
    </div>}
  </article>;
}

export default function HomeEnergyFlow() {
  const p1 = usePolledContext("/api/utility/p1?after=9007199254740991", { intervalMs: 10000 });
  const solar = usePolledContext("/api/context/solar", { intervalMs: 30000 });
  const power = usePolledContext("/api/power-wall/energy-power", { intervalMs: 10000 });
  const monitor = usePolledContext("/api/power-wall/energy-monitor", { intervalMs: 30000 });
  const history = usePolledContext("/api/power-wall/energy-history?window=day", { intervalMs: 30000 });
  const saldo = usePolledContext("/api/utility/saldo", { intervalMs: 30000 });
  const [, tick] = useState(0);
  const [batteryEnabled, setBatteryEnabled] = useState(() => {
    try { return localStorage.getItem(ENERGY_BATTERY_KEY) === "true"; } catch { return false; }
  });
  useEffect(() => { const timer = window.setInterval(() => tick(value => value + 1), 1000); return () => window.clearInterval(timer); }, []);
  function changeBattery(value) {
    setBatteryEnabled(value);
    try { localStorage.setItem(ENERGY_BATTERY_KEY, String(value)); } catch { /* Browser preference is optional. */ }
  }
  const model = energyFlowModel({ p1: p1.data, solar: solar.data, saldo: saldo.data, history: history.data, power: power.data, monitor: monitor.data, monitorError: monitor.error, powerError: power.error, historyError: history.error, p1Error: p1.error, solarError: solar.error, saldoError: saldo.error, batteryEnabled, now: performance.now() });
  return <HomeEnergyFlowContent model={model} batteryEnabled={batteryEnabled} onBatteryChange={changeBattery} />;
}
