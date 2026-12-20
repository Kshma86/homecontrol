import {useEffect,useRef,useState} from 'react';

const messageFor=(error)=>({revision_conflict:'Az árverzió közben megváltozott. A helyi mezők megmaradtak; töltsd újra az aktuális verziót.',
 request_id_reused:'A kérésazonosító más tartalomhoz tartozik. Ellenőrizd a módosításokat.',operator_required:'A művelethez kezelői hozzáférés szükséges.',
 cost_database_unavailable:'Az adatbázis most nem érhető el. A művelet később újrapróbálható.',snapshot_hash_mismatch:'Az árverzió nyugtája nem egyezik. Töltsd újra a verziókat.',
 snapshot_period_not_found:'Ehhez az időszakhoz nincs megfelelő árverzió.',pinned_day_missing:'A kiválasztott napi adatváltozat nem érhető el. Frissítsd a listát.',
 archive_preview_changed:'Az előnézet és az újraszámítás eltér. Számold újra a becslést, majd ellenőrizd az adatokat.',
 archive_request_reused:'A mentési azonosító már más kéréshez tartozik. Ellenőrizd az előzményeket.',
 cost_archive_not_found:'A mentett eredmény nem található ennél a szerződésnél.',
 archive_requires_pinned_daily_input:'Csak rögzített napi adatokból készült becslés archiválható.',
 stored_cost_archive_integrity_failed:'A mentett eredmény ellenőrzése sikertelen. Az adatot nem jelenítjük meg.',
 long_period_gross_requires_tariff_aligned_evidence:'A hosszú bruttó időszak számítása még nem támogatott.'}[error.payload?.error]
 ||(error.payload?.error?'A művelet nem sikerült. Ellenőrizd az adatokat és a hozzáférést.':error.name==='AbortError'||error.name==='TimeoutError'?'A válasz nem érkezett meg. A mentés azonos kérésként újrapróbálható.':error.message||'A művelet nem sikerült.'));

export function useActions(request){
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

