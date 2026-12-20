import React,{useEffect,useRef,useState} from 'react';
import {api} from '../../apiClient';
import {checkedObservation,observationStates,observationLabel,observationIssue} from './recommendationObservationModel.mjs';
import {BASE,quantity,timeLabel} from './energyWorkbenchModel.mjs';
export default function RecommendationObservation({entityId,recommendationSha,request=api}){
 const [report,setReport]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const generation=useRef(0),active=useRef(null),lock=useRef(false);
 useEffect(()=>()=>{generation.current++;active.current?.abort();},[]);
 async function load(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');const token=++generation.current,controller=new AbortController();active.current=controller;
  try{const data=await request(`${BASE}/consumers/${entityId}/recommendations/${recommendationSha}/observation`,{cache:'no-store',credentials:'same-origin',skipContextRefresh:true,signal:controller.signal,timeoutMs:30000});const value=checkedObservation(data,entityId,recommendationSha);if(generation.current===token)setReport(value);}
  catch{if(generation.current===token)setError('A visszamérés most nem olvasható. Próbáld újra.');}
  finally{if(generation.current===token){lock.current=false;setBusy(false);}}
 }
 return <details aria-label="Ajánlott időszak megfigyelt fogyasztása" onToggle={e=>{if(e.currentTarget.open&&!report&&!busy)load();}}>
  <summary>Megfigyelt fogyasztás az ajánlott időszakban</summary>
  <p>Az eszköz teljes fogyasztása az adott időszakban. A tervezett feladat külön fogyasztását és megtakarítását ez nem igazolja.</p>
  <button className="btn" type="button" disabled={busy} onClick={load}>Visszamérés frissítése</button>
  {busy&&<p role="status">Megfigyelés betöltése…</p>}{error&&<p role="alert">{error}</p>}
  {report&&<>
   <p>Ajánlott időszak: {timeLabel(report.period.start)} – {timeLabel(report.period.end)}. Frissítve: {timeLabel(report.generated_at)}.</p>
   <p>Mentéskori feladatbecslés: {quantity(report.expected_task_energy_kwh)}.</p>
   {!report.period_complete&&<p role="status">Az ajánlott időszak még nem zárult le. Utána frissítsd a visszamérést.</p>}
   {report.channels.map(channel=><div key={channel.metric_key} aria-label={observationLabel(channel.metric_key)}>
    <h4>{observationLabel(channel.metric_key)}</h4><p>{observationStates[channel.state]} · ismert fogyasztás: {quantity(channel.known_energy_kwh)}.</p>
    <p>Lefedett idő: {(channel.covered_seconds/60).toLocaleString('hu-HU',{maximumFractionDigits:2})} perc · {channel.rows} minta.</p>
    {channel.metric_key==='power_w_integrated_kwh'&&<p>Csak a mentett, érvényes mintapárok közötti időből számolunk; legfeljebb 60 másodperces mintaközzel. A hiányzó széleket nem töltjük fel.</p>}
    {!!channel.issues.length&&<ul>{channel.issues.map(key=><li key={key}>{observationIssue(key)}</li>)}</ul>}
   </div>)}
   <p>A számlálókat és a mentett teljesítménymintákból számolt becslést külön mutatjuk; nem adjuk össze őket. Igazolt megtakarítás és forintérték nincs.</p>
  </>}
 </details>;
}
