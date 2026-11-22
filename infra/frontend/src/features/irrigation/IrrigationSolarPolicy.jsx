import React,{useState} from 'react';
import {api} from '../../apiClient';
import {defaults,limits,policyLabels,readSolarPolicy,validateSettings,legacySettings,requestConfirmed} from './irrigationSolarPolicy.mjs';
const fields=[['max_charge_current_ma','Indítás: töltőáram legfeljebb [A]',1000],['min_pv_voltage_mv','Napelemfeszültség legalább [V]',1000],['start_battery_voltage_mv','Indítási akkufeszültség [V]',1000],['stop_battery_voltage_mv','Leállítási akkufeszültség [V]',1000],['max_solar_age_s','Solar-adat legnagyobb kora [s]',1],['start_confirm_s','Indítási feltétel tartóssága [s]',1],['run_limit_s','Auto futáskorlát [perc]',60],['cooldown_s','Auto pihenőidő [perc]',60]];
export default function IrrigationSolarPolicy({live,nowMs,legacyConfig,reload,setToast}){
 const policy=readSolarPolicy(live,nowMs),[draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[request,setRequest]=useState(null);
 const settings=policy.settings||defaults;
 const toDisplay=cfg=>({...cfg,...Object.fromEntries(fields.map(([key,,scale])=>[key,cfg[key]/scale]))});
 const values=draft||toDisplay(settings);
 const change=(key,value)=>setDraft({...values,[key]:value});
 async function send(name){
  setBusy(true);
  try{
   let expected;
   if(name==='solar_policy_set')expected=validateSettings({...values,...Object.fromEntries(fields.map(([key,,scale])=>[key,values[key]===''?NaN:(Math.abs(Number(values[key])*scale-Math.round(Number(values[key])*scale))<1e-6?Math.round(Number(values[key])*scale):Number(values[key])*scale)]))});
   const result=await api(name==='solar_policy_get'?'/api/irrigation/command':'/api/irrigation/solar-pump/config',{method:name==='solar_policy_get'?'POST':'PUT',body:JSON.stringify(expected||{name})});
   setRequest({name,id:result.request_id,boot:policy.gateway_boot_id||live?.topics?.esp_diag?.json?.boot_id,settings:expected,startedMs:Date.now()});
   setToast('Kérés elküldve; ESP-visszaolvasásra vár.');await reload();
  }catch(error){setToast(error.message);}finally{setBusy(false);}
 }
 const confirmed=requestConfirmed(policy,request);
 return <article className="panel">
  <div className="panel-head"><h2>Akkukímélő Auto tartálytöltés</h2><span>{policyLabels[policy.reason]}</span></div>
  <div className="decision-grid">
   <div><span>ESP Auto-engedély</span><strong>{!policy.known?'—':policy.permission?'Engedélyezett':'Tiltva / várakozik'}</strong></div>
   <div><span>Megfigyelt Auto futás</span><strong>{policy.known?(policy.run_elapsed_s/60).toFixed(1)+' perc':'—'}</strong></div>
   <div><span>Hátralévő szünet / ellenőrzés</span><strong>{policy.known?`${policy.cooldown_remaining_s} / ${policy.qualify_remaining_s} s`:'—'}</strong></div>
   <div><span>ESP-beállítás mentése</span><strong>{!policy.known?'—':policy.settings_persisted?'Tartósan mentve':'Alapérték, még nincs mentve'}</strong></div>
  </div>
  <p>Az ESP helyben engedélyezi az Auto töltést. A tényleges pumpaindítást a Nano szintérzékelői és védelmei határozzák meg. A Manual módot és a Winter tiltását ez a szabály nem módosítja.</p>
  <p>A töltőáram az indítást korlátozza; futás közben a kisebb leállítási akkufeszültség és a napelemfeszültség számít. Hiányzó vagy elavult solar-adatnál a Nano saját védelmei maradnak mérvadók. A futáskorlát és a szünet ilyenkor is érvényes.</p>
  <p>A pihenőidő a Nano által visszajelzett Auto leállás után indul. A Nano saját maximális futásideje előbb is leállíthat. Bekapcsolt cikluskorlátnál az ESP újraindítása teljes pihenőidővel kezd.</p>
  {request&&<p role="status">{confirmed?(request.name==='solar_policy_get'?'Az ESP friss adatai megérkeztek.':'A beállítás tartós mentését az ESP visszaolvasása igazolta.'):nowMs-request.startedMs>20000?'A kérés eredménye ismeretlen; kérj friss adatot.':'Elküldve; friss ESP-visszaigazolásra vár.'}</p>}
  <div className="form-grid">
   <label>Akkukímélő szabály engedélyezése <input type="checkbox" checked={values.enabled} onChange={e=>change('enabled',e.target.checked)}/></label>
   <label>Auto futáskorlát és szünet <input type="checkbox" checked={values.cycle_enabled} onChange={e=>change('cycle_enabled',e.target.checked)}/></label>
   {fields.map(([key,label,scale])=><label key={key}>{label}<input type="number" min={limits[key][0]/scale} max={limits[key][1]/scale} step={1/scale} value={values[key]} onChange={e=>change(key,e.target.value)}/></label>)}
  </div>
  <div className="actions">
   <button disabled={busy||!policy.known} onClick={()=>send('solar_policy_set')}>Beállítás mentése az ESP-be</button>
   <button disabled={busy} onClick={()=>send('solar_policy_get')}>Friss ESP-adat</button>
   <button disabled={busy||!legacyConfig} onClick={()=>{try{setDraft(toDisplay(legacySettings(legacyConfig)));}catch(error){setToast(error.message);}}}>Korábbi HC-értékek betöltése az űrlapba</button>
   <button disabled={busy||!draft} onClick={()=>setDraft(null)}>Szerkesztés elvetése</button>
  </div>
  <small>{!policy.known?'A mentéshez friss, támogatott ESP-adat kell (2.8-S10b). ':''}A betöltés csak az űrlapot tölti ki; a mentés küldi el a beállításokat. A HC újraindítása nem írja felül az ESP-t. Tényleges solar-frissességhatár: {policy.known?policy.effective_max_solar_age_ms/1000+' s':'—'}.</small>
 </article>;
}
