import EnergyReadiness from "./EnergyReadiness.jsx";
import React, {useState} from 'react';
import {usePolledContext} from '../../apiClient';
import {energySiteModel,ratioText} from './energySiteModel.mjs';
import {balanceReasonText} from './energyBalance.mjs';

const energy = value => value === null ? 'Nincs adat' : `${value.toLocaleString('hu-HU',{maximumFractionDigits:3})} kWh`;
const stamp = value => new Date(value*1000).toLocaleString('hu-HU',{timeZone:'Europe/Budapest',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
const periodText = period => period ? `${stamp(period.start)} – ${stamp(period.end)} · ${period.partial ? 'Közösen mért részidőszak' : 'Teljes kért időszak'}` : 'Még nincs közösen lefedett mérési időszak.';

export function EnergySiteBalanceContent({data,error='',window='day',onWindowChange}) {
  const model=energySiteModel(data);
  const stateText={disabled:'A közös mérési adatút még nincs bekapcsolva.',unconfigured:'A mérési határ és a források még nincsenek beállítva.',
    insufficient_evidence:'A közös mérleghez még nincs elegendő igazolt mérési adat.',
    aggregate_incomplete:'A történeti összesítés még hiányos; az érintett mérési sorozat nem ad mérleget.',
    aggregate_rebuild_required:'Késve érkezett minta miatt az érintett történeti összesítést újra kell építeni.',
    aggregate_limit_exceeded:'Az összesített időszak meghaladja a lekérdezési korlátot.',
    sample_limit_exceeded:'Ehhez az időszakhoz túl sok nyers minta tartozik. A teljes mérleg összesített adatokkal lesz elérhető.'}[data?.state];
  return <section className="panel energy-history" aria-label="Közös mérési időszak energiamérlege">
    <div className="panel-head"><div><h2>Közös energiamérleg</h2>
      <p className="energy-history-subtitle">{data?.configuration ? `Mérési határ: ${data.configuration.boundary_id} · változat: ${data.configuration.revision}` : 'Konfigurált mérési határ és igazolt eredet alapján'}</p></div>
      <label>Időszak<select aria-label="Közös energiamérleg időszaka" value={window} onChange={e=>onWindowChange?.(e.target.value)}>
        <option value="day">Mai nap</option><option value="month">Aktuális hónap</option><option value="year">Aktuális év</option>
      </select></label></div>
    {error && <p className="energy-history-notice" role="status">Az energiamérleg frissítése nem sikerült; az utolsó lekért időszak látható.</p>}
    {stateText && <p className="energy-history-notice" role="status">{stateText}</p>}
    {data?.aggregation?.source === 'hour_rollup' && <p className="energy-history-notice">Órás történeti összesítés · az aktuális UTC-óra még nincs benne. A minőségjelzés az aktuális konfiguráció feldolgozott mintáira vonatkozik.</p>}
    <p>{periodText(model.housePeriod)}</p>
    <div className="energy-history-summary">
      <span>Ház fogyasztása<strong>{energy(model.house.house_kwh)}</strong></span>
      <span>Helyben használt termelés<strong>{energy(model.house.self_consumption_kwh)}</strong></span>
      <span>Önfogyasztási arány<strong>{ratioText(model.house.self_consumption_ratio)}</strong></span>
      <span>Önellátási arány<strong>{ratioText(model.house.self_sufficiency_ratio)}</strong></span>
    </div>
    {model.house.house_reason && <p>{balanceReasonText(model.house.house_reason)}</p>}
    {model.house.ratio_reason && model.house.ratio_reason !== model.house.house_reason && <p>{balanceReasonText(model.house.ratio_reason)}</p>}
    <p>Hálózati egyenleg: <strong>{energy(model.grid.grid_balance_kwh)}</strong> · export − import</p>
    <p>{periodText(model.gridPeriod)}</p>
    {Object.values(data?.quality || {}).some(q=>q.unknown_origin>0 || q.unknown_time>0) &&
      <p className="energy-history-notice">Ismeretlen eredetű vagy fizikai mérésidő nélküli minták nem kerülnek a közös mérlegbe.</p>}
    <EnergyReadiness/>
    <p className="energy-history-footnote">A mérleg a legutóbbi folyamatos közös mérési szakaszra vonatkozik. A részek között elosztott energia becsült. A hálózat és a ház lefedett időszaka eltérhet; részidőszakból nem készül teljes napi, havi vagy éves állítás.</p>
  </section>;
}

export default function EnergySiteBalance() {
  const [window,setWindow]=useState('day');
  const {data,error}=usePolledContext(`/api/power-wall/energy-balance?window=${window}`,{intervalMs:60000});
  return <EnergySiteBalanceContent data={data?.window === window ? data : null} error={error} window={window} onWindowChange={setWindow}/>;
}
