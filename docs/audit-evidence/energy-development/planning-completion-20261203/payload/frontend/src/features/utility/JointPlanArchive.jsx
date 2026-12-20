import React,{useState,useRef} from 'react';
import {api} from '../../apiClient';
import {timeLabel,quantity} from './energyWorkbenchModel.mjs';
import {checkedJoint} from './jointPlanningModel.mjs';
const BASE='/api/energy-planning/plans';
const channelName=key=>({energy_kwh:'Eszköz energiaszámlálója',energy_calc_kwh:'HC energiaszámláló · becsült',power_w_integrated_kwh:'Teljesítményminták · becsült'})[key]||'Mérési csatorna';
const send=(path,options={})=>api(path,{cache:'no-store',credentials:'same-origin',skipContextRefresh:true,timeoutMs:30000,headers:{'Content-Type':'application/json','X-HC-Constraint-Editor':'1'},...options});
export default function JointPlanArchive({ids,result,inputs}){
 const [plans,setPlans]=useState([]),[cursor,setCursor]=useState(null),[selected,setSelected]=useState(null),[evaluation,setEvaluation]=useState(null),[verified,setVerified]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');const lock=useRef(false),retry=useRef(null);
 async function act(work){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{await work();}catch(e){setError('A művelet nem sikerült. A mentés ugyanazzal a kéréssel újrapróbálható; lejárt számításhoz számolj újra.');}finally{lock.current=false;setBusy(false);}}
 function checked(record){const r=record?.document?.simulation;if(!record?.plan_id||!record.document_sha256||!r)throw Error('archive');checkedJoint({ok:true,simulation:r},ids,r.forecast_sha256);return record;}
 async function history(before=null){const q=new URLSearchParams({first:ids[0],second:ids[1]});if(before)q.set('before',before);const data=await send(BASE+'?'+q);if(!data.ok||!Array.isArray(data.plans))throw Error('history');setPlans(old=>before?[...old,...data.plans]:data.plans);setCursor(data.next_before);}
 async function save(){const request={...inputs,recommendation_sha256:result.recommendation_sha256};const signature=JSON.stringify(request);if(retry.current?.signature!==signature)retry.current={signature,body:{...request,request_id:crypto.randomUUID()}};const data=await send(BASE,{method:'POST',body:JSON.stringify(retry.current.body)});setSelected(checked(data.plan));setEvaluation(null);setVerified(false);await history();}
 async function open(id){setSelected(null);setEvaluation(null);setVerified(false);const data=await send(BASE+'/'+id);setSelected(checked(data.plan));}
 async function observe(){setEvaluation(null);const data=await send(BASE+'/'+selected.plan_id+'/evaluation');const r=data.report;if(!data.ok||r?.schema!=='hc.energy.joint.evaluation.v1'||r.actual_savings_kwh!==null||r.actual_savings_huf!==null||r.can_issue_energy_commands!==false||!Array.isArray(r.consumers)||r.consumers.length!==2||JSON.stringify(r.consumers.map(x=>x.entity_id))!==JSON.stringify([...ids].sort((a,b)=>a-b)))throw Error('evaluation');setEvaluation(r);}
 return <details aria-label="Közös tervek archívuma"><summary>Közös tervek mentése és visszamérése</summary>
  <button type="button" className="btn" disabled={busy||result?.status!=='ready'||!inputs} onClick={()=>act(save)}>Közös terv mentése</button>
  <button type="button" className="btn" disabled={busy} onClick={()=>act(()=>history())}>Mentett közös tervek betöltése</button>
  {busy&&<p role="status">A közös terv feldolgozása…</p>}{error&&<p role="alert">{error}</p>}
  <ul>{plans.map(p=><li key={p.plan_id}><button type="button" disabled={busy} onClick={()=>act(()=>open(p.plan_id))}>{timeLabel(p.created_at)} · {p.plan_id.slice(0,8)}</button></li>)}</ul>
  {cursor&&<button type="button" disabled={busy} onClick={()=>act(()=>history(cursor))}>Régebbi közös tervek</button>}
  {selected&&<section aria-label="Mentett közös terv"><h4>Mentett közös terv</h4><p>Azonosító: {selected.plan_id}</p>
   <ul>{selected.document.simulation.recommended.runs.map(r=><li key={r.entity_id}>{selected.document.simulation.consumers.find(c=>c.entity_id===r.entity_id)?.name}: {timeLabel(r.start)} – {timeLabel(r.end)}</li>)}</ul>
   <button type="button" disabled={busy} onClick={()=>act(async()=>{setVerified(false);const r=await send(BASE+'/'+selected.plan_id+'/verify');if(!r.ok||!r.verified||r.document_sha256!==selected.document_sha256)throw Error('verify');setVerified(true);})}>Mentett számítás ellenőrzése</button>
   <button type="button" disabled={busy} onClick={()=>act(observe)}>Közös terv visszamérése</button>
   {verified&&<p role="status">A mentett bemenetekből az eredmény változatlanul újraszámolható.</p>}
   {evaluation&&<section aria-label="Közös terv megfigyelt eredménye"><h4>Megfigyelt fogyasztás és összehasonlítás</h4><p>A megfigyelt első indulási időszak nem igazolt összehasonlítási alap a megtakarításhoz. A fogyasztás nem bizonyít feladatvégrehajtást.</p>
    {evaluation.consumers.map(c=><article key={c.entity_id}><h5>{selected.document.simulation.consumers.find(x=>x.entity_id===c.entity_id)?.name}</h5>
     <p>Feladat becsült energiája: {quantity(c.recommended.expected_task_energy_kwh)}.</p>
     {[['Javasolt időszak',c.recommended],['Első megengedett időszak',c.first_start_period]].map(([label,report])=><div key={label}><h6>{label}: {timeLabel(report.period.start)} – {timeLabel(report.period.end)}</h6>
      {report.channels.map(channel=><p key={channel.metric_key}>{channel.basis==='device_counter'?'Eszköz energiaszámlálója':channel.basis==='saved_power_samples'?'Teljesítménymintákból · becsült':'HC energiaszámláló · becsült'}: {channel.state==='pending'?'Az időszak még nem zárult le':channel.state==='no_data'?'Nincs adat':`${quantity(channel.known_energy_kwh)} · ${channel.state==='partial'?'részleges':'teljes'} · ${(channel.coverage_ratio*100).toFixed(1)}% lefedettség`}{channel.source_metric_key?` · legfeljebb ${channel.max_gap_seconds} mp mintaköz`:''}</p>)}
     </div>)}
     {c.comparisons.map(d=><p key={d.metric_key}>{channelName(d.metric_key)}: {d.comparable_coverage?`A két megfigyelt időszak energiaeltérése ${quantity(d.observed_period_difference_kwh)}; ez nem megtakarítás.`:'Az energiaeltérés a hiányos vagy még nyitott időszakok miatt nem számítható.'}</p>)}
    </article>)}<p>Igazolt energiamegtakarítás és pénzbeli megtakarítás: nincs meghatározva. A mérési csatornákat nem adjuk össze.</p>
   </section>}
  </section>}
 </details>;
}
