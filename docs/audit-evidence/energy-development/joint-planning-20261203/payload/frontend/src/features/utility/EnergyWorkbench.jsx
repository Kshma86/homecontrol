import React,{useEffect,useRef,useState} from 'react';
import {api} from '../../apiClient';
import ConsumerConstraintEditor from '../powerWall/ConsumerConstraintEditor';
import DailyEnergyCoverage from './DailyEnergyCoverage';
import PlanComparison from './PlanComparison';
import RecommendationObservation from './RecommendationObservation';
import JointEnergyPlanning from './JointEnergyPlanning';
import {requestUuid} from './energyCostModel.mjs';
import {BASE,checkedForecast,forecastCoverage,quantity,timeLabel,requiredInput,sessionLabel,keyFor} from './energyWorkbenchModel.mjs';

export default function EnergyWorkbench({request=api}){
 const [dailyAvailable,setDailyAvailable]=useState(false);
 const [jointAvailable,setJointAvailable]=useState(false);
 const [observationAvailable,setObservationAvailable]=useState(false);
 const [planningOnly,setPlanningOnly]=useState(false);
 const [available,setAvailable]=useState(false),[profiles,setProfiles]=useState([]),[selected,setSelected]=useState('');
 const [forecast,setForecast]=useState(null),[consumer,setConsumer]=useState(null),[review,setReview]=useState(false),[simulation,setSimulation]=useState(null);
 const [pilot,setPilot]=useState(null),[empty,setEmpty]=useState(false),[note,setNote]=useState('');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const active=useRef(null),generation=useRef(0),lock=useRef(false),retry=useRef(null);
 const send=(url,options={})=>request(url,{cache:'no-store',credentials:'same-origin',skipContextRefresh:true,timeoutMs:30000,
  headers:{'Content-Type':'application/json','X-HC-Constraint-Editor':'1'},...options});
 useEffect(()=>{
  const controller=new AbortController();let alive=true;
  send(BASE+'/capabilities',{signal:controller.signal}).then(async cap=>{
   if(!alive||cap?.available!==true)return;
   setDailyAvailable(cap.daily_coverage===true);setJointAvailable(cap.joint_simulation===true);
   const data=await send('/api/power-wall/consumer-profiles',{signal:controller.signal});
   if(alive){setObservationAvailable(cap.recommendation_observation===true);setPlanningOnly(cap.planning_only===true);setAvailable(true);setProfiles(data.profiles||[]);}
   const state=await send(BASE+'/pilot',{signal:controller.signal});if(alive&&state.available)setPilot(state.pilot);
  }).catch(()=>{});
  return ()=>{alive=false;controller.abort();generation.current++;active.current?.abort();};
 },[]);
 useEffect(()=>{
  if(!pilot?.session||['completed','blocked','cancelled','unknown','manual_takeover'].includes(pilot.session.state))return;
  const controller=new AbortController();let alive=true;
  const timer=setInterval(()=>send(BASE+'/pilot',{signal:controller.signal}).then(data=>{if(alive&&data.available)setPilot(data.pilot);}).catch(()=>{}),5000);
  return ()=>{alive=false;clearInterval(timer);controller.abort();};
 },[pilot?.session?.state]);
 async function perform(action){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');setNotice('');
  const token=++generation.current,controller=new AbortController();active.current=controller;
  try{await action((url,options={})=>send(url,{...options,signal:controller.signal}),()=>generation.current===token);}
  catch(e){if(generation.current===token)setError(e.payload?.error==='revision_conflict'?'Az adatok közben változtak. Frissíts és ellenőrizd újra.':'A művelet nem sikerült. Frissítsd az adatokat, és ellenőrizd a korlátokat.');}
  finally{if(generation.current===token){lock.current=false;setBusy(false);}}
 }
 async function post(send,path,body){
  const key=keyFor({path,...body});if(retry.current?.key!==key)retry.current={key,id:requestUuid()};
  const result=await send(path,{method:'POST',body:JSON.stringify({...body,request_id:retry.current.id})});
  retry.current=null;return result;
 }
 function choose(value){
  if(lock.current)return;
  setSelected(value);setConsumer(null);setSimulation(null);setReview(false);setNote('');retry.current=null;
  if(value)perform(async(send,current)=>{const data=await send(`${BASE}/consumers/${value}`);if(current())setConsumer(data);});
 }
 function refresh(){perform(async(send,current)=>{
  const f=checkedForecast(await send(BASE+'/forecast'));let c=null,p=null;
  if(selected)c=await send(`${BASE}/consumers/${selected}`);
  const status=await send(BASE+'/pilot');if(status.available)p=status.pilot;
  if(current()){setForecast(f);setConsumer(c);setPilot(p);setSimulation(null);setReview(false);setEmpty(false);}
 });}
 const revision=consumer?.history?.[0]?.revision||0;
 const recommendation=consumer?.history?.find(row=>row.kind==='recommendation')?.document||null;
 const session=consumer?.history?.find(row=>row.kind==='session')?.document||null;
 const policy=consumer?.context?.profile?.existing_policy;
 function simulate(){perform(async(send,current)=>{
  const result=await send(`${BASE}/consumers/${selected}/simulate`,{method:'POST',body:JSON.stringify({revision:consumer.draft.revision,
   forecast_sha256:forecast.forecast_sha256,reviewed_policy_sha256:consumer.readiness.policy_sha256})});
  if(current())setSimulation(result.simulation);
 });}
 function save(){perform(async(send,current)=>{
  await post(send,`${BASE}/consumers/${selected}/recommendations`,{revision:consumer.draft.revision,forecast_sha256:forecast.forecast_sha256,
   reviewed_policy_sha256:consumer.readiness.policy_sha256,expected_event_revision:revision,recommendation_sha256:simulation.recommendation_sha256});
  const c=await send(`${BASE}/consumers/${selected}`);if(current()){setConsumer(c);setSimulation(null);setNotice('Az ajánlás mentve.');}
 });}
 function sessionAction(action){perform(async(send,current)=>{
  const body={expected_event_revision:revision};if(action==='sessions')body.recommendation_sha256=recommendation.recommendation_sha256;
  await post(send,`${BASE}/consumers/${selected}/${action}`,body);
  const c=await send(`${BASE}/consumers/${selected}`);if(current())setConsumer(c);
 });}
 function outcome(){perform(async(send,current)=>{
  await post(send,`${BASE}/consumers/${selected}/outcomes`,{expected_event_revision:revision,recommendation_sha256:recommendation.recommendation_sha256,note});
  const c=await send(`${BASE}/consumers/${selected}`);if(current()){setConsumer(c);setNote('');setNotice('A megfigyelés mentve.');}
 });}
 function arm(){perform(async(send,current)=>{
  await post(send,BASE+'/pilot/arm',{channel_sha256:pilot.channel_sha256,acknowledge_empty_socket:empty});
  const data=await send(BASE+'/pilot');if(current()){setPilot(data.pilot);setEmpty(false);setNotice('A kapcsolási pilot engedélyezve. A háttérben futó vezérlő ellenőrzi a feltételeket.');}
 });}
 if(!available)return null;
 return <section className="energy-workbench" aria-label="Energiatervező">
  <h2>Energiatervező</h2>
  <p>Fogyasztói korlátok, helyi előrejelzés és összehasonlítható futási időpontok. Az ajánlás nem kapcsol eszközt.</p>
  {planningOnly&&<p role="note">Csak energiatervezés: a PC, mosógép, mosogatógép és szárítógép áramellátását ez a számítás nem kapcsolja. A kapcsolható fogyasztók, például bojlerek vezérlése külön beállítást igényel.</p>}
  {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
  <button className="btn" type="button" disabled={busy} onClick={refresh}>Adatok és előrejelzés frissítése</button>
  {forecast&&<details><summary>24 órás becslés · előző napok megfigyelései alapján</summary>
   <p>{forecast.stale?'Az előzmények elavultak vagy hiányoznak.':'Történeti becslés, időjárási modell nélkül. A bizonytalansági tartomány nem statisztikai garancia.'}</p>
   <p>Az első sor a jelenlegi óra egészének becslése; az ajánlás csak mostantól tervez futást.</p>
   {forecast.history_window&&<p>Felhasznált lezárt órák: {timeLabel(forecast.history_window.start)} – {timeLabel(forecast.history_window.end)}.</p>}
   <ul aria-label="Előrejelzés lefedettsége">{forecastCoverage(forecast).map(row=><li key={row.key}>{row.label}: {row.available}/{row.total} óra · {row.state==='complete'?'minden órára van becslés':row.state==='partial'?'részleges':'nincs használható előzmény'}</li>)}</ul>
   <p>A hiányzó óra nem nulla. A házfogyasztás közös megfigyelési időből számított becslés, nem igazolt fizikai mérleg.</p>
   <div className="energy-workbench-scroll"><table><thead><tr><th>Időpont</th><th>Termelés</th><th>Vételezés</th><th>Visszatáplálás</th><th>Házfogyasztás ≈</th></tr></thead>
    <tbody>{forecast.slots.map(row=><tr key={row.start}><td>{timeLabel(row.start)}</td>{['production','grid_import','grid_export','household'].map(key=><td key={key}>
     {quantity(row[key]?.kwh)}{row[key]&&<small> {quantity(row[key].low_kwh)} – {quantity(row[key].high_kwh)} · {row[key].samples} nap</small>}</td>)}</tr>)}</tbody>
   </table></div>
  </details>}
  <label>Tervezett fogyasztó <select aria-label="Tervezett fogyasztó" value={selected} disabled={busy} onChange={event=>choose(event.target.value)}>
   <option value="">Válassz fogyasztót</option>{profiles.map(p=><option key={p.entity_id} value={p.entity_id}>{p.name}{p.location?` · ${p.location}`:''}{p.kind==='measurement_only'?' · csak mérés':''}</option>)}
  </select></label>
  {selected&&<details><summary>Fogyasztói teljesítmény, időablak és korlátok beállítása</summary><ConsumerConstraintEditor key={selected} entityId={Number(selected)} request={request} planningOnly={planningOnly}/>
   <p>Mentés után frissítsd az Energiatervező adatait. A teljesítménybecslés nem hardveres teljesítménykorlát.</p></details>}
  {consumer&&<>
   <p>Meglévő időablak: {policy?.window_start||'nincs megadva'} – {policy?.window_end||'nincs megadva'} · Budapest szerint.</p>
   {!!consumer.context.profile.existing_automation?.length&&<p>{planningOnly?'A meglévő automatika változatlan; ez a számítás nem veszi át a vezérlést.':'Másik automatika foglalja ezt az eszközt. Az Energiatervező nem veszi át.'}</p>}
   {!planningOnly&&<label><input type="checkbox" checked={review} disabled={busy} onChange={e=>{setReview(e.target.checked);setSimulation(null);}}/>Átnéztem az eszköz jelenlegi időablakát és korlátait.</label>}
   {!!consumer.readiness.missing?.filter(c=>c!=='policy_review_required').length&&<ul>{[...new Set(consumer.readiness.missing.filter(c=>c!=='policy_review_required').map(requiredInput))].map(text=><li key={text}>{text}</li>)}</ul>}
   <button className="btn" disabled={busy||!forecast||!consumer.draft||(!planningOnly&&!review)} onClick={simulate}>Futási időpontok összehasonlítása</button>
  </>}
  {simulation&&<div aria-label="Átütemezési eredmény">
   <h3>{simulation.status==='ready'?(simulation.planning_only?'Becsült időpont-összevetés':'Becsült kedvezőbb futási időpont'):'Még nincs használható ajánlás'}</h3>
   {simulation.status==='ready'?<>
    <p>Első megvalósítható indulás: {timeLabel(simulation.baseline.start)} · javasolt: {timeLabel(simulation.recommended.start)} – {timeLabel(simulation.recommended.end)}.</p>
    <p>Azonos feladat és fogyasztás mellett becsült vételezéscsökkenés: {quantity(simulation.estimated_import_reduction_kwh)}.</p>
    <p>A fogyasztó nincs külön kivonva a történeti alapból. A tényleges megtakarítás nem igazolt. Forintkülönbséghez még tényleges díjbeállítás kell.</p>
    <PlanComparison plan={simulation}/>
    <button className="btn" disabled={busy} onClick={save}>Ajánlás mentése</button>
   </>:<ul>{[...new Set((simulation.reasons||[]).map(requiredInput))].map(text=><li key={text}>{text}</li>)}</ul>}
  </div>}
  {recommendation&&<div><h3>{planningOnly||recommendation.planning_only?'Mentett számítási ajánlás':'Mentett ajánlás és próba'}</h3><p>Javasolt indulás: {timeLabel(recommendation.recommended.start)}.</p>
   <PlanComparison plan={recommendation} archived/>
   {observationAvailable&&<RecommendationObservation key={`${selected}:${recommendation.recommendation_sha256}`} entityId={Number(selected)} recommendationSha={recommendation.recommendation_sha256} request={request}/>}
   {planningOnly||recommendation.planning_only?<p>Ez csak számítási ajánlás. Kapcsolási vagy vezérlési próbát nem indít.</p>:<button className="btn" disabled={busy} onClick={()=>sessionAction('sessions')}>Árnyékpróba létrehozása – kapcsolás nélkül</button>}
   {session&&!planningOnly&&!recommendation.planning_only&&<><p>{sessionLabel(session.state)}</p><button className="btn" disabled={busy} onClick={()=>sessionAction('tick')}>Árnyékpróba ellenőrzése</button></>}
   <label>Megfigyelés <textarea value={note} maxLength={2000} disabled={busy} onChange={e=>setNote(e.target.value)}/></label>
   <button className="btn" disabled={busy||!note.trim()} onClick={outcome}>Megfigyelés mentése</button>
   <p>A megjegyzés nem bizonyít mért vagy pénzügyi megtakarítást.</p>
  </div>}
  {pilot&&<div aria-label="Üres konnektor kapcsolási pilot"><h3>Második fényfüzér – üres konnektor próbája</h3>
   <p>15 perces kapcsolási próba a meglévő időablakon belül. A kézi OFF feloldását csak az alábbi indítás engedélyezi.</p>
   <p>Állapot: {pilot.session?sessionLabel(pilot.session.state):'Még nem indult próba'}. Kézi állapot: {pilot.channel.manual_value===false?'OFF':pilot.channel.manual_value===true?'ON':'automatikának átadva'}.</p>
   <label><input type="checkbox" checked={empty} disabled={busy} onChange={e=>setEmpty(e.target.checked)}/>A konnektor üres; a próba idejére átadom a vezérlését.</label>
   <button className="btn" disabled={busy||!empty} onClick={arm}>Üres konnektor 15 perces próbájának indítása</button>
   <button className="btn" disabled={busy} onClick={()=>perform(async(send,current)=>{const data=await send(BASE+'/pilot');if(current()&&data.available)setPilot(data.pilot);})}>Kapcsolási állapot frissítése</button>
   <p>A rendszer a kapcsolóállapot változását figyeli; ez nem eszközazonosítóval összekötött parancsnyugta. Ismeretlen eredménynél ellenőrizd a konnektort. Terhelés nélkül nincs mérhető megtakarítás.</p>
  </div>}
  {consumer?.history?.length>0&&<details><summary>Mentett előzmények</summary><ul>{consumer.history.map(row=><li key={row.revision}>{row.kind==='recommendation'?'Ajánlás':row.kind==='session'?'Próba állapota':'Megfigyelés'} · {timeLabel(row.created_at)}{row.kind==='session'?` · ${sessionLabel(row.document.state)}`:''}
   {row.kind==='outcome'&&<><p>{row.document.note}</p><p>A mentett számlálók alapján ismert fogyasztás: {quantity(row.document.consumption_evidence?.known_energy_kwh)}{row.document.consumption_evidence?.partial?' · részleges':''}. A tényleges megtakarítás továbbra nem igazolt.</p></>}
  </li>)}</ul></details>}
  {jointAvailable&&<JointEnergyPlanning profiles={profiles} request={request}/>}
  {dailyAvailable&&<DailyEnergyCoverage request={request}/>}
 </section>;
}
