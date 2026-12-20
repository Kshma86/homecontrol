import React from 'react';
import {energyMonitorModel} from './energyMonitorModel.mjs';
const stamp=value=>new Date(value*1000).toLocaleString('hu-HU',{timeZone:'Europe/Budapest',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
const energy=value=>value===null?'Nincs adat':`≈ ${value.toLocaleString('hu-HU',{maximumFractionDigits:3})} kWh`;
const ratio=value=>value===null?'Nincs adat':`≈ ${(value*100).toLocaleString('hu-HU',{maximumFractionDigits:1})}%`;
export default function EnergyMonitor({data,error=''}) {
  const model=energyMonitorModel(data);
  const states={disabled:'A becsült mérleg még nincs beállítva.',binding_unavailable:'A beállított inverter nem érhető el egyértelműen.',sample_limit_exceeded:'A napi minták száma meghaladja a számítási korlátot.',inconsistent_counters:'A közös számlálóadatok ellentmondásosak; házfogyasztást nem mutatunk.'};
  return <section className="panel energy-history energy-monitor" aria-label="Becsült közös energiamérleg">
    <div className="panel-head"><div><h2>Közös energiamérleg · becsült / részleges</h2><p>A mai nap legutóbbi folyamatos közös megfigyelési időszaka</p></div></div>
    <p className="energy-history-notice">A felhős Growatt-adatok fizikai mérési ideje és eredete még nem igazolt. A P1 és a Growatt fogadási idejéből számolt becslés; a szigorú fizikai ellenőrzés külön megmarad.</p>
    {error&&<p role="status">A becsült mérleg frissítése késik.</p>}
    {!model?<p role="status">{states[data?.state]||'Még nincs friss, közösen lefedett megfigyelési időszak.'}</p>:<>
      <p>Megfigyelt időszak: {stamp(model.period.start)} – {stamp(model.period.end)} · részleges</p>
      {model.stale&&<p role="status">Régebbi megfigyelési szakasz; az utolsó közös adat több mint kétórás.</p>}
      <div className="energy-history-summary">
        <span>Ház becsült fogyasztása<strong>{energy(model.house)}</strong></span>
        <span>Helyben használt termelés<strong>{energy(model.own)}</strong></span>
        <span>Önfogyasztási arány<strong>{ratio(model.consumptionRatio)}</strong></span>
        <span>Önellátási arány<strong>{ratio(model.sufficiencyRatio)}</strong></span>
        <span>Hálózati egyenleg · export − import<strong>{energy(model.grid)}</strong></span>
      </div>
      <p>Ugyanebben az időszakban: termelés {energy(model.channels.production)}, vételezés {energy(model.channels.grid_import)}, visszatáplálás {energy(model.channels.grid_export)}.</p>
      {model.own===null&&<p>Az önfogyasztási arányokhoz a részadatok nem következetesek.</p>}
    </>}
    <p className="energy-history-footnote">Ház = termelés + vételezés − visszatáplálás, akkumulátor nélküli beállítással. A számlálók közötti időbeli elosztás becsült. Az adatkimaradásokon és számláló-visszaállásokon nem hidalunk át. Ez a részidőszak nem teljes napi fogyasztás, és nem igazolt fizikai vagy elszámolási mérleg.</p>
  </section>;
}
