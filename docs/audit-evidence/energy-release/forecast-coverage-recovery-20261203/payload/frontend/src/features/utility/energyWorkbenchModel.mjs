export const BASE='/api/energy-workbench';
export function checkedForecast(value){
 const f=value?.forecast;
 if(value?.ok!==true||f?.schema!=='hc.energy.forecast.v1'||!Array.isArray(f.slots)||f.slots.length!==24)throw new Error('Az előrejelzés nem olvasható.');
 for(const row of f.slots){
  if(!Number.isFinite(Date.parse(row.start))||!Number.isFinite(Date.parse(row.end)))throw new Error('Hibás időszak az előrejelzésben.');
  for(const key of ['grid_import','grid_export','production','household']){
   const v=row[key];if(v!==null&&(!v||typeof v.kwh!=='number'||!Number.isFinite(v.kwh)||v.kwh<0))throw new Error('Hibás energiaadat az előrejelzésben.');
  }
 }
 return f;
}
export function quantity(value,unit='kWh'){
 return typeof value==='number'&&Number.isFinite(value)?`${value.toLocaleString('hu-HU',{maximumFractionDigits:3})} ${unit}`:'Nincs adat';
}
export function timeLabel(value){return new Intl.DateTimeFormat('hu-HU',{timeZone:'Europe/Budapest',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'}).format(new Date(value));}
export function requiredInput(code){
 const names={draft_required:'Ments fogyasztói korlátokat.',power_estimate_required:'Add meg a teljesítményt és bizonytalanságát.',positive_power_required:'A szimulációhoz pozitív terhelés kell.',
  policy_review_required:'Tekintsd át a meglévő szabályokat.',domain_reservation:'Másik automatika foglalja az eszközt.',not_switchable:'Ez az eszköz itt nem kapcsolható.',
  comfort_note:'Add meg a komfortfeltételeket.',safety_note:'Add meg a biztonsági feltételeket.',forecast_stale:'Az előrejelzést frissíteni kell.',
  constraints_or_forecast_coverage:'A megadott időablakhoz nincs elegendő adat vagy megvalósítható időpont.'};
 return names[code]||(code.startsWith('timing.')?'Az időbeli korlátok még hiányosak.':code.startsWith('control.')?'A vezérlési korlátok még hiányosak.':'A bemenet még nem használható.');
}
export function sessionLabel(state){return ({planned:'Várakozik',shadow_running:'Árnyékpróba fut',start_intent:'Indítás visszajelzésére vár',running:'Fut',stop_intent:'Leállítás visszajelzésére vár',
 completed:'Befejeződött',blocked:'Feltételek miatt nem indult',cancelled:'Lejárt',unknown:'Kimenetele ismeretlen – ellenőrizd az eszközt',manual_takeover:'Kézi vezérlés átvette'})[state]||'Ismeretlen állapot';}
export function keyFor(body){return JSON.stringify(body);}

export function forecastCoverage(forecast){
 return [['production','Termelés'],['grid_import','Vételezés'],['grid_export','Visszatáplálás'],['household','Házfogyasztás ≈']].map(([key,label])=>{
  const values=forecast.slots.map(row=>row[key]);
  const known=values.filter(value=>value!==null&&Number.isFinite(value?.kwh)&&value.kwh>=0);
  return {key,label,available:known.length,total:forecast.slots.length,
   state:known.length===0?'missing':known.length===forecast.slots.length?'complete':'partial'};
 });
}
