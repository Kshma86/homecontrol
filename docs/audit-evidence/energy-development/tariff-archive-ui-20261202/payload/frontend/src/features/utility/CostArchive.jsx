import React,{useEffect,useRef,useState} from 'react';
import {COST_BASE,requestUuid} from './energyCostModel.mjs';
import {useActions} from './energyCostActions.jsx';
import {canArchive,archiveRequest,archiveRecord,archiveHistory,archiveVerification,mergeArchiveHistory} from './energyCostArchiveModel.mjs';
const date=value=>{try{return new Intl.DateTimeFormat('hu-HU',{dateStyle:'short',timeStyle:'short',timeZone:'Europe/Budapest'}).format(new Date(value));}catch{return value;}};

export function ArchivedResult({record,verification,busy=false,onVerify,renderPreview}){
 return <section className="energy-cost-preview" aria-label="Archivált költségbecslés">
  <h4>Mentett költségbecslés</h4>
  <p>Mentés ideje: {date(record.created_at)} · Indok: {record.reason}</p>
  <p>Rögzítette: {record.actor}. A közös kezelői mód nem személy szerinti azonosítás.</p>
  {renderPreview?.(record)}
  <details><summary>Mentett adathivatkozások</summary>
   <p>Eredmény: <code>{record.result_id}</code></p><p>Dokumentum: <code>{record.document_sha256}</code></p>
   <p>Árverzió: {record.document.preview.snapshot_ref.revision} · <code>{record.document.preview.snapshot_ref.document_sha256}</code></p>
   <p>Napi adatok: <code>{record.document.preview.input_ref.source_revision}</code></p>
  </details>
  <button className="btn" type="button" disabled={busy} onClick={onVerify}>Mentett eredmény visszaellenőrzése</button>
  {verification&&<p role="status">{verification.matches
   ?'A visszaellenőrzés egyezik a mentett eredménnyel. A rögzített ár- és napi adatváltozatokat használtuk.'
   :'A visszaellenőrzés eltér a mentett eredménytől. A mentett számítás változatlan; ellenőrizd az adatokat és a számítási verziót.'}</p>}
  <p>A visszaellenőrzés nem készít új mentést, és nem minősíti szolgáltatói számlának a becslést.</p>
 </section>;
}

export default function CostArchive({contractId,preview,previewInput,request,onDirty,renderPreview}){
 const [reason,setReason]=useState(''),[notice,setNotice]=useState(''),[record,setRecord]=useState(null),[verification,setVerification]=useState(null);
 const [rows,setRows]=useState([]),[loaded,setLoaded]=useState(false),[next,setNext]=useState(null);
 const pending=useRef(null);const {busy,error,run}=useActions(request);
 const path=COST_BASE+'/contracts/'+encodeURIComponent(contractId)+'/archives';
 useEffect(()=>onDirty?.(reason.length>0),[reason,onDirty]);
 function save(){
  setNotice('');run(async(send,current)=>{
   const signature=JSON.stringify({input:previewInput,fingerprint:preview?.archive_fingerprint,reason});
   if(pending.current?.signature!==signature)pending.current={signature,id:requestUuid()};
   const body=archiveRequest(preview,previewInput,reason,pending.current.id);
   const saved=archiveRecord(await send(path,{method:'POST',body:JSON.stringify(body)}),contractId,{expectedRequest:body});
   if(!current())return;
   setRecord(saved);setVerification(null);setReason('');pending.current=null;
   setRows([]);setLoaded(false);setNext(null);setNotice('A költségbecslés archiválva. Az előnézet ettől külön marad.');
  });
 }
 function history(more=false){setNotice('');run(async(send,current)=>{
  const page=archiveHistory(await send(path+'/history',{method:'POST',body:JSON.stringify({limit:20,before:more?next:null})}));
  const combined=mergeArchiveHistory(more?rows:[],page.records);
  if(current()){setRows(combined);setNext(page.next_before);setLoaded(true);}
 });}
 function open(row){setNotice('');setVerification(null);setRecord(null);run(async(send,current)=>{
  const saved=archiveRecord(await send(path+'/'+encodeURIComponent(row.result_id)),contractId,{resultId:row.result_id,documentSha:row.document_sha256});
  if(current())setRecord(saved);
 });}
 function verify(){setNotice('');setVerification(null);run(async(send,current)=>{
  const result=archiveVerification(await send(path+'/'+encodeURIComponent(record.result_id)+'/verify',{method:'POST',body:'{}'}),record);
  if(current())setVerification(result);
 });}
 return <section className="energy-cost-archive" aria-label="Költségbecslések archívuma">
  <h3>Költségbecslések archívuma</h3>
  <p>A mentés a kiválasztott árverzióhoz és napi adatváltozatokhoz köti a becslést. A hiányos eredmény hiányos marad; ez nem szolgáltatói számla.</p>
  {error&&<p role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
  <fieldset disabled={busy}><legend>Jelenlegi előnézet megőrzése</legend>
   {!preview?<p>Az archiváláshoz számolj rögzített napi adatokból költségbecslést.</p>
    :preview.mode==='raw_p1'?<p>A nyers P1-előnézet nem archiválható. Válassz rögzített napi adatokat, majd számold újra.</p>
    :!canArchive(preview)?<p>Ehhez az előnézethez nincs érvényes archiválási nyugta. Számold újra a becslést.</p>:null}
   <label>Archiválás indoka<input aria-label="Archiválás indoka" maxLength={500} value={reason} onChange={e=>{setReason(e.target.value);setNotice('');}} /></label>
   <button className="btn" type="button" disabled={!canArchive(preview)||!reason.trim()} onClick={save}>Költségbecslés archiválása</button>
  </fieldset>
  <div className="energy-cost-toolbar"><h4>Mentett eredmények</h4><button className="btn" type="button" disabled={busy} onClick={()=>history(false)}>Archívum frissítése</button></div>
  {loaded&&rows.length===0&&<p>Még nincs archivált költségbecslés ehhez a szerződéshez.</p>}
  <ul>{rows.map(row=><li key={row.result_id}>
   <span>{date(row.created_at)} · {row.reason}</span>{' '}
   <button className="btn" type="button" disabled={busy} onClick={()=>open(row)} aria-label={`Mentett eredmény megnyitása: ${row.reason}`}>Eredmény megnyitása</button>
  </li>)}</ul>
  {next!==null&&<button className="btn" type="button" disabled={busy} onClick={()=>history(true)}>Korábbi mentett eredmények</button>}
  {record&&<ArchivedResult record={record} verification={verification} busy={busy} onVerify={verify} renderPreview={renderPreview} />}
 </section>;
}
