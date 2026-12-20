import React, { useEffect, useId, useMemo, useState } from "react";
import EnergyMonitor from "../energy/EnergyMonitor.jsx";
import {energyMonitorModel} from "../energy/energyMonitorModel.mjs";
import EnergySiteBalance from "../energy/EnergySiteBalance.jsx";
import { RefreshCw } from "lucide-react";
import { usePolledContext } from "../../apiClient";
import { IconButton } from "../../uiPrimitives";
import { energyBuckets, energyColors, energyLineColors, energyLinePath, energyHistorySummary } from "./energyHistoryModel.mjs";

import { balanceReasonText } from "../energy/energyBalance.mjs";

const lines = [
  {key:'production',label:'Growatt termelés'},
  {key:'grid_import',label:'Hálózati vételezés · P1'},
  {key:'grid_export',label:'Hálózati visszatáplálás · P1'},
];

const format = value => value == null ? "Nincs adat" : `${value.toLocaleString("hu-HU", { maximumFractionDigits: 3 })} kWh`;
const clock = ts => new Date(ts).toLocaleTimeString("hu-HU", {timeZone:"Europe/Budapest",hour:"2-digit",minute:"2-digit"});
const stamp = ts => new Date(ts).toLocaleString("hu-HU", {timeZone:"Europe/Budapest",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"});
const sum = (buckets,key) => buckets.some(b=>b[key].value!==null) ? buckets.reduce((n,b)=>n+(b[key].value ?? 0),0) : null;

// The daily register balance has its own validated observed interval. It is
// independent of PV/topology and must never be treated as a physical house sum.
export function dailyGridObservation(history, saldo, window) {
  const daily=saldo?.daily;
  const number=value=>typeof value==="number"&&Number.isFinite(value);
  const start=Date.parse(history?.start), day=Date.parse(daily?.start);
  const from=Date.parse(daily?.observed_start), until=Date.parse(daily?.observed_end);
  const generated=Date.parse(saldo?.generated_at);
  if(window!=="day"||!saldo?.available||saldo.ok===false||daily?.integrity_error
      ||!number(daily?.balance_kwh)||!Number.isFinite(start)||day!==start
      ||!Number.isFinite(from)||!Number.isFinite(until)||from<start||until<=from
      ||!Number.isFinite(generated)||until>generated||generated>Date.parse(history?.end))return null;
  return {value:daily.balance_kwh,estimated:Boolean(daily.estimated),partial:Boolean(daily.partial),from:daily.observed_start,until:daily.observed_end};
}

export function EnergyHistoryChart({ data, loading = false, error = "", onRefresh, window = "day", onWindowChange, saldo = null, saldoError = "", monitor = null }) {
  const [hidden,setHidden]=useState(()=>new Set());
  const [active,setActive]=useState(null);
  const [pinned,setPinned]=useState(false);
  useEffect(()=>{setActive(null);setPinned(false);},[window]);
  const pattern=useId().replace(/:/g,'');
  const buckets=useMemo(()=>energyBuckets(data,hidden),[data,hidden]);
  const {totals, balance} = useMemo(()=>energyHistorySummary(data),[data]);
  const observation=energyMonitorModel(monitor);
  const observedHouse=window==='day'&&observation&&Date.parse(data?.start)===observation.requestedStart?observation:null;
  const houseConsumption = observedHouse ? observedHouse.house : balance.house_kwh;
  const gridObservation=dailyGridObservation(data,saldo,window);
  const gridValue=gridObservation ? gridObservation.value : balance.grid_balance_kwh;
  const gridBalance = gridValue === null ? null : Number(gridValue.toFixed(3));
  const balanceState = gridBalance === null ? "missing" : gridBalance > 0 ? "positive" : gridBalance < 0 ? "negative" : "zero";
  const balanceLabel = { positive: "Pluszban · visszatáplálási többlet", negative: "Mínuszban · vételezési többlet",
    zero: "Kiegyenlített", missing: "A közös időszak hálózati egyenlege még nem igazolt." }[balanceState];
  const series=data?.series || [];
  const colors=new Map(series.filter(s=>s.role==='consumption').map((s,i)=>[s.id,energyColors[i%energyColors.length]]));
  const width=1000,height=310,pad={left:54,right:18,top:22,bottom:42};
  const slot=(width-pad.left-pad.right)/Math.max(buckets.length,1);
  const maximum=Math.max(.1,...buckets.flatMap(b=>[b.consumption.value||0,...lines.map(line=>b[line.key].value||0)]));
  const step=10**Math.floor(Math.log10(maximum))/2;
  const max=Math.ceil(maximum/step)*step;
  const x=i=>pad.left+(i+.5)*slot;
  const y=v=>height-pad.bottom-(v/max)*(height-pad.top-pad.bottom);
  const chosen=active===null?null:buckets[active];
  const firstFuture=buckets.findIndex(b=>b.future);
  function toggle(id) {setHidden(old=>{const next=new Set(old);next.has(id)?next.delete(id):next.add(id);return next;});}
  function indexAt(event) {
    const box=event.currentTarget.getBoundingClientRect();
    return Math.max(0,Math.min(buckets.length-1,Math.floor((((event.clientX-box.left)/box.width)*width-pad.left)/slot)));
  }
  const old=Boolean(error) || (data?.generated_at && Date.now()-Date.parse(data.generated_at)>180000);
  return <section className="panel energy-history" aria-labelledby={`${pattern}-title`}>
    <div className="panel-head"><div><h2 id={`${pattern}-title`}>Fogyasztás és termelés</h2>
      <p className="energy-history-subtitle">{data?.start ? `${stamp(data.start)} – ${stamp(data.end)} · óránkénti kWh${data.includes_current_hour ? " · az aktuális óra folyamatban" : ""}` : "Óránkénti energia · kWh"}</p>
      {data?.generated_at && <p className="energy-history-subtitle energy-history-updated" role="status">Frissítve: {new Date(data.generated_at).toLocaleTimeString("hu-HU",{timeZone:"Europe/Budapest"})}</p>}</div>
      <div className="energy-history-controls">
        <label>Időszak<select aria-label="Fogyasztás és termelés időszaka" value={window} onChange={e=>onWindowChange?.(e.target.value)}>
          <option value="rolling">Gördülő 24 óra</option><option value="day">Mai nap · 0–24 óra</option>
        </select></label>
        <IconButton icon={RefreshCw} disabled={loading} onClick={onRefresh}>Grafikon frissítése</IconButton>
      </div></div>
    {old && <p className="energy-history-notice" role="status">{data ? "Legutóbb betöltött adatok · a frissítés késik." : "Az energiaadatok most nem érhetők el."}</p>}
    {!data ? <p className="chart-empty">{loading ? "Energiaadatok betöltése…" : "Még nincs elérhető mérési adat."}</p> : <>
      {series.some(s=>s.data_quality?.receipt_time_estimated_samples > 0) && <p className="energy-history-notice" role="status">A mérő és a szerver órája eltér. A P1-görbék fogadási idő alapján becsültek; a nyers mérési idők változatlanok.</p>}
      {series.some(s=>s.data_quality?.unknown_origin_present) && <p className="energy-history-notice" role="status">A P1-idősor ismeretlen eredetű korábbi adatokat is tartalmaz; eredetük és hitelesítésük nem igazolt.</p>}
      {series.some(s=>s.data_quality?.excluded_samples > 0) && <p className="energy-history-notice" role="status">Szimulált, becsült, visszajátszott vagy érvénytelen P1-minták kimaradtak a számításból.</p>}
      <p className="energy-history-notice" role="status">{houseConsumption === null ? balanceReasonText(balance.house_reason) : observedHouse ? "Becsült házfogyasztás a külön jelzett közös részidőszakra." : "Házfogyasztás a közös, megfigyelt időszakra · becsült órás felosztás."} A termelés és a hálózati részösszegek eltérő lefedettségűek lehetnek.</p>
      <div className="energy-history-summary"><span>Kijelölt fogyasztók <strong>{format(sum(buckets,'consumption'))}</strong></span>
        {lines.map((line, index)=><React.Fragment key={line.key}>
          <span>{line.label} <strong style={{color:energyLineColors[line.key]}}>{format(totals[line.key])}</strong></span>
        </React.Fragment>)}
        <span>{observedHouse ? "Ház becsült fogyasztása · közös részidőszak" : window === "day" ? "Ház mai fogyasztása · eddig" : "Ház fogyasztása"}<strong>{observedHouse ? "≈ " : ""}{format(houseConsumption)}</strong>{observedHouse&&<small>{stamp(observedHouse.period.start*1000)} – {stamp(observedHouse.period.end*1000)} · részleges{observedHouse.stale?' · régebbi adat':''}</small>}</span>
        <span className={`energy-history-balance energy-history-balance-${balanceState}`}>
          {gridObservation ? `Mai P1-szaldó${gridObservation.partial ? " · mért rész" : ""}` : window === "day" ? "Mai hálózati egyenleg" : "Hálózati egyenleg · 24 óra"}
          <strong>{gridBalance === null ? "Nincs adat" : `${gridObservation?.estimated ? "≈ " : ""}${gridBalance.toLocaleString("hu-HU", { maximumFractionDigits: 3, signDisplay: "exceptZero" })} kWh`}</strong>
          <small>{balanceLabel}</small>
          {gridObservation&&<small>A P1-szaldó megfigyelt időszaka: {stamp(gridObservation.from)} – {stamp(gridObservation.until)}.</small>}
          {gridObservation&&saldoError&&<small role="status">A P1-szaldó frissítése késik; a legutóbbi eredmény látható.</small>}
        </span>
      </div>
      <div className="energy-history-scroll">
        <svg className="energy-history-svg" viewBox={`0 0 ${width} ${height}`} role="img" tabIndex={0}
          aria-label="Óránkénti fogyasztás színes oszlopokkal, Growatt termelés arany, P1 hálózati vételezés türkiz, visszatáplálás lila vonallal. Bal és jobb nyíllal órát választhatsz."
          onPointerMove={e=>{if(!pinned&&e.pointerType!=='touch')setActive(indexAt(e));}}
          onPointerLeave={()=>{if(!pinned)setActive(null);}}
          onPointerDown={e=>{const index=indexAt(e);setActive(index);setPinned(old=>active===index?!old:true);}}
          onFocus={()=>setActive(old=>old ?? buckets.length-1)}
          onKeyDown={e=>{if(['ArrowLeft','ArrowRight','Home','End','Escape'].includes(e.key)){e.preventDefault();setPinned(true);
            if(e.key==='Escape'){setActive(null);setPinned(false);}else setActive(old=>e.key==='Home'?0:e.key==='End'?buckets.length-1:Math.max(0,Math.min(buckets.length-1,(old ?? buckets.length-1)+(e.key==='ArrowLeft'?-1:1))));}}}>
          <defs><pattern id={pattern} width="6" height="6" patternUnits="userSpaceOnUse"><path d="M-1,1 L1,-1 M0,6 L6,0 M5,7 L7,5" stroke="currentColor" strokeWidth="1" /></pattern></defs>
          {firstFuture>=0&&<rect className="energy-history-future" x={x(firstFuture)-slot/2} y={pad.top} width={(buckets.length-firstFuture)*slot} height={height-pad.bottom-pad.top}><title>Még hátralévő órák</title></rect>}
          {[0,.25,.5,.75,1].map(f=><g key={f}><line className="energy-history-grid" x1={pad.left} x2={width-pad.right} y1={y(max*f)} y2={y(max*f)} />
            <text x={pad.left-9} y={y(max*f)+4} textAnchor="end">{(max*f).toLocaleString('hu-HU',{maximumFractionDigits:2})}</text></g>)}
          <text x={pad.left} y={13}>kWh</text>
          {buckets.map((b,i)=>{let base=0;return <g key={b.ts}>
            {b.segments.map(({series:s,value})=>{if(value===null||value===0)return null;const previous=base;base+=value;return <rect key={s.id} x={x(i)-slot*.34} y={y(base)} width={slot*.68} height={Math.max(.5,y(previous)-y(base))} fill={colors.get(s.id)}><title>{s.label} · {clock(b.ts)} · {format(value)}{b.in_progress?' · folyamatban':''}</title></rect>;})}
            {b.consumption.partial && <rect className="energy-history-gap" x={x(i)-slot*.34} y={height-pad.bottom-5} width={slot*.68} height={5} fill={`url(#${pattern})`} />}
            {(i%3===0||(window!=='day'&&i===buckets.length-1))&&<text x={window==='day'?x(i)-slot/2:x(i)} y={height-17} textAnchor="middle">{clock(b.ts)}{b.in_progress?'*':''}</text>}
          </g>;})}
          {window==='day'&&<text x={width-pad.right} y={height-17} textAnchor="end">24:00</text>}
          {lines.map(line=><g key={line.key}>
            <path className={`energy-history-line energy-history-${line.key}`} style={{stroke:energyLineColors[line.key]}} d={energyLinePath(buckets,x,y,line.key)} />
            {buckets.filter(b=>b[line.key].value!==null).map(b=><circle key={b.ts}
              className={`energy-history-line-point energy-history-${line.key}-point ${b[line.key].partial?'partial':''}`}
              style={{stroke:energyLineColors[line.key],fill:b[line.key].partial?'var(--surface)':energyLineColors[line.key]}}
              cx={x(b.index)} cy={y(b[line.key].value)} r={b[line.key].partial?3:2}>
              <title>{line.label} · {clock(b.ts)} · {format(b[line.key].value)}{b.in_progress?' · folyamatban':b[line.key].partial?' · részleges':''}</title>
            </circle>)}
          </g>)}
          {chosen&&<line className="energy-history-cursor" x1={x(chosen.index)} x2={x(chosen.index)} y1={pad.top} y2={height-pad.bottom} />}
        </svg>
      </div>
      {chosen?.future ? <p className="energy-history-hint" role="status">{stamp(chosen.ts)} – {clock(chosen.end)} · Még nem telt el, nincs mérési adat.</p> : chosen ? <div className="energy-history-detail" role="status"><div className="energy-history-detail-head"><strong>{stamp(chosen.ts)} – {clock(chosen.end)}{chosen.in_progress?' · folyamatban':''}</strong>
        <span>Kijelölt összeg: {format(chosen.consumption.value)}{chosen.consumption.partial?' · részleges':''}</span>
        {lines.map(line=><span key={line.key} style={{color:energyLineColors[line.key]}}>{line.label}: {format(chosen[line.key].value)}{chosen[line.key].partial?' · részleges':''}</span>)}</div>
        <div className="energy-history-hour-values">{chosen.segments.map(({series:s,value,coverage})=><span key={s.id}><i style={{background:colors.get(s.id)}} />{s.label}<strong>{format(value)}</strong>{coverage<.99&&<small>{Math.round(coverage*60)} perc lefedett idő</small>}</span>)}</div></div>
        : <p className="energy-history-hint">Mutass egy órára vagy koppints az oszlopra a fogyasztók részleteihez.</p>}
      <fieldset className="energy-history-legend"><legend>Mutatott fogyasztók, termelés és hálózati energia</legend>
        {series.map(s=><label key={s.id}><input type="checkbox" checked={!hidden.has(s.id)} onChange={()=>toggle(s.id)} /><i style={{background:energyLineColors[s.role]||colors.get(s.id)}} /><span>{s.label}</span><small>{format(s.total_kwh)}</small></label>)}
      </fieldset>
      <p className="energy-history-footnote">Az oszlopok a kijelölt, külön mért fogyasztók összegét mutatják. A P1-görbék a hálózati vételezést és visszatáplálást jelzik a villanyóra számlálókülönbségeiből. A hálózati egyenleg visszatáplálás − vételezés: a plusz visszatáplálási, a mínusz vételezési többlet. A részösszegek a megfigyelt adatokból számolnak. A ház és a hálózat mérlegéhez teljes közös lefedettség és igazolt mérési eredet szükséges; a házhoz ismert topológia is kell. A görbék elrejtése ezeket a mérlegeket nem módosítja. Az órás bontás becsült; adatkimaradásnál megszakad a görbe. A satírozás hiányos fogyasztási adatot, az üres pont részleges órát jelöl. A *-gal jelölt oszlop az aktuális óra eddig mért energiája; 30 másodpercenként frissül.</p>
    </>}
  </section>;
}

export default function EnergyHistory() {
  const [window, setWindow] = useState('day');
  const {data,loading,error,refresh}=usePolledContext(`/api/power-wall/energy-history?refresh=1&window=${window}`,{intervalMs:30000});
  const monitor=usePolledContext('/api/power-wall/energy-monitor',{intervalMs:30000});
  const saldo=usePolledContext('/api/utility/saldo?refresh=1',{intervalMs:window==='day'?30000:0,refreshOnMount:window==='day'});
  const matchingData = data && (data.window || 'rolling') === window ? data : null;
  return <><EnergyMonitor data={monitor.data} error={monitor.error}/><details><summary>Igazolt fizikai mérleg és mérési diagnosztika</summary><EnergySiteBalance/></details><EnergyHistoryChart data={matchingData} loading={loading || Boolean(data&&!matchingData)} error={error} onRefresh={()=>{refresh();if(window==='day')saldo.refresh();}} window={window} onWindowChange={setWindow} saldo={saldo.data} saldoError={saldo.error} monitor={monitor.data} /></>;
}
