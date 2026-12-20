import React,{useEffect,useRef,useState} from 'react';
import {api} from '../../apiClient';
import {COST_BASE,capability,emptyTariff,valuesFromTariff,documentFromValues,snapshotRecord,contractResponse,
 previewRequest,checkedPreview,catalogueResponse,dayKeys,money,costReason,modeLabel,previewExpired,requestUuid} from './energyCostModel.mjs';

const dateLabel=(value)=>{try{return new Intl.DateTimeFormat('hu-HU',{dateStyle:'short',timeStyle:'short',timeZone:'Europe/Budapest'}).format(new Date(value));}catch{return value;}};
const messageFor=(error)=>({revision_conflict:'Az árverzió közben megváltozott. A helyi mezők megmaradtak; töltsd újra az aktuális verziót.',
 request_id_reused:'A kérésazonosító más tartalomhoz tartozik. Ellenőrizd a módosításokat.',operator_required:'A művelethez kezelői hozzáférés szükséges.',
 cost_database_unavailable:'Az adatbázis most nem érhető el. A művelet később újrapróbálható.',snapshot_hash_mismatch:'Az árverzió nyugtája nem egyezik. Töltsd újra a verziókat.',
 snapshot_period_not_found:'Ehhez az időszakhoz nincs megfelelő árverzió.',pinned_day_missing:'A kiválasztott napi adatváltozat nem érhető el. Frissítsd a listát.',
 long_period_gross_requires_tariff_aligned_evidence:'A hosszú bruttó időszak számítása még nem támogatott.'}[error.payload?.error]
 ||(error.payload?.error?'A művelet nem sikerült. Ellenőrizd az adatokat és a hozzáférést.':error.name==='AbortError'||error.name==='TimeoutError'?'A válasz nem érkezett meg. A mentés azonos kérésként újrapróbálható.':error.message||'A művelet nem sikerült.'));

function useActions(request){
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 const generation=useRef(0),active=useRef(null),lock=useRef(false);
 useEffect(()=>()=>{generation.current++;active.current?.abort();lock.current=false;},[]);
 async function run(action){
  if(lock.current)return;lock.current=true;setBusy(true);setError('');const token=++generation.current;
  const controller=new AbortController();active.current=controller;
  try{await action((url,options={})=>request(url,{cache:'no-store',credentials:'same-origin',timeoutMs:15000,
    skipContextRefresh:true,signal:controller.signal,headers:{'Content-Type':'application/json','X-HC-Cost-Editor':'1'},...options}),()=>token===generation.current);}
  catch(problem){if(token===generation.current)setError(messageFor(problem));}
  finally{if(token===generation.current){lock.current=false;setBusy(false);}}
 }
 return {busy,error,run};
}

export function CostPreview({preview}){
 const e=preview.estimate,coverage=Number(preview.evidence?.covered_seconds);
 return <section className="energy-cost-preview" aria-label="Költségbecslés eredménye">
  <h4>{e.model_total===null?'Részleges / hiányos költségbecslés':'Becsült modellösszeg'}</h4>
  <p>Árverzió: {preview.snapshot_ref.revision} · {modeLabel(e.settlement_mode)}</p>
  <p>{dateLabel(e.period.start)} – {dateLabel(e.period.end)}</p>
  <dl className="energy-cost-totals">
   <div><dt>Becsült teljes modellösszeg</dt><dd>{money(e.model_total,e.currency)}</dd></div>
   <div><dt>Import költsége</dt><dd>{money(e.import_cost,e.currency)}</dd></div>
   <div><dt>Export ellenértéke</dt><dd>{money(e.export_credit,e.currency)}</dd></div>
   <div><dt>Változó energiaköltség egyenlege</dt><dd>{money(e.variable_net_cost,e.currency)}</dd></div>
   <div><dt>Időszak fix díja</dt><dd>{money(e.fixed_charge,e.currency)}</dd></div>
   {e.known_interval_net_subtotal!==null&&e.model_total===null&&<div><dt>Ismert szakaszok változó részösszege</dt><dd>{money(e.known_interval_net_subtotal,e.currency)}</dd></div>}
  </dl>
  {e.missing.length>0&&<ul>{[...new Set(e.missing)].map(reason=><li key={reason}>{costReason(reason)}</li>)}</ul>}
  {Number.isFinite(coverage)&&coverage>=0&&<p>Megfigyelt lefedettség: {(coverage/3600).toLocaleString('hu-HU',{maximumFractionDigits:2})} óra.</p>}
  <p>HC-beérkezési idő alapján becsült adat. A teljes modellösszeg kizárólag a megadott díjak és a kiválasztott adatok körére vonatkozik. Nem szolgáltatói számla.</p>
  <p>A végösszeg az összesítés után kerekített; a megjelenített részösszegek külön kerekítése eltérést okozhat.</p>
  <p>Előnézet készült: {dateLabel(preview.generated_at)}. Nincs archiválva.</p>
 </section>;
}

function ContractEditor({contractId,initial,request,onDirty}){
 const [head,setHead]=useState(initial.latest),[history,setHistory]=useState(initial.records),[next,setNext]=useState(initial.next);
 const [values,setValues]=useState(()=>head?valuesFromTariff(head.document):emptyTariff());
 const [dirty,setDirty]=useState(false),[reason,setReason]=useState(''),[notice,setNotice]=useState('');
 const [selected,setSelected]=useState(''),[source,setSource]=useState(''),[mode,setMode]=useState('');
 const [catalogue,setCatalogue]=useState([]),[after,setAfter]=useState(null),[catalogueLoaded,setCatalogueLoaded]=useState(false),[references,setReferences]=useState({});
 const [preview,setPreview]=useState(null);const received=useRef(null),key=useRef(null);
 const {busy,error,run}=useActions(request);const path=COST_BASE+'/contracts/'+encodeURIComponent(contractId);
 const record=history.find(r=>String(r.revision)===selected)||null;
 useEffect(()=>onDirty(dirty),[dirty,onDirty]);
 useEffect(()=>{
  if(!preview)return;
  const timer=window.setInterval(()=>{if(previewExpired(received.current,performance.now(),preview.mode)){
   setPreview(null);setNotice('A P1-előnézet elavult; számold újra.');}},1000);
  return ()=>window.clearInterval(timer);
 },[preview]);
 const clearPreview=()=>{setPreview(null);setNotice('');};
 function edit(name,value){setValues(old=>({...old,[name]:value}));setDirty(true);key.current=null;clearPreview();}
 function changeRate(index,name,value){edit('rates',values.rates.map((r,i)=>i===index?{...r,[name]:value}:r));}
 function changeSelection(update){clearPreview();setCatalogue([]);setAfter(null);setCatalogueLoaded(false);setReferences({});update();}
 function reload(){
  if(dirty&&!window.confirm('Az újratöltés eldobja a helyi ármódosításokat. Folytatod?'))return;
  clearPreview();run(async(send,current)=>{const data=contractResponse(await send(path),contractId);if(!current())return;
   setHead(data.latest);setHistory(data.records);setNext(data.next);setValues(data.latest?valuesFromTariff(data.latest.document):emptyTariff());
   setDirty(false);setReason('');key.current=null;changeSelection(()=>setSelected(''));});
 }
 function save(){
  clearPreview();run(async(send,current)=>{
   const document=documentFromValues(values,contractId,(head?.revision||0)+1);
   if(!reason.trim())throw new Error('Adj meg módosítási indokot.');
   key.current ||= requestUuid();
   const data=await send(path,{method:'POST',body:JSON.stringify({expected_revision:head?.revision||0,document,reason,request_id:key.current})});
   if(data?.ok!==true||data.contract_id!==contractId)throw new Error('Hibás mentési nyugta.');
   const saved=snapshotRecord(data.snapshot,contractId);if(!current())return;
   if(saved.revision!==document.revision)throw new Error('Eltérő árverzió a mentési nyugtában.');
   setHead(saved);setValues(valuesFromTariff(saved.document));setDirty(false);setReason('');key.current=null;
   setHistory(rows=>[saved,...rows.filter(row=>row.revision!==saved.revision)]);
   changeSelection(()=>setSelected(String(saved.revision)));setNotice(`A(z) ${saved.revision}. árverzió mentve.`);
  });
 }
 function older(){clearPreview();run(async(send,current)=>{
  const page=contractResponse(await send(path+'?before_revision='+next+'&limit=20'),contractId,{historyPage:true});
  if(current()){setHistory(rows=>[...rows,...page.records.filter(r=>!rows.some(old=>old.revision===r.revision))]);setNext(page.next);}
 });}
 function loadDays(more=false){clearPreview();run(async(send,current)=>{
  if(!record)throw new Error('Válassz mentett árverziót.');
  const req=previewRequest(record,source,'daily_artifacts',references);
  const data=catalogueResponse(await send(COST_BASE+'/p1-days/catalogue',{method:'POST',body:JSON.stringify({source_id:source,start:req.start,end:req.end,limit:100,after:more?after:null})}),source);
  if(current()){setCatalogue(rows=>[...(more?rows:[]),...data.artifacts].filter((r,i,all)=>all.findIndex(v=>v.bucket_start===r.bucket_start&&v.sha256===r.sha256)===i));setAfter(data.next_after);setCatalogueLoaded(true);}
 });}
 function estimate(){clearPreview();run(async(send,current)=>{
  if(!record||dirty)throw new Error('A számításhoz mentett, kiválasztott árverzió szükséges.');
  const req=previewRequest(record,source,mode,references);
  const data=await send(path+'/estimate',{method:'POST',body:JSON.stringify(req)});
  const result=checkedPreview(data,req,contractId,record);
  if(current()){received.current=performance.now();setPreview(result);}
 });}
 let days=[];if(record&&mode==='daily_artifacts'){try{days=dayKeys(record.document.start,record.document.end);}catch{}}
 return <div className="energy-cost-contract">
  <div className="energy-cost-toolbar"><h3>Árverziók · {contractId}</h3><button className="btn" type="button" disabled={busy} onClick={reload}>Árverziók újratöltése</button></div>
  <p>Aktuális mentett verzió: {head?.revision||'még nincs'}. A következő mentés új verziót hoz létre.</p>
  {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
  <fieldset disabled={busy}><legend>Új árverzió beállításai</legend>
   <div className="energy-cost-fields">
    <label>Elszámolási mód<select aria-label="Elszámolási mód" value={values.mode} onChange={e=>edit('mode',e.target.value)}><option value="">Válassz…</option><option value="net_period">Szaldó · nettó időszak</option><option value="gross_interval">Bruttó · külön import és export</option></select></label>
    <label>Pénznem<input aria-label="Pénznem" maxLength={3} placeholder="HUF" value={values.currency} onChange={e=>edit('currency',e.target.value)} /></label>
    <label>Pénzösszeg tizedesjegyei<select aria-label="Pénzösszeg tizedesjegyei" value={values.minorUnits} onChange={e=>edit('minorUnits',e.target.value)}><option value="">Válassz…</option>{[0,1,2,3,4].map(v=><option key={v} value={v}>{v}</option>)}</select></label>
    <label>Kerekítés<select aria-label="Kerekítés" value={values.rounding} onChange={e=>edit('rounding',e.target.value)}><option value="">Válassz…</option><option value="half_up">Félértéktől felfelé</option><option value="half_even">Félértéknél párosra</option></select></label>
    <label>Időszak kezdete (ISO, időzónával)<input aria-label="Időszak kezdete" value={values.start} onChange={e=>edit('start',e.target.value)} /></label>
    <label>Időszak vége (ISO, időzónával)<input aria-label="Időszak vége" value={values.end} onChange={e=>edit('end',e.target.value)} /></label>
    <label>Teljes időszak fix díja<input aria-label="Teljes időszak fix díja" inputMode="decimal" value={values.fixedCharge} onChange={e=>edit('fixedCharge',e.target.value)} /></label>
    <label>Egyéb díjak lefedettsége<select aria-label="Egyéb díjak lefedettsége" value={values.feesComplete?'complete':'unknown'} onChange={e=>edit('feesComplete',e.target.value==='complete')}><option value="unknown">Nincs megerősítve</option><option value="complete">A modellben minden további díj rendezett</option></select></label>
   </div>
   <p>Az üres egységár vagy fix díj ismeretlent jelent. Ismert nulla díjhoz írj 0-t. Az árakat ponttal add meg; az időpontokhoz például +01:00 vagy Z szükséges.</p>
   <p>A szaldós alapmodell egyetlen díjszakasz teljes időszaki nettó egyenlegét árazza. Többtarifás vagy teljes szolgáltatói elszámolást ez nem igazol.</p>
   <div className="energy-cost-rates">{values.rates.map((rate,i)=><fieldset key={i}><legend>Díjszakasz {i+1}</legend>
    <div className="energy-cost-fields">
     <label>Szakasz azonosítója<input aria-label={`Szakasz ${i+1} azonosítója`} value={rate.id} onChange={e=>changeRate(i,'id',e.target.value)} /></label>
     <label>Kezdés<input aria-label={`Szakasz ${i+1} kezdete`} value={rate.start} onChange={e=>changeRate(i,'start',e.target.value)} /></label>
     <label>Zárás<input aria-label={`Szakasz ${i+1} vége`} value={rate.end} onChange={e=>changeRate(i,'end',e.target.value)} /></label>
     <label>Import egységára / kWh<input aria-label={`Szakasz ${i+1} import egységára`} inputMode="decimal" value={rate.importPrice} onChange={e=>changeRate(i,'importPrice',e.target.value)} /></label>
     <label>Export egységára / kWh<input aria-label={`Szakasz ${i+1} export egységára`} inputMode="decimal" value={rate.exportPrice} onChange={e=>changeRate(i,'exportPrice',e.target.value)} /></label>
    </div><button className="btn" type="button" onClick={()=>edit('rates',values.rates.filter((_,index)=>index!==i))}>Díjszakasz {i+1} eltávolítása</button>
   </fieldset>)}</div>
   <button className="btn" type="button" disabled={values.rates.length>=4096} onClick={()=>edit('rates',[...values.rates,{id:requestUuid(),start:values.start,end:values.end,importPrice:'',exportPrice:''}])}>Díjszakasz hozzáadása</button>
   <label>Módosítás indoka<input aria-label="Ármódosítás indoka" maxLength={500} value={reason} onChange={e=>{setReason(e.target.value);key.current=null;clearPreview();}} /></label>
   <button className="btn" type="button" disabled={!dirty||!reason.trim()} onClick={save}>Új árverzió mentése</button>
  </fieldset>
  <details><summary>Mentett árverziók ({history.length})</summary><ul>{history.map(r=><li key={r.revision}>{r.revision}. verzió · {modeLabel(r.document.settlement_mode)} · {r.reason} · {dateLabel(r.created_at)}</li>)}</ul>
   {next!==null&&<button className="btn" type="button" disabled={busy} onClick={older}>Korábbi árverziók betöltése</button>}
  </details>
  <fieldset disabled={busy||dirty}><legend>Költség-előnézet mentett árverzióból</legend>
   {dirty&&<p>A helyi módosításokat előbb mentsd vagy töltsd újra.</p>}
   <div className="energy-cost-fields">
    <label>Számítás árverziója<select aria-label="Számítás árverziója" value={selected} onChange={e=>changeSelection(()=>setSelected(e.target.value))}><option value="">Válassz mentett verziót…</option>{history.map(r=><option key={r.revision} value={r.revision}>{r.revision}. verzió · {modeLabel(r.document.settlement_mode)}</option>)}</select></label>
    <label>P1-adatforrás<select aria-label="P1-adatforrás" value={source} onChange={e=>changeSelection(()=>setSource(e.target.value))}><option value="">Válassz…</option><option value="esp-p1-1">HC P1 Reader</option><option value="ada-1">ADA P1</option></select></label>
    <label>Mérési adatútvonal<select aria-label="Mérési adatútvonal" value={mode} onChange={e=>changeSelection(()=>setMode(e.target.value))}><option value="">Válassz…</option><option value="raw_p1">P1 megfigyelések · legfeljebb 7 nap</option><option value="daily_artifacts">Rögzített napi adatok · szaldó</option></select></label>
   </div>
   {record&&<p>Kiválasztott időszak: {dateLabel(record.document.start)} – {dateLabel(record.document.end)} · {record.document.currency}</p>}
   {mode==='daily_artifacts'&&<div>
    <button className="btn" type="button" disabled={!record||!source} onClick={()=>loadDays(false)}>Napi adatváltozatok betöltése</button>
    <p>A nem kiválasztott napok hiányzó adatként számítanak. A választás konkrét adatváltozatot rögzít; frissítés nem cseréli le automatikusan.</p>
    {catalogueLoaded&&<div className="energy-cost-days">{days.map(day=><label key={day}>UTC nap: {day.slice(0,10)}<select aria-label={`Napi adat ${day.slice(0,10)}`} value={references[day]||''} onChange={e=>{setReferences(old=>({...old,[day]:e.target.value||null}));clearPreview();}}><option value="">Hiányként kezeljük</option>{catalogue.filter(row=>row.bucket_start===day).map(r=><option key={r.sha256} value={r.sha256}>{r.sha256.slice(0,16)}… · {r.segments} szakasz · {dateLabel(r.created_at)}</option>)}</select></label>)}</div>}
    {after!==null&&<button className="btn" type="button" onClick={()=>loadDays(true)}>További napi adatváltozatok</button>}
   </div>}
   <button className="btn" type="button" disabled={!record||!source||!mode} onClick={estimate}>Költségbecslés számítása</button>
  </fieldset>
  {preview&&<CostPreview preview={preview} />}
 </div>;
}

function Workspace({request}){
 const [id,setId]=useState(''),[loaded,setLoaded]=useState(null),[dirty,setDirty]=useState(false);
 const {busy,error,run}=useActions(request);
 function load(){
  if(dirty&&!window.confirm('A szerződés betöltése eldobja a helyi ármódosításokat. Folytatod?'))return;
  run(async(send,current)=>{const name=id;
   if(!name.trim()||name.length>160)throw new Error('Adj meg szerződésazonosítót.');
   const data=contractResponse(await send(COST_BASE+'/contracts/'+encodeURIComponent(name)),name);
   if(current()){setLoaded({id:name,data,key:requestUuid()});setDirty(false);}
  });
 }
 return <div><div className="energy-cost-fields"><label>Szerződés azonosítója<input aria-label="Szerződés azonosítója" maxLength={160} value={id} disabled={busy} onChange={e=>setId(e.target.value)} /></label></div>
  <button className="btn" type="button" disabled={busy||!id.trim()} onClick={load}>Szerződés betöltése</button>
  {error&&<p role="alert">{error}</p>}
  {loaded&&<ContractEditor key={loaded.key} contractId={loaded.id} initial={loaded.data} request={request} onDirty={setDirty} />}
 </div>;
}
function Availability({request}){
 const [ready,setReady]=useState(false),[unavailable,setUnavailable]=useState(false);const {busy,error,run}=useActions(request);
 function load(){run(async(send,current)=>{const data=await send(COST_BASE+'/capabilities');if(current()){setReady(capability(data));setUnavailable(!capability(data));}});}
 useEffect(()=>{load();},[]);
 if(ready)return <Workspace request={request} />;
 return <div><p role="status">{busy?'A költségbecslés elérhetőségének ellenőrzése…':unavailable||error?'A költségbecslés ezen a kiadáson még nem érhető el.':'Az elérhetőség nem ellenőrzött.'}</p>
  {!busy&&<button className="btn" type="button" onClick={load}>Elérhetőség újraellenőrzése</button>}</div>;
}
export default function EnergyCost({request=api}){
 const [activated,setActivated]=useState(false);
 return <details className="panel energy-cost" onToggle={e=>{if(e.currentTarget.open)setActivated(true);}}>
  <summary>Tarifák és költségbecslés</summary><div className="energy-cost-content">
   <p>Konfigurált villamosenergia-díjakból készülő becslés. Az árverzió mentése nem kapcsol eszközt és nem módosít mérési adatot.</p>
   {activated&&<Availability request={request} />}
  </div>
 </details>;
}
