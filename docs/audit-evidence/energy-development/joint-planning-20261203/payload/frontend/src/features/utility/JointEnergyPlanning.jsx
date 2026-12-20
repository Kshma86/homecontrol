import React,{useEffect,useRef,useState} from 'react';
import {api} from '../../apiClient';
import {BASE,checkedForecast,quantity,timeLabel,requiredInput} from './energyWorkbenchModel.mjs';
import {checkedJoint} from './jointPlanningModel.mjs';

export default function JointEnergyPlanning({profiles,request=api}){
 const [first,setFirst]=useState(''),[second,setSecond]=useState(''),[result,setResult]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const active=useRef(null),generation=useRef(0),lock=useRef(false);
 useEffect(()=>()=>{generation.current++;active.current?.abort();},[]);
 function choose(set,value){if(lock.current)return;set(value);setResult(null);setError('');}
 async function calculate(){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setResult(null);
  const token=++generation.current,controller=new AbortController();active.current=controller;
  const send=(path,options={})=>request(path,{cache:'no-store',credentials:'same-origin',skipContextRefresh:true,signal:controller.signal,timeoutMs:30000,
   headers:{'Content-Type':'application/json','X-HC-Constraint-Editor':'1'},...options});
  try{
   const ids=[Number(first),Number(second)];
   const [raw,...consumers]=await Promise.all([send(BASE+'/forecast'),...ids.map(id=>send(`${BASE}/consumers/${id}`))]);
   const forecast=checkedForecast(raw);
   if(consumers.some(c=>!c.draft))throw new Error('draft_required');
   const value=await send(BASE+'/joint/simulate',{method:'POST',body:JSON.stringify({forecast_sha256:forecast.forecast_sha256,
    consumers:ids.map((entity_id,i)=>({entity_id,revision:consumers[i].draft.revision}))})});
   const checked=checkedJoint(value,ids,forecast.forecast_sha256);if(generation.current===token)setResult(checked);
  }catch(e){if(generation.current===token)setError(e.message==='draft_required'?'Mindkét fogyasztóhoz ments előbb teljesítményt, futásidőt és időablakot a fogyasztói beállításoknál.':'A közös számítás nem sikerült. Ellenőrizd a mentett feladatokat, és számolj újra.');}
  finally{if(generation.current===token){setBusy(false);lock.current=false;}}
 }
 const name=id=>profiles.find(p=>p.entity_id===id)?.name||String(id);
 return <details aria-label="Két fogyasztó közös energiatervezése"><summary>Két fogyasztó közös energiatervezése</summary>
  <p>A két mentett feladat közösen használja a becsült hálózati többletet. A számítás a feladatok saját időablakát használja; a meglévő automatika és a kézi állapot változatlan.</p>
  <p>Előbb külön mentsd mindkét fogyasztó teljesítményét, futásidejét és időablakát a fenti beállításoknál.</p>
  {[[first,setFirst,'Első közösen tervezett fogyasztó'],[second,setSecond,'Második közösen tervezett fogyasztó']].map(([value,set,label])=><label key={label}>{label}<select aria-label={label} value={value} disabled={busy} onChange={e=>choose(set,e.target.value)}><option value="">Válassz fogyasztót</option>{profiles.map(p=><option key={p.entity_id} value={p.entity_id}>{p.name}{p.location?` · ${p.location}`:''}</option>)}</select></label>)}
  {first&&first===second&&<p role="alert">Két különböző fogyasztót válassz.</p>}
  <button className="btn" type="button" disabled={busy||!first||!second||first===second} onClick={calculate}>Közös futási terv számítása</button>
  {busy&&<p role="status">A megengedett időpontpárok összehasonlítása…</p>}{error&&<p role="alert">{error}</p>}
  {result&&<div aria-label="Közös tervezés eredménye"><h3>{result.status==='ready'?'Közös számítási javaslat':'Még nincs közös javaslat'}</h3>
   {result.status==='ready'?<>
    <p>{result.scenarios_checked} időpontpár összevetve. Mindkét feladat futásideje és teljesítménye azonos az összehasonlított változatokban.</p>
    <div className="energy-workbench-scroll"><table aria-label="Két fogyasztó közös futási terve"><thead><tr><th>Fogyasztó</th><th>Első megengedett indulás</th><th>Közösen javasolt futás</th></tr></thead><tbody>{result.recommended.runs.map((run,i)=><tr key={run.entity_id}><td>{name(run.entity_id)}</td><td>{timeLabel(result.baseline.runs[i].start)}</td><td>{timeLabel(run.start)} – {timeLabel(run.end)}</td></tr>)}</tbody></table></div>
    <p>Két feladat becsült energiája: {quantity(result.recommended.load_kwh)}.</p>
    <p>Becsült többletvételezés: első indulásokkal {quantity(result.baseline.additional_import_kwh)}, közös javaslattal {quantity(result.recommended.additional_import_kwh)}.</p>
    <p>Elmaradó visszatáplálás a közös javaslatnál: {quantity(result.recommended.lost_export_kwh)}. Ugyanazt a többletet egyszer használjuk fel.</p>
    <p>A nagyobb teljesítménybecslésekkel számolt többletvételezés: {quantity(result.recommended.high_power_additional_import_kwh)}. Egyidejű hozzáadott teljesítmény: {quantity(result.recommended.peak_additional_w,'W')}.</p>
   </>:<ul>{result.consumers.filter(c=>c.status!=='ready').map(c=><li key={c.entity_id}>{name(c.entity_id)}: {[...new Set((c.reasons||[]).map(requiredInput))].join(' ')}</li>)}</ul>}
  </div>}
  <p>Ez csak két feltételezett többletterhelés számítása. A fogyasztók történeti alapból nincsenek külön kivonva; megtakarítást, fázisterhelhetőséget vagy biztonságos fizikai indítást nem igazol. Nem kapcsol, nem hoz létre időzítést, és nem ment automatikusan ajánlást.</p>
 </details>;
}
