export const COST_BASE='/api/utility/energy-cost';
const fail=(message)=>{throw new Error(message);};
const object=(value)=>value&&typeof value==='object'&&!Array.isArray(value);
const hash=(value)=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
const integer=(value,min,max)=>Number.isInteger(value)&&value>=min&&value<=max;

export function instantMicros(value){
 if(typeof value!=='string')return fail('Időpontot adj meg, időzónával.');
 const m=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$/.exec(value);
 if(!m)return fail('ISO időpont szükséges, például 2026-12-02T00:00:00+01:00.');
 const [y,mo,d,h,mi,s]=m.slice(1,7).map(Number),leap=y%4===0&&(y%100!==0||y%400===0);
 const days=[31,leap?29:28,31,30,31,30,31,31,30,31,30,31];
 const zone=m[8],zh=zone==='Z'?0:Number(zone.slice(1,3)),zm=zone==='Z'?0:Number(zone.slice(4,6));
 if(y<1||mo<1||mo>12||d<1||d>days[mo-1]||h>23||mi>59||s>59||zh>23||zm>59)fail('Érvénytelen időpont.');
 const base=new Date(0);base.setUTCFullYear(y,mo-1,d);base.setUTCHours(h,mi,s,0);
 const offset=BigInt((zone[0]==='-'?-1:1)*(zh*60+zm))*60_000_000n;
 const result=BigInt(base.getTime())*1000n+BigInt((m[7]||'').padEnd(6,'0'))-offset;
 const normalized=new Date(Number(result/1000n)).getUTCFullYear();
 if(normalized<1||normalized>9999)fail('Az időpont kívül esik a támogatott tartományon.');
 return result;
}
export function decimal(value,{signed=false,limit='1000000000000'}={}){
 if(value==='')return null;
 if(typeof value!=='string'||value.length>32||!(/^-?(0|[1-9]\d*)(\.\d{1,9})?$/.test(value)))fail('A díj legfeljebb 9 tizedesjegyű szám legyen, ponttal.');
 const negative=value.startsWith('-'),[whole,part='']=value.replace(/^-/,'').split('.');
 const magnitude=BigInt(whole)*1_000_000_000n+BigInt(part.padEnd(9,'0'));
 if((negative&&!signed&&magnitude!==0n)||magnitude>BigInt(limit)*1_000_000_000n)fail('A díj a támogatott tartományon kívül esik.');
 return magnitude===0n?'0':(negative?'-':'')+whole+(part.replace(/0+$/,'')?'.'+part.replace(/0+$/,''):'');
}
export function requestUuid(source=globalThis.crypto){
 if(typeof source?.randomUUID==='function')return source.randomUUID();
 if(typeof source?.getRandomValues!=='function')return fail('A böngésző nem támogat biztonságos kérésazonosítót.');
 const b=source.getRandomValues(new Uint8Array(16));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;
 const h=[...b].map(v=>v.toString(16).padStart(2,'0')).join('');return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
}
export function emptyTariff(){return {mode:'',currency:'',minorUnits:'',rounding:'',start:'',end:'',fixedCharge:'',feesComplete:false,rates:[]};}
export function valuesFromTariff(doc){return {mode:doc.settlement_mode,currency:doc.currency,minorUnits:String(doc.minor_units),rounding:doc.rounding,
 start:doc.start,end:doc.end,fixedCharge:doc.fixed_charge??'',feesComplete:doc.other_fees_complete,
 rates:doc.rates.map(r=>({id:r.rate_id,start:r.start,end:r.end,importPrice:r.import_per_kwh??'',exportPrice:r.export_per_kwh??''}))};}
export function documentFromValues(values,contractId,revision){
 if(typeof contractId!=='string'||!contractId.trim()||contractId.length>160||/[\x00-\x1f\x7f]/.test(contractId))fail('Adj meg szerződésazonosítót.');
 if(!integer(revision,1,2147483647))fail('Hibás árverzió.');
 if(!['net_period','gross_interval'].includes(values.mode))fail('Válassz elszámolási módot.');
 if(!/^[A-Z]{3}$/.test(values.currency))fail('Három nagybetűs pénznem szükséges, például HUF.');
 if(!/^[0-4]$/.test(values.minorUnits)||!['half_up','half_even'].includes(values.rounding))fail('Válassz kerekítési szabályt és tizedesjegyszámot.');
 const start=instantMicros(values.start),end=instantMicros(values.end);
 if(start>=end)fail('A záró időpont a kezdés után legyen.');
 if(!Array.isArray(values.rates)||values.rates.length>4096)fail('Túl sok díjszakasz.');
 const seen=new Set(),rates=values.rates.map(r=>{
  if(typeof r.id!=='string'||!r.id.trim()||r.id.length>160||seen.has(r.id))fail('A díjszakaszok azonosítói legyenek egyediek.');seen.add(r.id);
  const a=instantMicros(r.start),b=instantMicros(r.end);if(a>=b||a<start||b>end)fail('A díjszakasz az elszámolási időszakon belül legyen.');
  return {rate_id:r.id,start:r.start,end:r.end,import_per_kwh:decimal(r.importPrice,{signed:true,limit:'1000000'}),export_per_kwh:decimal(r.exportPrice,{signed:true,limit:'1000000'})};
 }).sort((a,b)=>instantMicros(a.start)<instantMicros(b.start)?-1:1);
 for(let i=1;i<rates.length;i++)if(instantMicros(rates[i].start)<instantMicros(rates[i-1].end))fail('A díjszakaszok nem fedhetik egymást.');
 return {schema:'hc.energy.tariff.snapshot.v1',contract_id:contractId,revision,currency:values.currency,minor_units:Number(values.minorUnits),
 rounding:values.rounding,settlement_mode:values.mode,start:values.start,end:values.end,rates,fixed_charge:decimal(values.fixedCharge),other_fees_complete:values.feesComplete===true};
}
export function snapshotRecord(value,contractId){
 if(!object(value)||value.contract_id!==contractId||!integer(value.revision,1,2147483647)||!hash(value.document_sha256)||value.supplier_contract_verified!==false||value.can_issue_energy_commands!==false)fail('Hibás árverzió-nyugta.');
 const d=value.document;
 if(!object(d)||typeof d.other_fees_complete!=='boolean'||d.schema!=='hc.energy.tariff.snapshot.v1'||d.contract_id!==contractId||d.revision!==value.revision)fail('Hibás árverzió-dokumentum.');
 documentFromValues(valuesFromTariff(d),contractId,d.revision);
 return value;
}
export function contractResponse(data,id,{historyPage=false}={}){
 if(data?.ok!==true||data.schema!=='hc.energy.cost.contract.v1'||data.contract_id!==id||!Array.isArray(data.history?.snapshots))fail('Az árverziók nem tölthetők be.');
 const records=data.history.snapshots.map(r=>snapshotRecord(r,id));
 if(historyPage){if(data.latest!==null)fail('Hibás előzményoldal.');}
 else if(data.latest!==null)snapshotRecord(data.latest,id);
 if(!historyPage&&((data.latest===null&&records.length)||(data.latest!==null&&records[0]?.document_sha256!==data.latest.document_sha256)))fail('Eltérő árverzió-előzmény.');
 if(data.history.next_before_revision!==null&&!integer(data.history.next_before_revision,1,2147483647))fail('Hibás lapozás.');
 return {records,latest:historyPage?null:data.latest,next:data.history.next_before_revision};
}
export function capability(data){return data?.ok===true&&data.schema==='hc.energy.cost.capability.v1'&&data.available===true
 &&Array.isArray(data.input_modes)&&data.input_modes.includes('raw_p1')&&data.input_modes.includes('daily_artifacts')
 &&data.can_issue_energy_commands===false&&data.collection_enabled===false;}
export function dayKeys(start,end){
 const a=instantMicros(start),b=instantMicros(end);if(a>=b||b-a>366n*86400n*1_000_000n)fail('A napi adatút legfeljebb 366 napos időszakot kezel.');
 const current=new Date(start);current.setUTCHours(0,0,0,0);const result=[];
 while(BigInt(current.getTime())*1000n<b){result.push(current.toISOString().replace('.000Z','Z'));current.setUTCDate(current.getUTCDate()+1);}
 return result;
}
export function previewRequest(record,source,mode,references={}){
 if(!['ada-1','esp-p1-1'].includes(source))fail('Válassz P1-adatforrást.');
 if(!['raw_p1','daily_artifacts'].includes(mode))fail('Válassz mérési adatútvonalat.');
 const d=record.document;
 if(mode==='raw_p1'&&instantMicros(d.end)-instantMicros(d.start)>7n*86400n*1_000_000n)fail('A P1-megfigyelésekből legfeljebb 7 nap számolható.');
 const result={mode,source_id:source,start:d.start,end:d.end,tariff_revision:record.revision,tariff_sha256:record.document_sha256};
 if(mode==='daily_artifacts'){
  if(d.settlement_mode!=='net_period')fail('A hosszú bruttó időszak számítása még nem támogatott.');
  const keys=new Set(dayKeys(d.start,d.end));result.daily_references={};
  for(const [key,value]of Object.entries(references)){
   if(!keys.has(key)||(value!==null&&!hash(value)))fail('Hibás napi adatváltozat.');
   if(value!==null)result.daily_references[key]=value;
  }
 }
 return result;
}
export function catalogueResponse(data,source){
 const c=data?.catalogue;
 if(data?.ok!==true||c?.schema!=='hc.energy.cost.days.v1'||c.source_id!==source||c.selection_policy!=='explicit_hash_per_day'||!Array.isArray(c.artifacts))fail('A napi adatváltozatok nem tölthetők be.');
 for(const row of c.artifacts){if(!hash(row.sha256)||!integer(row.segments,0,512)||!integer(row.rows_examined,0,40000))fail('Hibás napi adatváltozat.');instantMicros(row.bucket_start);}
 if(c.next_after!==null&&(!object(c.next_after)||!hash(c.next_after.sha256)))fail('Hibás lapozás.');
 return c;
}
export function checkedPreview(data,expected,contractId,record){
 const p=data?.preview,e=p?.estimate;
 if(data?.ok!==true||p?.schema!=='hc.energy.cost.preview.v1'||p.mode!==expected.mode||p.persisted!==false||p.can_issue_energy_commands!==false
  ||p.snapshot_ref?.contract_id!==contractId||p.snapshot_ref?.revision!==expected.tariff_revision||p.snapshot_ref?.document_sha256!==expected.tariff_sha256
  ||p.input_ref?.source_id!==expected.source_id||!hash(p.input_ref?.source_revision)||!hash(p.request_sha256)
  ||e?.source_id!==expected.source_id||e.source_revision!==p.input_ref.source_revision
  ||e.currency!==record?.document.currency||e.minor_units!==record?.document.minor_units||e.settlement_mode!==record?.document.settlement_mode
  ||p.evidence?.time_basis!=='receipt_observation_intervals'||p.evidence.physical_time_verified!==false||p.evidence.publisher_identity_verified!==false
  ||e?.schema!=='hc.energy.tariff.estimate.v1'||e.tariff_sha256!==expected.tariff_sha256||e.is_estimate!==true||e.supplier_invoice!==false||e.household_total_verified!==false
  ||!Array.isArray(e.missing)||typeof e.complete_within_declared_model!=='boolean'||!integer(e.minor_units,0,4)||!/^[A-Z]{3}$/.test(e.currency))fail('A költség-előnézet nyugtája nem egyezik a kéréssel.');
 if(instantMicros(e.period?.start)!==instantMicros(expected.start)||instantMicros(e.period?.end)!==instantMicros(expected.end))fail('Eltérő számítási időszak.');
 instantMicros(p.generated_at);
 if(expected.mode==='raw_p1'&&p.manifest!==null)fail('Váratlan napi manifest.');
 if(expected.mode==='daily_artifacts'){
  const keys=dayKeys(expected.start,expected.end),m=p.manifest;
  if(m?.schema!=='hc.energy.tariff.p1.period.v1'||m.source_id!==expected.source_id||!Array.isArray(m.days)||m.days.length!==keys.length
    ||instantMicros(m.start)!==instantMicros(expected.start)||instantMicros(m.end)!==instantMicros(expected.end)
    ||m.days.some((row,i)=>row.bucket_start!==keys[i]||row.sha256!==(expected.daily_references[keys[i]]??null)))fail('Eltérő napi adatváltozatok.');
 }
 for(const key of ['import_cost','export_credit','variable_net_cost','known_interval_net_subtotal','fixed_charge','model_total']){
  const value=e[key];if(value!==null&&(typeof value!=='string'||!(new RegExp(`^-?(0|[1-9]\\d*)${e.minor_units?`\\.\\d{${e.minor_units}}`:''}$`)).test(value)))fail('Hibás pénzösszeg.');
 }
 if(e.model_total!==null&&(!e.complete_within_declared_model||e.missing.length))fail('A hiányos adat nem jelenhet meg teljes költségként.');
 if(e.complete_within_declared_model&&e.model_total===null)fail('A teljes eredmény összege hiányzik.');
 return p;
}
export function money(value,currency){
 if(value===null)return 'Nincs adat';
 if(typeof value!=='string'||!/^(-?)(\d+)(?:\.(\d+))?$/.test(value))return 'Nincs adat';
 const [whole,fraction]=value.split('.');return whole.replace(/\B(?=(\d{3})+(?!\d))/g,' ')+(fraction?','+fraction:'')+' '+currency;
}
const reasons={energy_period_incomplete:'A mérési időszak lefedettsége hiányos.',energy_values_missing:'Hiányzó import- vagy exportadat van az időszakban.',tariff_period_incomplete:'A díjszakaszok nem fedik le a teljes időszakot.',rate_values_missing:'Valamelyik egységár még ismeretlen.',fixed_charge_unknown:'A teljes időszak fix díja még ismeretlen.',other_fees_unconfirmed:'Az egyéb díjak lefedettsége nincs megerősítve.',interval_tariff_not_aligned:'A tarifaváltás és a számlálóadatok határa nem illeszkedik.',net_multiple_rate_periods_unsupported:'A több díjszakaszos nettó elszámolás még nem támogatott.'};
export const costReason=(code)=>reasons[code]||'További mérési adat vagy elszámolási szabály szükséges.';
export const modeLabel=(mode)=>mode==='net_period'?'Szaldó · nettó időszak':'Bruttó · külön import és export';
export const previewExpired=(received,now,mode)=>mode==='raw_p1'&&(received===null||now-received>=60000||now<received);
