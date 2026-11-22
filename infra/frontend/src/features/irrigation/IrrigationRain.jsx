import React,{useState} from 'react';
import {readRain,rainStateLabels} from './irrigationRain.mjs';
import {api} from '../../apiClient';

export default function IrrigationRain({live,history,nowMs,reload,setToast}){
 const rain=readRain(live,nowMs),[draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[request,setRequest]=useState(null);
 const values=draft||{enabled:rain.enabled===true,debounce_ms:rain.debounce_ms??300,mm_per_tip:(rain.calibration_nm_per_tip??356500)/1e6};
 const change=(key,value)=>setDraft({...values,[key]:value});
 async function send(name){
  setBusy(true);
  try{
   const body={name};
   if(name==='rain_config')Object.assign(body,{enabled:values.enabled,debounce_ms:Number(values.debounce_ms),calibration_nm_per_tip:Math.round(Number(values.mm_per_tip)*1e6)});
   const result=await api('/api/irrigation/command',{method:'POST',body:JSON.stringify(body)});
   setRequest({id:result.request_id,name,startedMs:Date.now()});setDraft(null);setToast('Esőmérőkérés elküldve; ESP-visszaolvasásra vár.');await reload();
  }catch(error){setToast(error.message);}finally{setBusy(false);}
 }
 const match=rain.known&&request?.id===rain.last_request_id;
 const confirmed=match&&(request.name!=='rain_config'||rain.settings_persisted===true);
 const mm=value=>Number.isFinite(Number(value))?Number(value).toFixed(3)+' mm':'—';
 return <article className="panel">
  <div className="panel-head"><h2>Esőmennyiség – billenőkanalas mérő</h2><span>{rainStateLabels[rain.state]}</span></div>
  <div className="decision-grid">
   <div><span>Csapadék az aktuális szakaszban</span><strong>{rain.valid?mm(rain.amount_mm):'—'}</strong></div>
   <div><span>Elfogadott / nyers / szűrt impulzus</span><strong>{rain.valid?`${rain.accepted_count} / ${rain.raw_count} / ${rain.filtered_count}`:'—'}</strong></div>
   <div><span>Adat kora</span><strong>{rain.known?rain.ageSec.toFixed(0)+' s':'—'}</strong></div>
   <div><span>HC-ban rögzített összeg</span><strong>{history?.measured_segment_count>0?mm(history.total_observed_mm):'—'}</strong></div>
  </div>
  <p>{rain.known&&!rain.enabled?'A mérő még nincs bekapcsolva. Bekötésig maradjon kikapcsolva; ez nem nulla csapadékmérés.':'A beállítás bekapcsolása után a mérő önállóan számol, HC- és hálózati kapcsolat nélkül is.'}</p>
  <p>Újraindítás, nullázás vagy beállításváltás új mérési szakaszt kezd. A korábban tárolt adatok megmaradnak. Áramkimaradáskor a még el nem küldött impulzusok elveszhetnek; az összeg a HC-ban megfigyelt adatokra vonatkozik.</p>
  <p>A Zigbee esőérzékelő külön adatforrás. Ez az esőadat még nem vezérli az öntözést.</p>
  {request&&<p>{confirmed?request.name==='rain_config'?'Beállítás elmentése az ESP visszaolvasásával igazolva.':'Az ESP visszajelezte a kérést.':nowMs-request.startedMs>20000?'A kérés eredménye ismeretlen; kérj friss adatot.':'Elküldve; ESP-visszaolvasásra vár.'}</p>}
  <div className="form-grid">
   <label>Esőmérő engedélyezése <input type="checkbox" checked={values.enabled} onChange={e=>change('enabled',e.target.checked)}/></label>
   <label>Impulzusszűrés [ms]<input type="number" min="50" max="5000" value={values.debounce_ms} onChange={e=>change('debounce_ms',e.target.value)}/></label>
   <label>Kalibráció [mm/billenés]<input type="number" min="0.01" max="2" step="0.000001" value={values.mm_per_tip} onChange={e=>change('mm_per_tip',e.target.value)}/></label>
  </div>
  <div className="actions">
   <button disabled={busy||!rain.known} onClick={()=>send('rain_config')}>Beállítás mentése</button>
   <button disabled={busy} onClick={()=>send('rain_get')}>Friss adat</button>
   <button disabled={busy||!rain.known} onClick={()=>send('rain_new_segment')}>Új mérési szakasz</button>
  </div>
  <small>Kijelölt bemenet: GPIO25. A 0,3565 mm/billenés a megőrzött próbakalibráció.</small>
 </article>;
}
