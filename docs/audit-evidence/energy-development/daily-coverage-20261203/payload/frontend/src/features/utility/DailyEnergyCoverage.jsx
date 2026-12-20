import React,{useEffect,useRef,useState} from 'react';
import {api} from '../../apiClient';
import {DAILY_STATES,checkedDailyCoverage,dailyEnergy,dailyCoverageHours,dailyIssue} from './dailyCoverageModel.mjs';
import {timeLabel} from './energyWorkbenchModel.mjs';
export default function DailyEnergyCoverage({request=api}){
 const [report,setReport]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const active=useRef(null),generation=useRef(0),lock=useRef(false);
 useEffect(()=>()=>{generation.current++;active.current?.abort();},[]);
 async function load(source=report?.source_id,days=report?.period.days||7){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');const token=++generation.current,controller=new AbortController();active.current=controller;
  try{
   const query=new URLSearchParams({days:String(days)});if(source)query.set('source',source);
   const data=await request('/api/energy-workbench/daily-coverage?'+query,{cache:'no-store',credentials:'same-origin',skipContextRefresh:true,signal:controller.signal,timeoutMs:30000});
   const value=checkedDailyCoverage(data);if(generation.current===token)setReport(value);
  }catch{if(generation.current===token)setError('A mentett napi adatok most nem olvashatók. Próbáld újra.');}
  finally{if(generation.current===token){lock.current=false;setBusy(false);}}
 }
 return <details aria-label="Mentett napi P1-adatok" onToggle={event=>{if(event.currentTarget.open&&!report&&!busy)load();}}>
  <summary>Mentett napi P1-adatok és lefedettség</summary>
  <p>A napok UTC szerint értendők. Az ismert kWh-értékek a lefedett szakaszok összegei; a teljes napi elszámoláshoz teljes lefedettség szükséges.</p>
  <button className="btn" type="button" disabled={busy} onClick={()=>load()}>Mentett napok frissítése</button>
  {busy&&<p role="status">Mentett napok betöltése…</p>}{error&&<p role="alert">{error}</p>}
  {report&&<>
   <label>Mentett mérési forrás <select aria-label="Mentett mérési forrás" value={report.source_id} disabled={busy} onChange={event=>load(event.target.value)}>{report.source_options.map(source=><option key={source} value={source}>{source}</option>)}</select></label>
   <label>Vizsgált napok <select aria-label="Vizsgált napok" value={report.period.days} disabled={busy} onChange={event=>load(report.source_id,Number(event.target.value))}>{[7,14,31].map(days=><option key={days} value={days}>{days} lezárt UTC-nap</option>)}</select></label>
   <p>Frissítve: {timeLabel(report.generated_at)} · teljes: {report.summary.complete}, részleges: {report.summary.partial}, hiányzó: {report.summary.missing}.</p>
   {!!(report.summary.ambiguous+report.summary.invalid)&&<p role="status">Ellenőrzést igénylő napok: {report.summary.ambiguous+report.summary.invalid}. Ezekhez nincs kiválasztott energiaérték.</p>}
   <div className="energy-workbench-scroll"><table aria-label="Mentett napok lefedettsége"><thead><tr><th>UTC-nap</th><th>Állapot</th><th>Lefedett idő</th><th>Ismert vételezés</th><th>Ismert visszatáplálás</th><th>Jelzések</th></tr></thead>
   <tbody>{report.days.map(day=><tr key={day.day}><td>{day.day}</td><td>{DAILY_STATES[day.state]}</td><td>{dailyCoverageHours(day)}</td><td>{dailyEnergy(day.known_import_kwh)}</td><td>{dailyEnergy(day.known_export_kwh)}</td><td>{day.issues&&Object.entries(day.issues).map(([key,count])=><div key={key}>{dailyIssue(key)}: {count}</div>)}{day.variants>1&&<div>{day.variants} mentett változat</div>}{day.boundary_edges_excluded>0&&<div>Napkezdetet átlépő szakasz kihagyva</div>}</td></tr>)}</tbody></table></div>
  </>}
 </details>;
}
