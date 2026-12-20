import {capability,checkedPreview,instantMicros} from './energyCostModel.mjs';
const fail=message=>{throw new Error(message);};
const hash=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
const uuid=v=>typeof v==='string'&&/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(v);
const object=v=>v!==null&&typeof v==='object'&&!Array.isArray(v);
const text=(v,max)=>typeof v==='string'&&v.trim().length>0&&v.length<=max&&!/[\x00-\x1f\x7f]/.test(v);
export const archiveCapability=data=>capability(data)&&data.archive_enabled===true
 &&Array.isArray(data.archive_modes)&&data.archive_modes.includes('daily_artifacts');
export const canArchive=preview=>preview?.mode==='daily_artifacts'&&preview.archive_supported===true
 &&preview.persisted===false&&hash(preview.archive_fingerprint);
export function archiveRequest(preview,input,reason,requestId){
 if(!canArchive(preview)||input?.mode!=='daily_artifacts')fail('Csak rögzített napi adatokból készült előnézet archiválható.');
 if(!text(reason,500))fail('Adj meg archiválási indokot.');
 if(!uuid(requestId))fail('Hibás mentési azonosító.');
 const ref=preview.snapshot_ref;
 checkedPreview({ok:true,preview},input,ref?.contract_id,{document:preview.estimate});
 return {preview_request:structuredClone(input),expected_fingerprint:preview.archive_fingerprint,request_id:requestId,reason};
}
export function archiveRecord(data,contractId,{resultId=null,documentSha=null,expectedRequest=null}={}){
 const r=data?.archive,d=r?.document,p=d?.preview,req=d?.request;
 if(data?.ok!==true||r?.schema!=='hc.energy.cost.archive.record.v1'||r.contract_id!==contractId||!uuid(r.result_id)||!uuid(r.request_id)
  ||!hash(r.request_sha256)||!hash(r.document_sha256)||r.persisted!==true||r.can_issue_energy_commands!==false
  ||!text(r.actor,160)||!text(r.reason,500)||d?.schema!=='hc.energy.cost.archive.v1'||d.algorithm!=='p1-daily-net-cost-archive-v1'
  ||!hash(d.fingerprint)||req?.mode!=='daily_artifacts'||p?.mode!=='daily_artifacts'
  ||!object(p.estimate)||p.estimate.contract_id!==contractId||p.estimate.tariff_revision!==req.tariff_revision
  ||!['half_up','half_even'].includes(p.estimate.rounding)||p.estimate.settlement_mode!=='net_period'
  ||(resultId!==null&&r.result_id!==resultId)||(documentSha!==null&&r.document_sha256!==documentSha))fail('A mentett eredmény nyugtája nem egyezik.');
 instantMicros(r.created_at);
 checkedPreview({ok:true,preview:p},req,contractId,{document:p.estimate});
 if(expectedRequest){
  if(r.request_id!==expectedRequest.request_id||r.reason!==expectedRequest.reason||d.fingerprint!==expectedRequest.expected_fingerprint)fail('Eltérő archiválási nyugta.');
  checkedPreview({ok:true,preview:p},expectedRequest.preview_request,contractId,{document:p.estimate});
 }
 return r;
}
export function archiveHistory(data){
 const h=data?.history;
 if(data?.ok!==true||!Array.isArray(h?.records)||h.records.length>100)fail('Az archívum előzményei nem tölthetők be.');
 const seen=new Set();
 for(const row of h.records){
  if(!object(row)||!uuid(row.result_id)||seen.has(row.result_id)||!hash(row.document_sha256)||!text(row.actor,160)||!text(row.reason,500))fail('Hibás archívumlista.');
  instantMicros(row.created_at);seen.add(row.result_id);
 }
 if(h.next_before!==null){
  const last=h.records.at(-1),cursor=h.next_before;
  if(!last||cursor?.result_id!==last.result_id||instantMicros(cursor.created_at)!==instantMicros(last.created_at))fail('Hibás archívumlapozás.');
 }
 return h;
}
export function archiveVerification(data,record){
 const v=data?.verification;
 if(data?.ok!==true||v?.schema!=='hc.energy.cost.archive.verification.v1'||v.result_id!==record.result_id
  ||v.document_sha256!==record.document_sha256||v.archived_fingerprint!==record.document.fingerprint
  ||!hash(v.recomputed_fingerprint)||typeof v.matches!=='boolean'
  ||v.matches!==(v.archived_fingerprint===v.recomputed_fingerprint)||v.persisted!==false||v.can_issue_energy_commands!==false)fail('Hibás visszaellenőrzési nyugta.');
 return v;
}
export function mergeArchiveHistory(old,more){
 const seen=new Map(old.map(r=>[r.result_id,r]));
 for(const r of more){if(seen.has(r.result_id)&&seen.get(r.result_id).document_sha256!==r.document_sha256)fail('Eltérő archívumhivatkozás.');seen.set(r.result_id,r);}
 return [...seen.values()];
}
